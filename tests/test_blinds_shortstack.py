"""Blind levels (by orbit) and short-stack push/fold play."""
import asyncio
import random

from bot.push_fold import open_shove_advice, reshove_advice
from engine.table import Table
from web.core.table import PokerTable, Settings, level_blinds
import web.core.table as wt
from tests.test_web_table import Harness, run, fast  # noqa: F401  (autouse: no pauses)


def test_blind_schedule():
    got = [level_blinds(i) for i in range(10)]
    assert got == [(5, 10), (10, 20), (20, 40), (25, 50), (50, 100), (100, 200), (200, 400),
                   (250, 500), (500, 1000), (1000, 2000)]


def _views_by_hand(speed, players=6, hands=14, rebuy=True):
    seen = {}
    orig = Harness.send

    def send(self, user, msg):
        if msg["t"] == "update" and msg["view"].get("phase") == "acting":
            v = msg["view"]
            seen.setdefault(v["hand"], (v["blinds"], v["big_blind"]))
        orig(self, user, msg)
    Harness.send = send
    try:
        run([("ann", "Ann")], lambda L: ("fold", None) if L["fold"] else ("check", None),
            settings=Settings(num_players=players, rebuy=rebuy, blind_speed=speed), hands=hands)
    finally:
        Harness.send = orig
    return seen


def test_turbo_goes_up_every_orbit():
    seen = _views_by_hand("turbo", hands=14)
    # 6 players, nobody busts at 100bb folding/checking: one level per 6 hands
    assert seen[1][0]["bb"] == 10 and seen[6][0]["bb"] == 10
    assert seen[7][0]["bb"] == 20 and seen[7][0]["level"] == 2 and seen[7][1] == 20
    assert seen[13][0]["bb"] == 40
    assert seen[1][0]["next_in"] == 5 and seen[6][0]["next_in"] == 1   # counts down to the change
    assert seen[2][0]["next"] == (10, 20)


def test_fixed_blinds_never_move():
    seen = _views_by_hand("fixed", hands=14)
    assert {b["bb"] for b, _ in seen.values()} == {10}
    assert all(b["next_in"] is None for b, _ in seen.values())


def test_rebuy_gets_starting_stack_after_blinds_rise():
    t = Table(num_players=6, stack_bb=100)
    t.set_blinds(50, 100)
    t.state.players[2].stack = 0
    t.update_eliminations()
    assert t.state.players[2].stack == 1000                     # 100bb at the starting 5/10


def test_open_shove_ranges():
    assert open_shove_advice("AA", "UTG", 10)["all_in"] == 1
    assert open_shove_advice("72o", "UTG", 10)["all_in"] == 0
    assert open_shove_advice("K9o", "SB", 7)["all_in"] == 1      # wide from the SB when very short
    assert open_shove_advice("K9o", "SB", 10)["raise"] == 1      # 8-12bb: most hands raise small
    assert open_shove_advice("AA", "UTG", 40) is None           # deep: charts, not push/fold


def test_reshove_vs_open():
    # BB with 15bb vs a BTN 2.5bb open: pot 40, our shove adds 140, BTN needs 125 to call
    assert reshove_advice("A9o", "BTN", 40, 140, 125, 10)["all_in"] == 1
    assert reshove_advice("72o", "BTN", 40, 140, 125, 10)["all_in"] == 0
    assert reshove_advice("KJo", "UTG", 40, 140, 125, 10)["all_in"] < 0.5  # UTG opens tight


