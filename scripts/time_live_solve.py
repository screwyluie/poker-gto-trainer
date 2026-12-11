#!/usr/bin/env python
"""Time live turn and river solves on this machine.

Takes a pre-solved flop, assumes the flop went check-check, solves a turn,
then (after a turn check-check) solves a river - the same work the game does
in the background during a hand.

    python scripts/time_live_solve.py --solver-dir ~/TexasSolver
"""
import argparse
import glob
import gzip
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from solver.flops import DECK  # noqa: E402
from solver.live_solver import narrow, solve, spot_weights  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "..", "data", "solver_postflop", "100bb", "srp")


def check_check(tree):
    """Path (node, action) list for check-check, or None."""
    path, node = [], tree
    for _ in range(2):
        if not node or "CHECK" not in node.get("a", []):
            return None
        path.append((node, "CHECK"))
        node = node.get("c", {}).get("CHECK")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--solver-dir", default="~/TexasSolver")
    ap.add_argument("--spot", default="BTN_BB")
    ap.add_argument("--flop", default="Kc7d2h", help="canonical flop file name, e.g. Kc7d2h")
    args = ap.parse_args()

    path = os.path.join(DATA, args.spot, args.flop + ".json.gz")
    if not os.path.exists(path):
        files = sorted(glob.glob(os.path.join(DATA, args.spot, "*.json.gz")))
        if not files:
            sys.exit("no solved flops found")
        path = files[0]
    data = json.load(gzip.open(path, "rt"))
    board = list(data["meta"]["board"])
    pot, stack = data["meta"]["pot"], data["meta"]["stack"]
    print(f"flop {''.join(board)} ({args.spot}), pot {pot}, stack {stack}, flop check-check")

    flop_path = check_check(data["tree"])
    if not flop_path:
        sys.exit("this flop's tree has no check-check line")
    weights = narrow(spot_weights(args.spot), flop_path)
    print(f"  ranges after the flop: IP {sum(1 for w in weights[0].values() if w > 0.005)} combos, "
          f"OOP {sum(1 for w in weights[1].values() if w > 0.005)} combos")

    turn = next(c for c in DECK[::-1] if c not in board and c[0] in "2345")
    t0 = time.time()
    res = solve(args.solver_dir, board + [turn], pot, stack, weights, "turn")
    if not res:
        sys.exit("turn solve failed - check --solver-dir")
    print(f"TURN {turn}: solved in {time.time() - t0:.1f}s")

    turn_path = check_check(res["tree"])
    if not turn_path:
        print("  (no turn check-check line; skipping river)")
        return
    weights = narrow(weights, turn_path)
    river = next(c for c in DECK if c not in board + [turn] and c[0] in "6789")
    t0 = time.time()
    res = solve(args.solver_dir, board + [turn, river], pot, stack, weights, "river")
    if not res:
        sys.exit("river solve failed")
    print(f"RIVER {river}: solved in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
