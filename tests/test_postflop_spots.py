"""Solved-spot lookup: which spot a hand maps to, and who is in position."""
import gzip
import json
import os

import pytest

from solver.flops import canonicalize, flop_key, map_cards
from solver.texas_solver import SPOTS, SPOT_POT, solve_flop
from solver.live_solver import spot_weights
from strategy.postflop_library import PostflopLibrary, SPOT_FOR_OPENER

BOARD = ["Kh", "7c", "2s"]
SB_SEAT, BB_SEAT, UTG_SEAT = 1, 2, 3


def pre(seat, pos, t):
    return {"street": "preflop", "seat": seat, "pos": pos, "type": t, "amount": 25,
            "commit_after": 25, "facing": 25, "pot_before": 15}


def flop(seat, pos, t, amount=0, pot=50):
    return {"street": "flop", "seat": seat, "pos": pos, "type": t, "amount": amount,
            "commit_after": amount, "facing": 0, "pot_before": pot}


def write_spot(root, spot, combo_ip, combo_oop, depth=100):
    """A tiny solved flop: OOP checks or bets 18 at the root; IP faces the check."""
    canon, perm = canonicalize(BOARD)
    k_ip = "".join(map_cards(combo_ip, perm))
    k_oop = "".join(map_cards(combo_oop, perm))
    tree = {"p": 1, "a": ["CHECK", "BET 18"], "s": {k_oop: [0.25, 0.75]},
            "c": {"CHECK": {"p": 0, "a": ["CHECK", "BET 33"], "s": {k_ip: [0.4, 0.6]}}}}
    pot, stack = SPOT_POT.get(spot, (55, 975))
    path = os.path.join(root, f"{depth}bb", "srp", spot, flop_key(canon) + ".json.gz")
    os.makedirs(os.path.dirname(path))
    with gzip.open(path, "wt") as f:
        json.dump({"meta": {"pot": pot, "stack": stack}, "tree": tree}, f)


@pytest.fixture
def lib(tmp_path):
    write_spot(str(tmp_path), "SB_BB", combo_ip=["Qd", "Qc"], combo_oop=["As", "Kd"])
    write_spot(str(tmp_path), "UTG_BB", combo_ip=["As", "Kd"], combo_oop=["Qd", "Qc"])
    return PostflopLibrary(root=str(tmp_path))


def ask(lib, log, seat, cards, eff_bb=97.5):
    return lib.lookup(log, seat, cards, BOARD, pot_now=50, current_bet=0,
                      hero_stack=int(eff_bb * 10), eff_stack_bb=eff_bb)


def test_sb_opener_acts_first_out_of_position(lib):
    log = [pre(SB_SEAT, "SB", "raise"), pre(BB_SEAT, "BB", "call")]
    hint = ask(lib, log, SB_SEAT, ["As", "Kd"])
    assert hint["strategy"] == {"check": 0.25, "bet 36%": 0.75}
    assert "SB vs BB" in hint["source"]
    assert ask(lib, log, BB_SEAT, ["Qd", "Qc"]) is None      # BB isn't first to act


def test_bb_is_in_position_vs_sb(lib):
    log = [pre(SB_SEAT, "SB", "raise"), pre(BB_SEAT, "BB", "call"), flop(SB_SEAT, "SB", "check")]
    hint = ask(lib, log, BB_SEAT, ["Qd", "Qc"])
    assert hint["strategy"]["check"] == 0.4
    assert ask(lib, log, SB_SEAT, ["As", "Kd"]) is None


def test_early_opener_is_in_position(lib):
    log = [pre(UTG_SEAT, "UTG", "raise"), pre(BB_SEAT, "BB", "call")]
    assert ask(lib, log, BB_SEAT, ["Qd", "Qc"])["strategy"] == {"check": 0.25, "bet 33%": 0.75}
    log.append(flop(BB_SEAT, "BB", "check", pot=55))
    assert ask(lib, log, UTG_SEAT, ["As", "Kd"])["strategy"]["check"] == 0.4


def test_unsolved_spot_has_no_hint(lib):
    log = [pre(4, "MP", "raise"), pre(BB_SEAT, "BB", "call")]
    assert ask(lib, log, BB_SEAT, ["Qd", "Qc"]) is None      # MP flops not solved yet


def test_every_opener_maps_to_a_defined_spot():
    assert set(SPOT_FOR_OPENER.values()) <= set(SPOTS)
    assert SPOT_FOR_OPENER["HJ"] == "MP_BB"                  # 9-max middle seats


def test_ranges_follow_ip_oop_order():
    w = spot_weights("SB_BB")
    sb_open = w[1]                                           # OOP = SB opener
    assert sb_open and w[0]
    assert any(c[0] == "A" for c in sb_open)