def test_bots_shove_or_fold_when_short():
    from bot.gto_bot import GTOBot
    from strategy.loader import StrategyLoader
    random.seed(3)
    loader = StrategyLoader(cache_size=50)
    t = Table(num_players=6, stack_bb=6)
    bots = {p.seat: GTOBot(p, loader=loader) for p in t.state.players}
    kinds = set()
    for _ in range(60):
        for p in t.state.players:
            p.stack, p.is_eliminated = 60, False
        st = t.start_hand()
        while st.round == "preflop" and not st.is_hand_over:
            cur = st.get_player_at_seat(st.current_seat)
            av = t.get_available_actions()
            if not cur or not av:
                break
            first_in = st.current_bet <= st.bb_amount and t.get_position_name(cur.seat) != "BB"
            a = bots[cur.seat].decide(st, av, t.get_position_name(cur.seat))
            if first_in:
                kinds.add(a.type.value)
            st = t.process_action(a)
    assert kinds <= {"fold", "all_in"} and "all_in" in kinds    # push/fold at 6bb


def test_heads_up_button_shoves_wide():
    assert open_shove_advice("Q5o", "BTN/SB", 6, players=2)["all_in"] == 1
    assert open_shove_advice("K2o", "BTN/SB", 6, players=2)["all_in"] == 1
    assert open_shove_advice("Q5o", "BTN", 6)["all_in"] == 0        # 6-handed: too loose


def test_junk_never_shoves_short_handed_tables():
    for players in (3, 4, 5, 6):
        for pos in ("UTG", "MP", "CO", "BTN", "SB"):
            for eff in range(4, 21):
                for hand in ("Q5o", "Q4o", "92o", "J4o", "T6o"):
                    a = open_shove_advice(hand, pos, eff, players)
                    assert a["all_in"] == 0 and a["raise"] == 0, (hand, pos, eff, players)


def test_no_junk_reshove_in_reported_spot():
    # blinds 100/200, CO opened to 400, BTN with 1070 and two players behind
    for hand in ("92o", "Q5o", "Q4o"):
        assert reshove_advice(hand, "CO", 700, 1070, 670, 200, behind=2, players=5)["all_in"] == 0


def test_small_raises_above_8bb():
    assert open_shove_advice("A7o", "BTN", 16) == {"all_in": 0.0, "raise": 1.0, "fold": 0.0}
    assert open_shove_advice("AA", "BTN", 16)["all_in"] == 0         # no first-in all-in above 12bb
    assert open_shove_advice("AA", "BTN", 9)["all_in"] == 1          # 8-12bb: only the best shove
    assert open_shove_advice("A7o", "BTN", 9)["raise"] == 1
    assert open_shove_advice("A7o", "BTN", 6)["all_in"] == 1         # push/fold at 8bb and below


def test_facing_open_calls_reshoves_or_folds():
    # BB with 16bb vs a BTN 2bb open (blinds 5/10): pot 35, 10 more to call
    spot = dict(opener_pos="BTN", pot=35, add=150, opener_add=140, bb=10, to_call=10)
    assert reshove_advice("AA", **spot)["all_in"] == 1
    assert reshove_advice("KTo", **spot)["call"] == 1
    assert reshove_advice("92o", **spot)["fold"] > 0.9


def test_no_bust_margin_when_covering_the_opener():
    args = ("Q9o", "CO", 40, 140, 125, 10)
    assert reshove_advice(*args, can_bust=False)["all_in"] >= reshove_advice(*args)["all_in"]


def test_advice_says_whose_stack_is_short():
    """Covering a tiny stack: the advice names the opponent, not 'short stack'."""
    from web.core import hints
    t = Table(num_players=2, stack_bb=100)
    t.set_blinds(250, 500)
    for p, s in zip(t.state.players, (8176, 824)):
        p.stack = s
    st = t.start_hand()
    me = st.get_player_at_seat(st.current_seat)
    if me.stack + me.current_bet < 5000:                  # make sure we're the big stack
        for p, s in zip(t.state.players, (824, 8176)):
            p.stack = s
        st = t.start_hand()
        me = st.get_player_at_seat(st.current_seat)
    h = hints.gto_hint(t, me, t.get_available_actions(), lambda p: None)
    assert "effective" in h["source"] and "Short stack" not in h["source"]
