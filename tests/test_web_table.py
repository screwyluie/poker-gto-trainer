"""Web table core: full games driven through PokerTable, with privacy checks."""
import asyncio
import pickle
import random

import pytest

import web.core.table as wt
from web.core.table import PokerTable, Settings


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    for name in ("DEAL_CARD", "BOT_THINK", "STREET_PAUSE", "RUNOUT_REVEAL",
                 "RUNOUT_STREET", "RUNOUT_END"):
        monkeypatch.setattr(wt, name, 0)


class Harness:
    """Collects messages per person and answers 'turn' messages with a policy."""

    def __init__(self, loop, people, policy, settings, hands):
        self.loop, self.policy, self.hands_wanted = loop, policy, hands
        self.msgs = {u: [] for u, _ in people}
        self.leaks = []
        self.errors = []
        self.table = PokerTable("t1", settings)
        self.table.attach(loop, self.send)
        self.table.new_game(people, settings)
        for u, _ in people:
            self.table.connect(u)
        self.done = loop.create_future()
        self.hands_played = 0

    def send(self, user, msg):
        self.msgs[user].append(msg)
        if msg["t"] == "update":
            self.check_privacy(user, msg["view"])
            for e in msg["events"]:
                if e["type"] == "hand_end":
                    self.hands_played += 1
                    self.loop.call_soon(self.after_hand)
        elif msg["t"] == "turn":
            kind, amount = self.policy(msg["legal"])
            self.loop.call_soon(self.act, user, kind, amount)

    def act(self, user, kind, amount):
        err = self.table.act(user, kind, amount)
        if err:
            self.errors.append((kind, amount, err))

    def after_hand(self):
        if self.done.done():
            return
        if self.table.game_over or self.hands_played >= self.hands_wanted:
            self.done.set_result(True)
        elif self.table._phase == "between":
            self.table.next_hand()

    def check_privacy(self, user, view):
        if not view.get("started"):
            return
        me = view["you"]["seat"]
        hand_live = view["phase"] in ("dealing", "acting")
        for p in view["players"]:
            if p["cards"] and p["seat"] != me:
                seat_is_person = not p["is_bot"]
                if hand_live:                       # nobody else's cards during a hand
                    self.leaks.append((user, view["hand"], p["seat"], view["phase"]))
                elif seat_is_person and not (view["result"] or {}).get("showdown") \
                        and view["phase"] != "runout":
                    self.leaks.append((user, view["hand"], p["seat"], "folded person shown"))


def run(people, policy, settings=Settings(), hands=40, seed=1):
    random.seed(seed)
    loop = asyncio.new_event_loop()
    try:
        h = Harness(loop, people, policy, settings, hands)
        h.table.next_hand()
        loop.run_until_complete(asyncio.wait_for(h.done, 120))
        return h
    finally:
        _close(loop)


def _close(loop):
    """Cancel leftover odds tasks so closing the loop is quiet."""
    for task in asyncio.all_tasks(loop):
        task.cancel()
    loop.run_until_complete(asyncio.sleep(0.01))
    loop.close()


def calling_station(legal):
    if legal["check"]:
        return "check", None
    if legal["call"] is not None:
        return "call", None
    return "all_in", None


def shover(legal):
    return ("all_in", None) if legal["all_in"] else calling_station(legal)


def chips(table):
    return sum(p.stack for p in table.engine.state.players)


def test_solo_game_plays_and_conserves_chips():
    h = run([("ann", "Ann")], calling_station, Settings(6, 100, rebuy=True), hands=30)
    assert h.hands_played >= 30
    assert chips(h.table) == 6 * 1000
    assert not h.errors and not h.leaks


def test_game_over_with_rebuys_off():
    h = run([("ann", "Ann")], shover, Settings(6, 20, rebuy=False), hands=5000, seed=3)
    assert h.table.game_over is not None
    summary = h.table.game_over_for("ann")
    assert summary and summary["hands"] > 0
    assert summary["won"] == (summary["place"] == 1)
    assert all(len(row) == 6 for row in summary["history"])
    assert not h.errors and not h.leaks


def test_two_people_never_see_each_others_cards():
    h = run([("ann", "Ann"), ("bob", "Bob")], calling_station, Settings(6, 100, rebuy=True), hands=40)
    assert h.hands_played >= 40
    assert not h.leaks, h.leaks[:5]
    assert not h.errors


def test_illegal_actions_are_refused():
    loop = asyncio.new_event_loop()
    try:
        t = PokerTable("t", Settings(6, 100))
        turns = []
        t.attach(loop, lambda u, m: turns.append(m) if m["t"] == "turn" else None)
        t.new_game([("ann", "Ann")])
        t.connect("ann")
        assert t.act("ann", "check", None) == "Not your turn"       # still dealing
        t.next_hand()

        async def wait_turn():
            while not turns:
                await asyncio.sleep(0.01)
        loop.run_until_complete(asyncio.wait_for(wait_turn(), 30))
        legal = turns[-1]["legal"]
        assert t.act("bob", "fold", None) == "Not your turn"
        if legal["raise"]:
            assert t.act("ann", "raise", legal["raise"]["min"] - 1) is not None   # below minimum
            assert t.act("ann", "raise", "lots") is not None
        if legal["call"] is not None:
            assert t.act("ann", "check", None) is not None                    # can't check facing a bet
        assert t.act("ann", "teleport", 5) is not None
    finally:
        _close(loop)


