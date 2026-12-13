# Licensing

This repository is a fork of
[Poker GTO Trainer](https://github.com/haowenzheng-art/poker-gto-trainer)
by GTO Training Labs, released under the MIT License (see `LICENSE`).

## Branches

- **`ui-fixes`**: bug fixes and gameplay improvements to the original desktop
  trainer, contributed back upstream. MIT License, same as the original.
- **`solver-hints`** (the web version): adds TexasSolver-based postflop hints,
  live turn/river solving and the web server. It is built and served together
  with [TexasSolver](https://github.com/bupticybee/TexasSolver) (AGPL-3.0), so
  this branch as a whole is distributed under the
  **GNU Affero General Public License v3.0** (see `LICENSE-AGPL-3.0.txt`).
  Files from the original project remain available under the MIT License as well.

If you run a modified version of this branch as a network service, the AGPL
requires you to offer its source to the people using it. The web page footer
links to the source (set `SOURCE_URL`).

Pre-solved strategy data (`data/solver_postflop/`) is not part of this repository.
