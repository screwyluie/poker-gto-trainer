#!/usr/bin/env python
"""Pre-solve flop strategies with TexasSolver for the GTO hint panel.

Solves every one of the 1,755 distinct flops for each spot, most common flops
first. Safe to stop (Ctrl+C) and re-run: finished flops are skipped.

To run it in the background with pause/resume, use scripts/solve_ctl.sh.

Usage (from the project folder):
    python scripts/presolve_flops.py --solver-dir ~/TexasSolver
    python scripts/presolve_flops.py --solver-dir ~/TexasSolver --spots BTN_BB --limit 5
"""
import argparse
import os
import signal
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from solver.flops import all_canonical_flops, flop_key  # noqa: E402
from solver.texas_solver import DEPTHS, PROFILES, SPOTS, solve_flop  # noqa: E402

DATA_ROOT = os.path.join(os.path.dirname(__file__), "..", "data", "solver_postflop")


def _on_term(*_):
    raise KeyboardInterrupt  # treat "stop" like Ctrl+C so temp files are cleaned up


def main():
    signal.signal(signal.SIGTERM, _on_term)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--solver-dir", default="~/TexasSolver", help="TexasSolver repo folder (contains build/console_solver)")
    ap.add_argument("--spots", default=",".join(SPOTS), help=f"comma list, default {','.join(SPOTS)}")
    ap.add_argument("--depths", default=",".join(map(str, DEPTHS)),
                    help=f"starting stacks in bb, solved in this order (default {','.join(map(str, DEPTHS))})")
    ap.add_argument("--limit", type=int, default=0, help="stop after N new solves (0 = all)")
    ap.add_argument("--accuracy", type=float, default=1.0, help="target exploitability %% of pot (lower = slower, better)")
    ap.add_argument("--max-iter", type=int, default=100)
    ap.add_argument("--profile", default="lean", choices=list(PROFILES), help="bet-size tree (fast = smaller turn/river tree)")
    ap.add_argument("--threads", type=int, default=0, help="0 = all CPU cores")
    args = ap.parse_args()

    flops = all_canonical_flops()
    total_weight = sum(w for _, w in flops)
    spots = [s.strip() for s in args.spots.split(",") if s.strip()]
    for s in spots:
        if s not in SPOTS:
            sys.exit(f"unknown spot {s}; choose from {', '.join(SPOTS)}")

    depths = [int(d) for d in args.depths.split(",") if d.strip()]
    jobs = [(d, s) for d in depths for s in spots]

    done_new = 0
    times = []
    for depth, spot in jobs:
        out_dir = os.path.join(DATA_ROOT, f"{depth}bb", "srp", spot)
        todo = [(f, w) for f, w in flops
                if not os.path.exists(os.path.join(out_dir, flop_key(f) + ".json.gz"))]
        covered = total_weight - sum(w for _, w in todo)
        print(f"\n== {spot} {depth}bb: {len(flops) - len(todo)}/{len(flops)} flops done "
              f"({covered / total_weight:.0%} of real flops covered) ==")
        for i, (flop, weight) in enumerate(todo, 1):
            if args.limit and done_new >= args.limit:
                print("limit reached")
                return
            out = os.path.join(out_dir, flop_key(flop) + ".json.gz")
            t0 = time.time()
            try:
                _, stats = solve_flop(args.solver_dir, flop, spot, out, depth=depth, accuracy=args.accuracy,
                                      max_iter=args.max_iter, threads=args.threads or None,
                                      profile=args.profile)
            except KeyboardInterrupt:
                print("\nstopped; re-run to continue")
                return
            except Exception as e:  # keep going on a bad flop
                print(f"  {flop_key(flop)} FAILED: {e}")
                continue
            dt = time.time() - t0
            times.append(dt)
            done_new += 1
            covered += weight
            avg = sum(times[-20:]) / len(times[-20:])
            eta_h = avg * (len(todo) - i) / 3600
            size_kb = os.path.getsize(out) / 1024
            conv = (f"{stats.get('iterations', '?')} iters, "
                    f"{stats.get('exploitability', float('nan')):.2f}% expl")
            print(f"  [{spot} {depth}bb {i}/{len(todo)}] {flop_key(flop)} {dt:.0f}s {size_kb:.0f}KB {conv} | "
                  f"covered {covered / total_weight:.1%} | ETA {eta_h:.1f}h for {spot} {depth}bb")


if __name__ == "__main__":
    main()
