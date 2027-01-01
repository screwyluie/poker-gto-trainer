"""A poker table for the web: seats are people or bots, and every person gets
their own view of it.

No Qt here. The table runs on an asyncio loop: bots think, cards are dealt and
all-in runouts are paced with loop timers, and every change is pushed to each
connected person through a `send(user, message)` callback.

Built for multiplayer from the start. Phase 1 seats one person with bots, but
nothing below assumes there is only one person:
  * seats map to user ids; any number of seats can be people
  * view_for(user) only ever contains what that person is allowed to see:
    their own cards, cards shown down or flipped in an all-in, and (at the
    end of a hand) bots' cards. Other people's hidden cards never leave here.
  * hole-cam odds are per person and are refused at tables with more than
    one person, since they would show the other people's cards.
"""
from __future__ import annotations

import asyncio
import math
import threading
import time
from dataclasses import dataclass, field

from bot.gto_bot import GTOBot
from strategy.loader import StrategyLoader
from engine.deck import card_str
from web.core.hand_summary import hand_and_draws, summarize
from engine.table import Table
from models.action import Action, ActionType

from bot.push_fold import OpponentModel
from web.core import hints

# Pacing (seconds). The browser animates in step with these.
DEAL_CARD = 0.12          # per hole card dealt
BOT_THINK = 0.75          # bot "thinking" before it acts
STREET_PAUSE = 0.6        # after a betting round closes, before the next card
RUNOUT_REVEAL = 1.3       # all-in: after the cards flip
RUNOUT_STREET = 1.2       # all-in: between flop, turn and river
RUNOUT_END = 1.0          # all-in: after the river, before the result


@dataclass
class Seat:
    """Who sits in a seat: a person (user id) or a bot."""
    user: str | None = None       # None = bot
    name: str = ""

    @property
    def is_bot(self) -> bool:
        return self.user is None


@dataclass
class Settings:
    num_players: int = 6
    stack_bb: int = 100
    rebuy: bool = False
    blind_speed: str = "fixed"       # fixed / slow / normal / turbo (see BLIND_SPEEDS)


# Orbits per blind level (an orbit = the button going once around the players left)
BLIND_SPEEDS = {"fixed": 0, "slow": 3, "normal": 2, "turbo": 1}


