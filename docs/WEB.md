# Web version

The trainer runs as a web app: the server runs every table (engine, bots,
hints, odds, TexasSolver) and the browser only draws the table.

Deploying to a server: see `deploy/README.md`.

## Run it locally

```
pip install -r requirements-web.txt
DEV=1 uvicorn web.server:app --port 8000
# open http://localhost:8000/?user=yourname
```

`DEV=1` skips the proxy login and lets you choose a user with `?user=`.
Never set it on the real server.

## Layout

- `web/core/table.py`: `PokerTable`. Seats are people or bots, `view_for(user)`
  is what one person may see, and timers pace bots, dealing and all-in runouts.
- `web/core/hints.py`: preflop chart and TexasSolver postflop hints.
- `web/server.py`: FastAPI app, proxy login, session cookie, WebSocket, saving.
- `web/static/`: the browser UI (`index.html`, `app.css`, `app.js`, plain JS with no build step). `debug.html` is the plain text test page.

Phase 1 gives each person their own table (`solo:<user>`). Multiplayer adds
shared tables to the same `Hub.tables` map. `PokerTable` already supports
several people per table.

## Privacy rules (enforced on the server)

- A person sees their own cards, cards flipped in an all-in, cards shown down
  at showdown, and bots' cards after the hand. Never another person's hidden
  or folded cards.
- Hole cam odds are only computed for the person who turned it on, and are
  refused at tables with more than one person.
- Actions from the browser are checked against the legal actions; a bad
  amount or an out-of-turn action is refused.

## Protocol (JSON over `/ws`)

Browser to server:

| message | meaning |
|---|---|
| `{"t":"new_game","players":6,"stack_bb":100,"rebuy":false}` | new game, deals the first hand |
| `{"t":"next_hand"}` | deal the next hand |
| `{"t":"act","type":"fold|check|call|bet|raise|all_in","amount":N}` | your action (`amount` = raise-to total) |
| `{"t":"run_out"}` | after a hand that ended early, show the rest of the board |
| `{"t":"rebuy","on":true}` | busted players buy back in |
| `{"t":"hole_cam","on":true}` | real odds for every hand (solo tables only) |

Server to browser:

| message | meaning |
|---|---|
| `{"t":"update","view":{...},"events":[...]}` | the whole table as you may see it, plus what just happened (`deal`, `thinking`, `action`, `street`, `allin_reveal`, `hand_end`, `run_out`, `game_over`) |
| `{"t":"turn","legal":{...},"hint":{...}}` | it's your turn: legal actions and the GTO hint (sent again when a live solve finishes) |
| `{"t":"odds","known":{seat:[win,tie]},"cam":{...}|null,"players":N}` | win/tie odds |
| `{"t":"error","message":"..."}` | a request was refused |

## Server settings (environment)

| variable | default | |
|---|---|---|
| `TRUST_PROXY_AUTH` | off | `1`: take the user name from the proxy's Basic login (NPM access list with Pass Auth to Host). Only with no published ports |
| `PROXY_SECRET` | | alternative: proxy sends `X-Remote-User` plus this secret in `X-Proxy-Secret` |
| `SESSION_KEY` | required | signs the session cookie (`openssl rand -hex 32`) |
| `SOURCE_URL` | | link to this code, shown in the page footer (AGPL) |
| `DATA_DIR` | `data/web` | saved tables |
| `TEXAS_SOLVER_DIR` | `~/TexasSolver` | live turn/river solving |
| `LIVE_SOLVES` | `1` | live solves at once; others wait their turn |
| `SOLVER_THREADS` | cores - 1 | threads per live solve |
