# Solver-based postflop hints (private build)

The GTO panel can show real solver strategies on the flop, computed with the
open-source [TexasSolver](https://github.com/bupticybee/TexasSolver) (AGPL-3.0).

## Covered spots
100bb single-raised pots, heads-up on the flop:
- BTN opens, BB calls (`BTN_BB`)
- CO opens, BB calls (`CO_BB`)

Anything else (limped, 3-bet, multiway, turn/river) shows "No data" for now.

Flop sizes: bet 33% / 75% / all-in, raise 60%. Turn/river use one size (66%)
inside the solve. The game's bet sizes are matched to the closest solved size.
Ranges are approximations of standard 6-max charts (see `solver/texas_solver.py`).

## Building the library
1. Build TexasSolver's console version (see its README) into `~/TexasSolver/build/console_solver`.
2. From this project folder:

       python scripts/presolve_flops.py --solver-dir ~/TexasSolver

   It solves all 1,755 distinct flops per spot, most common first, and can be
   stopped with Ctrl+C and re-run to continue. Try `--limit 3` first to time it.

Output goes to `data/solver_postflop/` (git-ignored).