def test_table_survives_save_and_load_mid_hand():
    loop = asyncio.new_event_loop()
    try:
        t = PokerTable("t", Settings(6, 100))
        turns = []
        t.attach(loop, lambda u, m: turns.append(m) if m["t"] == "turn" else None)
        t.new_game([("ann", "Ann")])
        t.connect("ann")
        t.next_hand()

        async def wait_turn():
            while not turns:
                await asyncio.sleep(0.01)
        loop.run_until_complete(asyncio.wait_for(wait_turn(), 30))
        before = t.view_for("ann")
        t2 = pickle.loads(pickle.dumps(t))
        got = []
        t2.attach(loop, lambda u, m: got.append(m))
        t2.connect("ann")
        loop.run_until_complete(asyncio.sleep(0.05))
        after = t2.view_for("ann")
        for k in ("hand", "board", "pot", "to_act", "dealer"):
            assert before[k] == after[k], k
        assert [p["cards"] for p in before["players"]] == [p["cards"] for p in after["players"]]
        assert any(m["t"] == "turn" for m in got)        # resumes waiting for Ann
    finally:
        _close(loop)


def test_hole_cam_refused_with_other_people():
    t = PokerTable("t", Settings(6, 100))
    t.new_game([("ann", "Ann"), ("bob", "Bob")])
    assert t.set_hole_cam("ann", True) is False
    t.new_game([("ann", "Ann")])
    assert t.set_hole_cam("ann", True) is True


def test_last_hand_decisions_stay_available_during_the_next_hand():
    seen = []
    orig = Harness.send

    def send(self, user, msg):
        if msg["t"] == "update" and msg["view"].get("phase") == "acting":
            v = msg["view"]
            seen.append((v["hand"], v["last_hand"] and v["last_hand"]["hand"],
                         bool(v["last_hand"] and v["last_hand"]["decisions"])))
        orig(self, user, msg)
    Harness.send = send
    try:
        run([("ann", "Ann")], lambda L: ("check", None) if L["check"] else ("call", None), hands=4)
    finally:
        Harness.send = orig
    assert seen
    for hand, last, has_decisions in seen:
        if hand == 1:
            assert last is None                  # nothing finished yet
        else:
            assert last == hand - 1 and has_decisions



def test_win_odds_recalculated_when_players_fold(monkeypatch):
    """Odds are refreshed after every action (folds change the player count),
    not only when a new card comes out."""
    from web.core.table import PokerTable
    calls = []
    real_apply = PokerTable._apply

    def apply(self, seat, action, source):
        before = len(calls)
        real_apply(self, seat, action, source)
        if action.type.value == "fold" and not self.engine.state.is_hand_over:
            calls.append(("fold", len(calls) - before))
    monkeypatch.setattr(PokerTable, "_apply", apply)
    monkeypatch.setattr(PokerTable, "_push_all_odds", lambda self: calls.append("odds"))
    run([("ann", "Ann")], lambda L: ("check", None) if L["check"] else ("call", None), hands=2)
    folds = [c for c in calls if isinstance(c, tuple)]
    assert folds and all(n >= 1 for _, n in folds)


def test_min_raise_equal_to_stack_is_an_all_in():
    """BB with 150 total facing a raise to 100: the smallest raise (150) is all-in."""
    from engine.table import Table
    from models.action import ActionType
    t = Table(num_players=3, stack_bb=100)
    t.set_blinds(25, 50)                          # the reported hand: 25/50, raise to 100
    st = t.start_hand()
    seats = {t.get_position_name(p.seat): p for p in st.players}
    bb = seats["BB"]
    bb.stack = 150 - bb.current_bet               # 150 in total, blind already posted
    from models.action import Action
    while st.current_seat != bb.seat:              # button raises to 100, SB folds
        cur = st.get_player_at_seat(st.current_seat)
        a = Action(ActionType.RAISE, 100) if st.current_bet < 100 else Action(ActionType.FOLD)
        st = t.process_action(a)
    types = {a.type for a in t.get_available_actions()}
    assert ActionType.ALL_IN in types and ActionType.RAISE not in types
    st = t.process_action(Action(ActionType.ALL_IN, bb.stack))
    assert bb.is_all_in and bb.current_bet == 150


def _heads_up_blinds_allin(stacks, blinds=(2500, 5000), hands=1):
    """Run one heads-up hand where the blinds eat (some of) the stacks."""
    from web.core.table import PokerTable
    ends, turns = [], []
    orig = PokerTable.next_hand

    def next_hand(self):
        if self.engine:
            self.engine.set_blinds(*blinds)
            for p, s in zip(self.engine.state.players, stacks):
                p.stack = s
        return orig(self)
    PokerTable.next_hand = next_hand
    orig_send = Harness.send

    def send(self, user, msg):
        if msg["t"] == "update" and any(e["type"] == "hand_end" for e in msg["events"]):
            ends.append(msg["view"]["hand"])
        if msg["t"] == "turn":
            turns.append(msg)
        orig_send(self, user, msg)
    Harness.send = send
    try:
        run([("ann", "Ann")], lambda L: ("check", None) if L["check"] else ("call", None),
            settings=Settings(num_players=2, rebuy=True), hands=hands)
    finally:
        PokerTable.next_hand = orig
        Harness.send = orig_send
    return ends, turns


def test_hand_finishes_when_blinds_put_everyone_all_in():
    ends, _ = _heads_up_blinds_allin((2500, 5000))      # both all-in posting the blinds
    assert ends


def test_no_decision_against_only_all_in_players():
    # two hands so the button (= small blind) is on each seat once
    ends, turns = _heads_up_blinds_allin((20000, 2000), blinds=(2500, 5000), hands=2)
    assert ends
    # whoever covers the short all-in blind is never asked to act against nobody
    assert all(not (t["legal"]["check"] and t["legal"]["raise"]) for t in turns)