def test_solve_input_uses_spot_pot(monkeypatch, tmp_path):
    seen = {}

    def fake_run(solver_dir, text):
        seen["text"] = text
        return {"node_type": "action_node", "player": 1, "actions": []}, {}
    monkeypatch.setattr("solver.texas_solver.run_solver", fake_run)
    solve_flop("x", BOARD, "SB_BB", str(tmp_path / "a.json.gz"))
    assert "set_pot 50\n" in seen["text"]
    solve_flop("x", BOARD, "UTG_BB", str(tmp_path / "b.json.gz"))
    assert "set_pot 55\n" in seen["text"]


def test_lookup_uses_the_depth_matching_the_stacks(tmp_path):
    write_spot(str(tmp_path), "UTG_BB", combo_ip=["As", "Kd"], combo_oop=["Qd", "Qc"], depth=40)
    lib = PostflopLibrary(root=str(tmp_path))
    log = [pre(UTG_SEAT, "UTG", "raise"), pre(BB_SEAT, "BB", "call")]
    hint = ask(lib, log, BB_SEAT, ["Qd", "Qc"], eff_bb=45)
    assert hint and "(40bb)" in hint["source"]
    assert ask(lib, log, BB_SEAT, ["Qd", "Qc"], eff_bb=97) is None    # 100bb not solved here
    assert ask(lib, log, BB_SEAT, ["Qd", "Qc"], eff_bb=20) is None    # 20bb not solved here
    assert ask(lib, log, BB_SEAT, ["Qd", "Qc"], eff_bb=5) is None     # too short for any


def test_depth_windows():
    from strategy.postflop_library import depth_for
    assert [depth_for(x) for x in (150, 100, 60, 59, 30, 29, 10, 9)] == [100, 100, 100, 40, 40, 20, 20, None]


def test_solve_input_uses_depth_stack(monkeypatch, tmp_path):
    seen = {}

    def fake_run(solver_dir, text):
        seen["text"] = text
        return {"node_type": "action_node", "player": 1, "actions": []}, {}
    monkeypatch.setattr("solver.texas_solver.run_solver", fake_run)
    solve_flop("x", BOARD, "CO_BB", str(tmp_path / "a.json.gz"), depth=40)
    assert "set_effective_stack 375\n" in seen["text"] and "set_pot 55\n" in seen["text"]
    solve_flop("x", BOARD, "SB_BB", str(tmp_path / "b.json.gz"), depth=20)
    assert "set_effective_stack 175\n" in seen["text"] and "set_pot 50\n" in seen["text"]


class FakeLive:
    """Stand-in live solver: returns a canned turn tree, with the extra bet size if asked."""

    def __init__(self, hero_key):
        self.hero_key, self.requests = hero_key, []

    def _tree(self, extra):
        ip = {"p": 0, "a": ["CHECK", "BET 30", "BET 68"], "s": {}}
        if extra:
            amt = round(91 * extra / 100)
            ip["a"].insert(1, f"BET {amt}")
            ip["c"] = {f"BET {amt}": {"p": 1, "a": ["FOLD", "CALL", "RAISE 40"],
                                       "s": {self.hero_key: [0.2, 0.7, 0.1]}}}
        return {"p": 1, "a": ["CHECK", "BET 30"], "s": {}, "c": {"CHECK": ip}}

    def request(self, key, board, pot, stack, weights, street, extra_bet=None):
        self.requests.append((key, extra_bet))
        return "ready", {"tree": self._tree(extra_bet), "meta": {"pot": pot, "stack": stack}}

    def get(self, key):
        return "none", None


def test_off_size_turn_bet_is_re_solved(tmp_path):
    canon, perm = canonicalize(BOARD)
    hero_key = "".join(map_cards(["Qd", "Qc"], perm))
    write_spot(str(tmp_path), "UTG_BB", combo_ip=["As", "Kd"], combo_oop=["Qd", "Qc"])
    live = FakeLive(hero_key)
    lib = PostflopLibrary(root=str(tmp_path), live=live)
    log = [pre(UTG_SEAT, "UTG", "raise"), pre(BB_SEAT, "BB", "call"),
           flop(BB_SEAT, "BB", "check", pot=55), flop(UTG_SEAT, "UTG", "check", pot=55),
           {"street": "turn", "seat": BB_SEAT, "pos": "BB", "type": "check", "amount": 0,
            "commit_after": 0, "facing": 0, "pot_before": 91},
           {"street": "turn", "seat": UTG_SEAT, "pos": "UTG", "type": "bet", "amount": 10,
            "commit_after": 10, "facing": 0, "pot_before": 91}]
    args = dict(log=log, hero_seat=BB_SEAT, hero_cards=["Qd", "Qc"], board=BOARD + ["9h"],
                pot_now=101, current_bet=10, hero_stack=950, eff_stack_bb=95, hand_id=7, street_pot=91)
    assert lib.lookup(**args) is None                       # bots don't trigger re-solves
    hint = lib.lookup(**args, resolve=True)
    assert hint and hint["strategy"]["call"] == 0.7 and "11% bet" in hint["source"]
    assert live.requests[-1] == ((7, "turn", "bet11"), 11)
