# Solver-based postflop hints

The GTO advisor shows real solver strategies after the flop, computed with the
open-source [TexasSolver](https://github.com/bupticybee/TexasSolver) (AGPL-3.0).

## Covered spots

Single-raised pots, heads-up on the flop, where one player opened for 2.5 big
blinds, everyone else folded and the big blind called:

| Spot | Opener | Note |
|---|---|---|
| `BTN_BB` | button | |
| `CO_BB` | cutoff | |
| `MP_BB` | middle position | 9-max middle seats (UTG+1, LJ, HJ) use these solves too |
| `UTG_BB` | under the gun | |
| `SB_BB` | small blind | blind vs blind: the big blind acts last after the flop |

Each spot can be solved at three starting stacks. The advisor uses the one that
matches the effective stack in the hand:

| Solved at | Used for effective stacks of |
|---|---|
| 100bb | 60–150bb |
| 40bb | 30–60bb |
| 20bb | 10–30bb |

If a flop isn't solved at the matching depth yet, the advisor shows no flop
hint rather than borrowing another depth's solution. Limped pots, 3-bet pots,
multiway pots and cold calls aren't covered yet.

**Turn and river** spots in covered hands are solved live on the server when
you reach them, starting from the flop solution's ranges.

**Ranges** come from the bots' own preflop charts (`bot/preflop_ranges.py`), so
the solutions match how the bots at the table actually play.

**Bet sizes** in the solved trees: on the flop, 33% or 75% of the pot, or
all-in; on the turn and river, 66% or all-in. The game's actual bet sizes are
matched to the closest solved size.

## Building the library

1. Build TexasSolver's console version (see its README) into
   `~/TexasSolver/build/console_solver`.
2. From this project folder, try a few flops first to see how long each takes:

       python scripts/presolve_flops.py --solver-dir ~/TexasSolver --limit 3

3. Then start the full run with the controller, which keeps it going in the
   background:

       scripts/solve_ctl.sh resume    # start, or continue a paused run
       scripts/solve_ctl.sh pause     # pause (no work lost)
       scripts/solve_ctl.sh status    # progress and the latest flops solved

   It solves all 1,755 distinct flops for every spot and depth, most common
   flops first. Finished flops are skipped, so it can be stopped and restarted
   at any time. `SPOTS` and `DEPTHS` environment variables limit what it
   solves (defaults: every spot, depths `100,40,20`).

Output goes to `data/solver_postflop/<depth>bb/srp/<spot>/` (git-ignored). On a
server, copy that folder to wherever the container mounts it (see
`deploy/README.md`); new flops are picked up without a restart.