def level_blinds(level: int) -> tuple[int, int]:
    """Level 0 = 5/10, then 10/20, 20/40, 25/50, 50/100, 100/200, 200/400, 250/500, ..."""
    bb = (10, 20, 40, 50)[level % 4] * 10 ** (level // 4)
    return bb // 2, bb


@dataclass
class PersonStats:
    """Per-person history for the game-over screen."""
    results: list[int] = field(default_factory=list)   # chip change each hand played
    out_place: int | None = None                       # finishing place once busted


class PokerTable:
    def __init__(self, table_id: str, settings: Settings | None = None,
                 send=None, live_solver_factory=None):
        self.id = table_id
        self.settings = settings or Settings()
        self.seats: dict[int, Seat] = {}
        self.engine: Table | None = None
        self.game_over: dict | None = None
        self.history: list[list[int]] = []        # every seat's stack: start, then after each hand
        self.stats: dict[str, PersonStats] = {}
        self.hand_decisions: list[dict] = []
        self.action_log: list[dict] = []
        self.last_result: dict | None = None
        self.hole_cam: set[str] = set()
        self.opponents = OpponentModel()          # how often each seat shoves (bots adapt)
        self._send = send or (lambda user, msg: None)
        self._live_factory = live_solver_factory
        self.on_hand_end = None          # callback(table), e.g. to save it
        self._loop: asyncio.AbstractEventLoop | None = None
        self._connected: set[str] = set()
        self._reset_transient()

    # ---- lifecycle -------------------------------------------------------

    def _reset_transient(self):
        """Runtime-only state (rebuilt after loading a saved table)."""
        self._bots: dict[int, GTOBot] = {}
        self._loader = StrategyLoader.get_shared()
        self._library = None
        self._live = None
        self._timers: list[asyncio.TimerHandle] = []
        self._phase = "idle"            # idle | dealing | acting | runout | between
        self._board_shown: int | None = None
        self._runout_stacks: dict[int, int] = {}
        self._revealed: set[int] = set()
        self._start_stacks: list[int] = []
        self._odds_cache: dict = {}
        self._odds_sent: dict[str, tuple] = {}
        self._lock = threading.Lock()

    def __getstate__(self):
        d = self.__dict__.copy()
        for k in ("_send", "_loop", "_connected", "_bots", "_loader", "_library", "_live", "on_hand_end",
                  "_timers", "_lock", "_odds_cache", "_odds_sent", "_live_factory"):
            d.pop(k, None)
        return d

    def __setstate__(self, d):
        self.__dict__.update(d)
        self.__dict__.setdefault("opponents", OpponentModel())   # saved before shove tracking
        self._send = lambda user, msg: None
        self._live_factory = None
        self.on_hand_end = None
        self._loop = None
        self._connected = set()
        phase = d.get("_phase", "idle")
        board_shown = d.get("_board_shown")
        self._reset_transient()
        # A hand saved mid-runout or mid-deal resumes from a settled point
        self._phase = phase
        self._board_shown = board_shown

    def attach(self, loop: asyncio.AbstractEventLoop, send, live_solver_factory=None):
        """Bind to a running loop and a message sender (after creating or loading)."""
        self._loop = loop
        self._send = send
        self._live_factory = live_solver_factory
        if self.engine:
            self._make_bots()
            self._resume()

    # ---- people ----------------------------------------------------------

    def person_seat(self, user: str) -> int | None:
        for s, seat in self.seats.items():
            if seat.user == user:
                return s
        return None

    def people(self) -> list[str]:
        return [s.user for s in self.seats.values() if s.user]

    def connect(self, user: str):
        self._connected.add(user)
        self._push(user)
        self._push_odds(user, force=True)
        if self._phase == "acting":
            self._push_turn(user)

    def disconnect(self, user: str):
        self._connected.discard(user)

    # ---- game setup ------------------------------------------------------

    def new_game(self, people: list[tuple[str, str]], settings: Settings | None = None):
        """people: [(user_id, display name)], seated from seat 0. Others are bots."""
        self._cancel_timer()
        if settings:
            self.settings = settings
        n = self.settings.num_players
        self.engine = Table(num_players=n, stack_bb=self.settings.stack_bb,
                            rebuy_enabled=self.settings.rebuy)
        self.seats = {}
        for i, p in enumerate(self.engine.state.players):
            if i < len(people):
                user, name = people[i]
                self.seats[i] = Seat(user=user, name=name)
                p.is_human, p.name = True, name
            else:
                self.seats[i] = Seat(user=None, name=f"Bot{i}")
                p.is_human, p.name = False, f"Bot{i}"
        self.game_over = None
        self.history = [[p.stack for p in self.engine.state.players]]
        self.stats = {u: PersonStats() for u, _ in people}
        self.opponents = OpponentModel()
        self.blind_level = 0
        self.orbits = 0.0                       # orbits played at the current level
        self.last_result = None
        self.prev_result = None
        self._phase = "between"
        self._board_shown = None
        self._loader.warmup(num_players=n, stack_depth=f"{self.settings.stack_bb}bb")
        self._library = None
        self._live = None
        self._make_bots()
        self._push_all()

    def _make_bots(self):
        self._bots = {}
        for seat, info in self.seats.items():
            if info.is_bot:
                p = self.engine.state.get_player_at_seat(seat)
                bot = GTOBot(p, loader=self._loader)
                bot.engine.solver_lookup = lambda state, player: self._postflop_hint(player)
                bot.engine.opponent_model = self.opponents
                self._bots[seat] = bot

    def set_rebuy(self, on: bool):
        self.settings.rebuy = on
        if self.engine:
            self.engine.rebuy_enabled = on
        self._push_all()

    def set_hole_cam(self, user: str, on: bool) -> bool:
        if on and len(self.people()) > 1:
            return False                       # would show other people's cards
        (self.hole_cam.add if on else self.hole_cam.discard)(user)
        self._push_odds(user, force=True)
        return True

    # ---- hand flow -------------------------------------------------------

    def next_hand(self):
        if not self.engine or self.game_over or self._phase not in ("between", "idle"):
            return False
        self.hand_decisions = []
        self.action_log = []
        if self.last_result:
            self.prev_result = self.last_result     # menu's "last hand" during the next one
        self.last_result = None
        self._revealed = set()
        self._board_shown = None
        self._odds_sent = {}
        level_up = self._maybe_level_up()
        state = self.engine.start_hand()
        self.orbits = getattr(self, "orbits", 0.0) + 1 / max(1, len(state.seated_players()))
        if level_up:
            self._push_all(events=[{"type": "level_up", **self._blinds_view()}])
        self.opponents.new_hand([p.seat for p in state.seated_players()])
        if self._live:
            self._live.cancel_except(state.hand_number)
        self._start_stacks = [p.stack + p.total_bet for p in state.players]
        if state.is_hand_over:
            self._board_shown = 0       # blinds put everyone all-in: keep the board hidden for the runout
        self._phase = "dealing"
        dealt = len(state.seated_players()) * 2
        self._push_all(events=[{"type": "deal", "hand": state.hand_number,
                                "order": state.seats_from(state.sb_seat)}])
        self._later(DEAL_CARD * dealt + 0.2, self._dealt, state.hand_number)
        return True

    def _dealt(self, hand_no: int):
        if self._hand_no() != hand_no:
            return
        self._phase = "acting"
        if self.engine.state.is_hand_over:
            # Posting the blinds put everyone all-in, so nobody had a decision and
            # the engine already played the hand out: show the runout and result.
            self._board_shown = None
            self._finish(0, [])
            return
        self._push_all_odds()
        self._advance()

    def _advance(self):
        """Move the hand on: ask the next person, or let the next bot act."""
        state = self.engine.state
        if state.is_hand_over:
            return
        cur = state.get_player_at_seat(state.current_seat)
        if not cur or not cur.can_act():
            return
        others = [p for p in state.players if p.seat != cur.seat and p.is_active and p.hand]
        if others and all(p.is_all_in for p in others) and cur.current_bet >= state.current_bet:
            # Everyone else is all-in and nothing is owed: there's no decision to
            # make (no one could call a bet), so check automatically.
            self._apply(cur.seat, Action(ActionType.CHECK), "auto")
            return
        seat = self.seats[cur.seat]
        if seat.is_bot:
            self._push_all(events=[{"type": "thinking", "seat": cur.seat}])
            self._later(BOT_THINK, self._bot_act, state.hand_number, cur.seat)
        else:
            self._push_all()
            for user in self._connected:
                if user == seat.user:
                    self._push_turn(user)

    def _bot_act(self, hand_no: int, seat: int):
        state = self.engine.state
        if self._hand_no() != hand_no or state.current_seat != seat or state.is_hand_over:
            return
        player = state.get_player_at_seat(seat)
        available = self.engine.get_available_actions()
        action = self._bots[seat].decide(state, available, self.engine.get_position_name(seat))
        self._apply(seat, action, self._bots[seat].last_source)

    def act(self, user: str, kind: str, amount: int | None = None) -> str | None:
        """A person's action from the browser. Returns an error message or None."""
        if not self.engine or self._phase != "acting":
            return "Not your turn"
        state = self.engine.state
        seat = self.person_seat(user)
        if seat is None or state.current_seat != seat or state.is_hand_over:
            return "Not your turn"
        action = self._legal_action(seat, kind, amount)
        if action is None:
            self._push_turn(user)        # hand the turn back so the buttons work again
            return "That action isn't allowed right now"
        self._apply(seat, action, "human")
        return None

    def _legal_action(self, seat: int, kind: str, amount) -> Action | None:
        """Turn a browser request into a legal engine action (never trust the browser)."""
        state = self.engine.state
        player = state.get_player_at_seat(seat)
        avail = {a.type: a for a in self.engine.get_available_actions()}
        if kind == "fold" and ActionType.FOLD in avail:
            return Action(ActionType.FOLD)
        if kind == "check" and ActionType.CHECK in avail:
            return Action(ActionType.CHECK)
        if kind == "call" and ActionType.CALL in avail:
            return avail[ActionType.CALL]
        if kind == "all_in" and (ActionType.ALL_IN in avail or any(
                a.type in (ActionType.BET, ActionType.RAISE) and a.amount >= player.stack + player.current_bet
                for a in avail.values())):
            return Action(ActionType.ALL_IN, player.stack)
        if kind in ("bet", "raise"):
            opts = [a for a in self.engine.get_available_actions()
                    if a.type in (ActionType.BET, ActionType.RAISE)]
            if not opts:
                return None
            try:
                total = int(amount)
            except (TypeError, ValueError):
                return None
            lo = min(a.amount for a in opts)
            hi = player.stack + player.current_bet
            if total >= hi:
                return Action(ActionType.ALL_IN, player.stack) if ActionType.ALL_IN in avail else None
            if total < lo:
                return None
            return Action(opts[0].type, total)
        return None

    def _apply(self, seat: int, action: Action, source: str):
        state = self.engine.state
        self._log_action(seat, action)
        self._record_decision(seat, action, source)
        board_before = len(state.community_cards)
        street_before = state.round
        if street_before == "preflop" and action.type == ActionType.ALL_IN:
            mover = state.get_player_at_seat(seat)
            if mover.current_bet + mover.stack > state.current_bet:     # a shove, not just a call
                self.opponents.saw_preflop_shove(seat)
        event = {"type": "action", "seat": seat, "action": action.type.value,
                 "amount": action.amount or 0}
        state = self.engine.process_action(action)
        if state.is_hand_over:
            self._finish(board_before, [event])
            return
        events = [event]
        if state.round != street_before:
            events.append({"type": "street", "street": state.round,
                           "board": [card_str(c) for c in state.community_cards]})
            self._push_all(events=events)
            self._push_all_odds()
            self._later(STREET_PAUSE, self._continue, state.hand_number)
        else:
            self._push_all(events=events)
            # Someone folding changes everyone's win chance; only recalculated
            # when the players in the hand actually change (deduped by key)
            self._push_all_odds()
            self._advance()

    def _continue(self, hand_no: int):
        if self._hand_no() == hand_no:
            self._advance()

    # ---- end of hand -----------------------------------------------------

    def _finish(self, board_before: int, events: list):
        state = self.engine.state
        in_hand = [p for p in state.players if p.is_active and p.hand]
        if board_before >= 5 or len(in_hand) < 2 or len(state.community_cards) <= board_before:
            self._push_all(events=events)
            self._end_hand()
            return
        # All-in before the river: flip the cards, then deal the board street by street.
        winnings = self._winnings()
        self._runout_stacks = {p.seat: p.stack - winnings.get(p.seat, 0) for p in state.players}
        self._board_shown = board_before
        self._revealed = {p.seat for p in in_hand}
        self._phase = "runout"
        events.append({"type": "allin_reveal", "seats": sorted(self._revealed)})
        self._push_all(events=events)
        self._push_all_odds()
        delay = RUNOUT_REVEAL
        for n in (3, 4, 5):
            if n > board_before:
                self._later(delay, self._runout_step, state.hand_number, n)
                last = delay
                delay += RUNOUT_STREET
        self._later(last + RUNOUT_END, self._runout_done, state.hand_number)

    def _runout_step(self, hand_no: int, shown: int):
        if self._hand_no() != hand_no or self._board_shown is None:
            return
        self._board_shown = shown
        self._push_all(events=[{"type": "street", "street": self._shown_round(),
                                "board": self._board()}])
        self._push_all_odds()

    def _runout_done(self, hand_no: int):
        if self._hand_no() != hand_no or self._board_shown is None:
            return
        self._board_shown = None
        self._end_hand()

    def _winnings(self) -> dict[int, int]:
        out: dict[int, int] = {}
        res = self.engine.get_showdown_results() or {}
        for dist in res.get("distributions", []):
            ws = dist["winners"]
            share, rem = divmod(dist["amount"], len(ws))
            for j, s in enumerate(ws):
                out[s] = out.get(s, 0) + share + (1 if j < rem else 0)
        return out

    def _end_hand(self):
        state = self.engine.state
        res = self.engine.get_showdown_results() or {}
        winnings = self._winnings()
        dists = res.get("distributions") or []
        showdown = len([p for p in state.players if p.is_active and p.hand]) > 1
        self.last_result = {
            "hand": state.hand_number,
            "winnings": winnings,
            "winners": [self.seats[s].name for s in winnings],
            "winner_seats": list(winnings),
            "hand_name": (dists[0].get("hand") or "") if dists and showdown else "",
            "pot": state.pot,
            "showdown": showdown,
            "decisions": list(self.hand_decisions),
        }
        stacks = [p.stack for p in state.players]
        self.history.append(stacks)
        for s, seat in self.seats.items():
            if seat.user and self._start_stacks and self._dealt_in(s):
                self.stats[seat.user].results.append(stacks[s] - self._start_stacks[s])
        if not self.settings.rebuy:
            self.engine.update_eliminations()
        self._phase = "between"
        self._push_all(events=[{"type": "hand_end", **self.last_result}])
        self._push_all_odds()
        self._check_game_over()
        if self.on_hand_end:
            try:
                self.on_hand_end(self)
            except Exception:
                pass

    def _dealt_in(self, seat: int) -> bool:
        return bool(self._start_stacks and self._start_stacks[seat] > 0)

    def _check_game_over(self):
        if self.settings.rebuy:
            return
        left = self.engine.players_left()
        for s, seat in self.seats.items():
            st = self.stats.get(seat.user) if seat.user else None
            if st and st.out_place is None and self.engine.state.get_player_at_seat(s).stack <= 0:
                st.out_place = len(left) + 1
        people_in = [s for s in self.seats if self.seats[s].user
                     and self.engine.state.get_player_at_seat(s).stack > 0]
        if len(left) > 1 and people_in:
            return
        winner = left[0] if len(left) == 1 else None
        self.game_over = {"winner": winner.name if winner else "",
                          "winner_seat": winner.seat if winner else None}
        self._phase = "idle"
        self._push_all(events=[{"type": "game_over"}])

    def game_over_for(self, user: str) -> dict | None:
        """The game-over summary for one person (None while they're still playing)."""
        st = self.stats.get(user)
        seat = self.person_seat(user)
        if not st or seat is None:
            return None
        busted = st.out_place is not None
        if not self.game_over and not busted:
            return None
        res = st.results
        hist = [row[seat] for row in self.history]
        won = bool(self.game_over and self.game_over.get("winner_seat") == seat)
        return {
            "won": won,
            "place": 1 if won else (st.out_place or 2),
            "num_players": self.settings.num_players,
            "hands": len(res),
            "hands_won": sum(1 for r in res if r > 0),
            "hands_lost": sum(1 for r in res if r < 0),
            "biggest_win": max([r for r in res if r > 0], default=0),
            "peak": max(hist) if hist else 0,
            "history": self.history,
            "names": [self.seats[s].name for s in sorted(self.seats)],
            "your_seat": seat,
            "winner": (self.game_over or {}).get("winner", ""),
        }

    def run_it_out(self) -> bool:
        """After a hand that ended early: show the rest of the board (no effect on chips)."""
        if self._phase != "between" or not self.engine or not self.last_result:
            return False
        state = self.engine.state
        board = list(state.community_cards)
        if len(board) >= 5 or self.last_result.get("run_out"):
            return False
        board += [self.engine.deck.deal() for _ in range(5 - len(board))]
        self.last_result["run_out"] = [card_str(c) for c in board]
        self._push_all(events=[{"type": "run_out", "board": self.last_result["run_out"]}])
        return True

    # ---- views -----------------------------------------------------------

    def _hand_no(self) -> int:
        return self.engine.state.hand_number if self.engine else -1

    def _board(self) -> list[str]:
        cards = self.engine.state.community_cards
        if self._board_shown is not None:
            cards = cards[:self._board_shown]
        return [card_str(c) for c in cards]

    def _shown_round(self) -> str:
        if self._board_shown is None:
            return self.engine.state.round
        return {0: "preflop", 3: "flop", 4: "turn"}.get(self._board_shown, "river")

    def _visible_cards(self, user: str | None) -> dict[int, list[str]]:
        """Seat -> cards this person may see right now."""
        state = self.engine.state
        mine = self.person_seat(user) if user else None
        out = {}
        hand_done = self._phase in ("between", "idle") and self.last_result is not None
        showdown = bool(self.last_result and self.last_result.get("showdown"))
        for p in state.players:
            if not p.hand:
                continue
            seat = self.seats[p.seat]
            if (p.seat == mine
                    or p.seat in self._revealed
                    or (hand_done and showdown and p.is_active)
                    or (hand_done and seat.is_bot)):        # bots' cards shown after the hand
                out[p.seat] = [card_str(c) for c in p.hand]
        return out

    def _orbits_per_level(self) -> int:
        return BLIND_SPEEDS.get(getattr(self.settings, "blind_speed", "fixed"), 0)

    def _maybe_level_up(self) -> bool:
        """Raise the blinds once the current level's orbits are played (before a deal)."""
        per = self._orbits_per_level()
        if not per or getattr(self, "orbits", 0.0) < per - 1e-9:
            return False
        self.blind_level = getattr(self, "blind_level", 0) + 1
        self.orbits = 0.0
        self.engine.set_blinds(*level_blinds(self.blind_level))
        return True

    def _blinds_view(self) -> dict:
        per = self._orbits_per_level()
        sb, bb = self.engine.sb_amount, self.engine.bb_amount
        out = {"level": getattr(self, "blind_level", 0) + 1, "sb": sb, "bb": bb, "next_in": None}
        if per:
            left = len(self.engine.players_left()) or 1
            out["next_in"] = max(1, math.ceil((per - getattr(self, "orbits", 0.0)) * left - 1e-9))
            out["next"] = level_blinds(getattr(self, "blind_level", 0) + 1)
        return out

    def _last_hand(self) -> dict | None:
        """Most recent finished hand's decisions: this one once it ends, else the previous."""
        r = self.last_result if self._phase in ("between", "idle") else None
        r = r or getattr(self, "prev_result", None)     # tables saved before this existed
        return {"hand": r["hand"], "decisions": r.get("decisions", [])} if r else None

    def _made_for(self, mine: int | None, visible: dict[int, list[str]]) -> dict | None:
        """Your best hand on the board that's showing, and what you're drawing to.
        Only while you're still in a live hand: once you fold or it ends, the hand
        breakdown covers it."""
        if mine is None or self._phase in ("idle", "between") or not visible.get(mine):
            return None
        me = self.engine.state.get_player_at_seat(mine)
        if not me.is_active or self.engine.state.is_hand_over:
            return None
        try:
            return hand_and_draws(visible[mine], self._board())
        except Exception:
            return None

    def _result_for(self, visible: dict[int, list[str]], players: list[dict]) -> dict | None:
        """The finished hand's result, plus every hand this person can see ranked on
        the final board (the run-out board if they ran it out)."""
        r = self.last_result if self._phase in ("between", "idle") else None
        if not r:
            return r
        board = r.get("run_out") or [card_str(c) for c in self.engine.state.community_cards]
        won = r.get("winnings") or {}
        rows = [{"seat": p["seat"], "name": "You" if p["is_you"] else p["name"], "cards": visible.get(p["seat"]),
                 "folded": p["folded"], "won": won.get(p["seat"], won.get(str(p["seat"]), 0))}
                for p in players]
        try:
            hands = summarize(rows, board)
        except Exception:
            hands = []
        return {**r, "hands": hands, "hands_board": board}

    def view_for(self, user: str | None) -> dict:
        """Everything one person's browser needs to draw the table."""
        if not self.engine:
            return {"table": self.id, "started": False, "settings": {"blind_speed": "fixed", **self.settings.__dict__},
                    "you": {"seat": self.person_seat(user) if user else None}}
        state = self.engine.state
        mine = self.person_seat(user) if user else None
        visible = self._visible_cards(user)
        acting = self._phase == "acting" and not state.is_hand_over
        players = []
        for p in state.players:
            stack = self._runout_stacks.get(p.seat, p.stack) if self._board_shown is not None else p.stack
            players.append({
                "seat": p.seat,
                "name": self.seats[p.seat].name,
                "is_bot": self.seats[p.seat].is_bot,
                "is_you": p.seat == mine,
                "stack": stack,
                "bet": p.current_bet if (self._board_shown is None and self._phase in ("dealing", "acting")) else 0,
                "in_hand": bool(p.is_active and p.hand),
                "folded": bool(p.hand) and not p.is_active,
                "all_in": p.is_all_in and p.is_active,
                "out": getattr(p, "is_eliminated", False),
                "position": self.engine.get_position_name(p.seat),
                "has_cards": p.hand is not None and not getattr(p, "is_eliminated", False),
                "cards": visible.get(p.seat),
                "last_action": p.last_action,
            })
        view = {
            "table": self.id,
            "started": True,
            "settings": {"blind_speed": "fixed", **self.settings.__dict__},
            "phase": self._phase,
            "hand": state.hand_number,
            "round": self._shown_round(),
            "board": self._board(),
            "pot": state.pot,
            "current_bet": state.current_bet,
            "to_act": state.current_seat if acting else None,
            "dealer": state.dealer_seat,
            "sb": state.sb_seat,
            "bb": state.bb_seat,
            "big_blind": state.bb_amount,
            "blinds": self._blinds_view(),
            "players": players,
            "result": self._result_for(visible, players),
            "last_hand": self._last_hand(),
            "game_over": self.game_over_for(user) if user else None,
            "hole_cam_allowed": len(self.people()) <= 1,
            "you": {"seat": mine, "hole_cam": user in self.hole_cam, "made": self._made_for(mine, visible)},
        }
        return view

    def turn_for(self, user: str) -> dict | None:
        """Legal actions and the GTO hint for a person whose turn it is."""
        state = self.engine.state
        seat = self.person_seat(user)
        if seat is None or self._phase != "acting" or state.current_seat != seat or state.is_hand_over:
            return None
        player = state.get_player_at_seat(seat)
        avail = self.engine.get_available_actions()
        types = {a.type: a for a in avail}
        sizes = [a.amount for a in avail if a.type in (ActionType.BET, ActionType.RAISE)]
        legal = {
            "fold": ActionType.FOLD in types,
            "check": ActionType.CHECK in types,
            "call": types[ActionType.CALL].amount if ActionType.CALL in types else None,
            "raise": ({"min": min(sizes), "max": player.stack + player.current_bet,
                       "kind": "bet" if state.current_bet == 0 else "raise"} if sizes else None),
            "all_in": player.stack if ActionType.ALL_IN in types else None,
            "your_bet": player.current_bet,
            "stack": player.stack,
        }
        return {"seat": seat, "legal": legal, "hint": self._hint(player, avail)}

    # ---- hints -----------------------------------------------------------

    def _hint(self, player, available) -> dict | None:
        return hints.gto_hint(self.engine, player, available, lambda p: self._postflop_hint(p, resolve=True),
                              getattr(self, "opponents", None))

    def _postflop_hint(self, player, resolve=False):
        if self._library is None:
            self._library = hints.make_library(self._live_solver())
        return hints.postflop_hint(self._library, self.engine, player, self.action_log, resolve)

    def _live_solver(self):
        if self._live is None and self._live_factory:
            self._live = self._live_factory(self._on_live_ready)
        return self._live

    def _on_live_ready(self, key=None):
        """Called from a solver thread: refresh the hint of whoever is deciding."""
        if self._loop:
            self._loop.call_soon_threadsafe(self._refresh_turns)

    def _refresh_turns(self):
        for user in list(self._connected):
            self._push_turn(user)

    # ---- odds ------------------------------------------------------------

    def _push_all_odds(self):
        for user in list(self._connected):
            self._push_odds(user)

    def _push_odds(self, user: str, force: bool = False):
        """Odds from what this person can see, plus hole cam if they turned it on."""
        if not self.engine or self._phase == "dealing" or not self._loop:
            return
        state = self.engine.state
        in_hand = [p for p in state.players if p.is_active and p.hand]
        board_n = len(state.community_cards) if self._board_shown is None else self._board_shown
        board = tuple(state.community_cards[:board_n])
        visible = set(self._visible_cards(user))
        known = {p.seat: (tuple(p.hand) if p.seat in visible else None) for p in in_hand}
        cam = {p.seat: tuple(p.hand) for p in in_hand} if user in self.hole_cam else None
        key = (state.hand_number, board, tuple(sorted(known.items())), bool(cam))
        if not force and self._odds_sent.get(user) == key:
            return
        self._odds_sent[user] = key
        players = len(in_hand)
        hand_no = state.hand_number

        def work():
            from engine.equity import equity
            out = {"known": {}, "cam": None, "players": players, "hand": hand_no}
            if any(known.values()) and len(known) >= 1:
                k = ("k", board, tuple(sorted(known.items())))
                if k not in self._odds_cache:
                    self._odds_cache[k] = (equity(known, list(board)) if len(known) >= 2
                                           else {s: (1.0, 0.0) for s in known})
                out["known"] = {s: v for s, v in self._odds_cache[k].items() if s in visible}
            if cam:
                k = ("c", board, tuple(sorted(cam.items())))
                if k not in self._odds_cache:
                    self._odds_cache[k] = (equity(cam, list(board)) if len(cam) >= 2
                                           else {s: (1.0, 0.0) for s in cam})
                out["cam"] = self._odds_cache[k]
            if len(self._odds_cache) > 128:
                self._odds_cache.clear()
            return out

        async def run():
            out = await self._loop.run_in_executor(None, work)
            if self._odds_sent.get(user) == key and user in self._connected:
                out["known"] = {str(s): v for s, v in out["known"].items()}
                if out["cam"]:
                    out["cam"] = {str(s): v for s, v in out["cam"].items()}
                self._send(user, {"t": "odds", **out})

        self._loop.create_task(run())

    # ---- sending ---------------------------------------------------------

    def _push(self, user: str, events=None):
        self._send(user, {"t": "update", "view": self.view_for(user), "events": events or []})

    def _push_all(self, events=None):
        for user in list(self._connected):
            self._push(user, events)

    def _push_turn(self, user: str):
        turn = self.turn_for(user)
        if turn:
            self._send(user, {"t": "turn", **turn})

    # ---- timers ----------------------------------------------------------

    def _later(self, delay: float, fn, *args):
        if self._loop is None:
            return
        self._timers = [t for t in self._timers if not t.cancelled() and t.when() > self._loop.time()]
        self._timers.append(self._loop.call_later(delay, fn, *args))

    def _cancel_timer(self):
        for t in self._timers:
            t.cancel()
        self._timers = []

    def _resume(self):
        """Pick a loaded table back up from wherever it was saved."""
        state = self.engine.state
        if self._phase == "runout" or self._board_shown is not None:
            self._board_shown = None
            self._end_hand()
        elif self._phase == "dealing":
            self._phase = "acting"
            self._advance()
        elif self._phase == "acting" and not state.is_hand_over:
            self._advance()

    # ---- bookkeeping (same records the desktop app keeps) ------------------

    def _log_action(self, seat: int, action: Action):
        state = self.engine.state
        player = state.get_player_at_seat(seat)
        t = action.type.value
        if t == "call":
            commit_after = player.current_bet + min(player.to_call_amount(state.current_bet), player.stack)
        elif t in ("bet", "raise"):
            commit_after = action.amount
        elif t == "all_in":
            commit_after = player.current_bet + player.stack
        else:
            commit_after = player.current_bet
        self.action_log.append({
            "street": state.round, "seat": seat, "pos": self.engine.get_position_name(seat),
            "type": t, "amount": action.amount, "commit_after": commit_after,
            "facing": state.current_bet, "pot_before": state.pot,
        })

    def _record_decision(self, seat: int, action: Action, source: str):
        from bot.fallback import _hand_key
        state = self.engine.state
        player = state.get_player_at_seat(seat)
        self.hand_decisions.append({
            "seat": seat,
            "name": self.seats[seat].name,
            "position": self.engine.get_position_name(seat),
            "street": state.round,
            "hand": _hand_key(player.hand) if (player.hand and self.seats[seat].is_bot) else "",
            "action": action.type.value,
            "amount": action.amount,
            "source": source,
            "is_bot": self.seats[seat].is_bot,
            "pot": state.pot,
        })
