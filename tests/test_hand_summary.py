"""Best-hand descriptions for the end-of-hand breakdown."""
from web.core.hand_summary import best_hand, summarize


def test_made_hands_named():
    cases = [
        (["Ah", "Kh"], ["Qh", "Jh", "Th", "2c", "3d"], "Royal Flush"),
        (["9h", "8h"], ["7h", "6h", "5h", "2c", "3d"], "Straight Flush, Nine high"),
        (["6c", "6d"], ["6h", "6s", "Ad"], "Four Sixes"),
        (["Kc", "Kd"], ["Ks", "7h", "7c", "2d", "3s"], "Full House, Kings full of Sevens"),
        (["Ac", "2c"], ["9c", "7c", "4c", "Kd", "Kh"], "Flush, Ace high"),
        (["As", "2d"], ["3c", "4h", "5s", "9d", "Kd"], "Straight, Five high"),
        (["Qc", "Qd"], ["Qs", "7h", "2c"], "Three Queens"),
        (["Jc", "4d"], ["Jh", "4s", "9d", "9c", "2s"], "Two Pair, Jacks and Nines"),
        (["Qc", "Qd"], ["2h", "5d", "9s"], "Pair of Queens"),
        (["Ac", "7d"], ["Kh", "Qs", "2d"], "High Card, Ace"),
    ]
    for hole, board, name in cases:
        assert best_hand(hole, board)["name"] == name, (hole, board)


def test_best_five_uses_the_board_when_it_plays():
    h = best_hand(["2c", "3d"], ["Ah", "Kh", "Qh", "Jh", "Th"])
    assert h["name"] == "Royal Flush" and set(h["cards"]) == {"Ah", "Kh", "Qh", "Jh", "Th"}


def test_wheel_reads_five_high():
    assert best_hand(["As", "2d"], ["3c", "4h", "5s", "9d", "Kd"])["cards"] == ["5s", "4h", "3c", "2d", "As"]


def test_before_the_flop_pairs_beat_high_cards():
    out = summarize([{"seat": 1, "name": "A", "cards": ["Ah", "Kd"]},
                     {"seat": 2, "name": "B", "cards": ["2h", "2d"]},
                     {"seat": 3, "name": "C", "cards": ["Ac", "Qd"]}], [])
    assert [h["name"] for h in out] == ["B", "A", "C"]
    assert out[0]["hand"] == "Pair of Twos" and out[0]["best"] and not out[1]["best"]


def test_folded_players_ranked_too_and_ties_share_best():
    out = summarize([{"seat": 1, "name": "A", "cards": ["Ah", "2d"], "won": 50},
                     {"seat": 2, "name": "B", "cards": ["Ad", "3c"], "folded": True},
                     {"seat": 3, "name": "C", "cards": None}],
                    ["Ks", "Kd", "Qh", "Qc", "Jd"])
    assert len(out) == 2                                  # no cards shown: left out
    assert all(h["best"] for h in out)                    # both play the board with an ace
    assert out[0]["won"] == 50 or out[1]["won"] == 50
    assert any(h["folded"] for h in out)


from web.core.hand_summary import hand_and_draws


def _draws(hole, board):
    return {d["name"]: d for d in hand_and_draws(hole, board)["draws"]}


def test_flush_draw_about_35_percent_on_the_flop():
    d = _draws(["Ah", "Kh"], ["Qh", "7h", "2c"])
    assert 33 <= d["Flush"]["pct"] <= 37 and not d["Flush"]["backdoor"]


def test_open_ender_and_flush_draw_listed_separately():
    d = _draws(["Jh", "Th"], ["9h", "8c", "2h"])
    assert 33 <= d["Flush"]["pct"] <= 37
    assert 29 <= d["Straight"]["pct"] <= 33


def test_turn_has_one_card_to_come():
    d = _draws(["9c", "8d"], ["7s", "6h", "2c", "Kd"])
    assert 16 <= d["Straight"]["pct"] <= 18                 # 8 outs of 46


def test_no_draws_on_the_river_or_preflop():
    assert hand_and_draws(["Ah", "Kh"], ["Qd", "Jc", "2s", "5h", "7d"])["draws"] == []
    assert hand_and_draws(["Ah", "Kh"], [])["draws"] == []


def test_trips_inside_a_full_house_not_double_counted():
    d = _draws(["Ac", "Kd"], ["As", "Kc", "7h"])
    assert "Full House" in d and "Trips" not in d


def test_board_pair_is_not_your_pair():
    r = hand_and_draws(["2c", "3d"], ["Ah", "Ad", "Kc", "9s", "8h"])
    assert r["hand"] == "Pair of Aces" and r["board_plays"]


def test_backdoor_flagged():
    d = _draws(["Ah", "Kh"], ["Qh", "7c", "2d"])
    assert d["Flush"]["backdoor"] and d["Flush"]["pct"] <= 5


def test_overcards_pair_up_about_24_percent_and_trips_listed():
    # KQ on 8-7-9: six outs twice (1 - 820/1081 = 24.1%), two pair and trips as backdoors
    d = _draws(["Ks", "Qc"], ["8h", "7d", "9h"])
    assert d["Pair"]["pct"] == 24.1
    assert d["Two Pair"]["backdoor"] and d["Trips"]["backdoor"] and d["Trips"]["pct"] < 1
    assert [x["name"] for x in hand_and_draws(["Ks", "Qc"], ["8h", "7d", "9h"])["draws"]][:3] == ["Pair", "Two Pair", "Trips"]


def test_no_trips_when_it_always_comes_as_a_full_house():
    assert "Trips" not in _draws(["Ac", "Kd"], ["As", "Kc", "7h"])


def test_pair_on_the_board_flagged():
    assert hand_and_draws(["9c", "5s"], ["Qh", "Jd", "Jc"])["board_plays"]
    assert not hand_and_draws(["Jh", "5s"], ["Qh", "Jd", "2c"])["board_plays"]
