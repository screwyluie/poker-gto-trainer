<div align="center">

# ♠ Poker Trainer

**A Texas Hold'em trainer that runs in your browser. Play against bots on your phone or computer, with a GTO advisor backed by real TexasSolver solutions.**

![A hand in progress with the GTO advisor open](docs/screenshots/web_desktop_preflop.png)

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](NOTICE.md)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org)
[![Fork of poker-gto-trainer](https://img.shields.io/badge/fork%20of-haowenzheng--art%2Fpoker--gto--trainer-lightgrey.svg)](https://github.com/haowenzheng-art/poker-gto-trainer)

</div>

---

## Overview

This is a fork of [Poker GTO Trainer](https://github.com/haowenzheng-art/poker-gto-trainer)
that turns the original PyQt desktop app into a **web app**. The server runs
every table (game engine, bots, advisor, odds and the solver), and the browser
only draws it. The layout works on a desktop monitor and on a phone, in Chrome
and Safari.

You get your own table with 5 or 8 bots. When it's your turn, the **GTO
advisor** shows what a strong player would do, with how often (for example
*fold 70% / call 30%*) and where the advice comes from: preflop charts,
push/fold math when stacks are short, or a **TexasSolver** solution of the
exact flop you're on.

The `solver-hints` branch is this web version and the repository's default
branch. The `ui-fixes` branch holds the bug fixes contributed back to the
original desktop project.

## Screenshots

| Phone | New game |
|:---:|:---:|
| <img src="docs/screenshots/web_phone.png" width="300" alt="Phone view of a hand on the flop"> | <img src="docs/screenshots/web_new_game.png" width="480" alt="New game options"> |
| The same table laid out for a phone | Table size, starting stack, blind speed, and elimination or rebuys |

## Features

### At the table
- **6-max or 9-max** against bots, starting stacks from 20 to 250 big blinds
- **Blind levels**: fixed, or rising every 3, 2 or 1 orbits of the button
  (5/10, 10/20, 20/40, 25/50, 50/100, ...)
- **Elimination** (last one standing wins, with a summary and stack chart at
  the end) or **rebuys**
- **Win %** above your cards, recalculated as cards come out and players fold,
  plus **pot odds** when you face a bet ("need 24%", green when your odds beat
  the price)
- **Hole cam** to see every player's real cards and odds, for review
- **Last hand** view of every bot decision and where it came from
- Two card styles, staged all-in runouts, and tables that pick up where they
  left off after a server restart

### GTO advisor
- **Preflop**: opening, calling and 3-bet charts by position
- **Short stacks**: push/fold ranges at 8bb and below; small raises, calls and
  re-shoves up to 20bb, chosen by expected chips; separate heads-up ranges
- **Facing an all-in**: your equity against the shover's likely range,
  compared with the price of calling
- **Postflop**: TexasSolver strategies for single-raised pots where the big
  blind called an open from BTN, CO, MP, UTG or SB, with solves for 100, 40
  and 20 big blind stacks. Turn and river spots are solved live on the server.
  See [`docs/SOLVER_HINTS.md`](docs/SOLVER_HINTS.md).

### Bots
- Play the same preflop charts and short-stack strategy as the advisor, with
  mixed strategies so they don't always take the same line
- Call all-ins by equity against an estimate of the shover's range, and
  widen that estimate for players who shove a lot
- Use the solver strategies postflop where they exist, and equity against pot
  odds where they don't

## Running it

### Locally, for development

```bash
git clone https://github.com/screwyluie/poker-gto-trainer.git
cd poker-gto-trainer
pip install -r requirements-web.txt treys
DEV=1 uvicorn web.server:app --port 8000
# open http://localhost:8000/?user=yourname
```

Use Python 3.11, the version the Docker image runs; 3.10 or newer should work.
`DEV=1` skips the login and picks the player from `?user=`; never set it on a
public server.

### On a server

The `Dockerfile` builds TexasSolver from source and runs the app with no
published ports, behind a reverse proxy that handles the login. The full
walkthrough, including Nginx Proxy Manager and the WebSocket settings, is in
[`deploy/README.md`](deploy/README.md).

### Solving flops

The solved flops are not in this repository; you build them with TexasSolver.
`scripts/presolve_flops.py` solves every flop for each spot and stack depth,
most common flops first, and can be stopped and resumed at any time.
`scripts/solve_ctl.sh` starts, pauses and resumes a long run, so it can run only
while the computer is idle. Details are in
[`docs/SOLVER_HINTS.md`](docs/SOLVER_HINTS.md).

## Project layout

```
web/          FastAPI server, table logic for the browser, advisor hints, and the page itself (plain HTML/CSS/JS)
engine/       game rules: deck, betting rounds, pots and showdown
bot/          bot decisions: preflop charts, push/fold, all-in calling, postflop
solver/       TexasSolver input and output, the flop list and live turn/river solves
strategy/     preflop strategy tables and the solved-flop lookup
scripts/      flop pre-solving and the run controller
deploy/       Docker Compose file and the deployment guide
tests/        pytest suite
ui/           the original PyQt desktop app (runs with `python main.py` after
              `pip install -r requirements.txt`; not maintained in this fork)
```

More detail on how the web version is put together is in [`docs/WEB.md`](docs/WEB.md).

## Testing

```bash
pytest -q
```

The suite covers the engine, bots, push/fold logic, blind levels, the web
table and the solver integration.

## License

The original project is MIT-licensed ([`LICENSE`](LICENSE)). This branch is
built and served together with TexasSolver, which is AGPL-3.0, so this branch
as a whole is distributed under the
**GNU Affero General Public License v3.0** ([`LICENSE-AGPL-3.0.txt`](LICENSE-AGPL-3.0.txt)).
If you run a modified version as a network service, you need to offer its
source to the people using it; the page footer links to it. See
[`NOTICE.md`](NOTICE.md) for details.

## Acknowledgements

- **[Poker GTO Trainer](https://github.com/haowenzheng-art/poker-gto-trainer)** by GTO Training Labs: the original project this fork builds on
- **[TexasSolver](https://github.com/bupticybee/TexasSolver)**: the open-source solver behind the postflop advice
- **[treys](https://github.com/ihendley/treys)**: hand evaluation
- **[FastAPI](https://fastapi.tiangolo.com/)** and **[Uvicorn](https://www.uvicorn.org/)**: the web server
