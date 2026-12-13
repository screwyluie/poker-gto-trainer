"""Game client: bridges the engine and UI via Qt signals.

Wraps the existing Table/GTOBot engine without modifying them,
emitting Qt signals for UI updates.
"""
import os
import pickle
import threading

from PyQt6.QtCore import QObject, pyqtSignal, QTimer

from engine.table import Table
from models.action import Action, ActionType
from bot.gto_bot import GTOBot
from strategy.loader import StrategyLoader
from database.session import GameSession


SAVE_PATH = os.path.join("data", "saved_game.pkl")
SAVE_VERSION = 1


class GameClient(QObject):
    """Mediates between the poker engine and the Qt UI."""

    # Signals emitted when game state changes
    hand_started = pyqtSignal(dict)       # {hand_number, num_players, ...}
    action_processed = pyqtSignal(dict)   # {seat, action, amount, ...}
    street_changed = pyqtSignal(str)      # "preflop", "flop", "turn", "river"
    hand_ended = pyqtSignal(dict)         # {winner, pot_size, hero_change, ...}
    state_updated = pyqtSignal(dict)      # full state snapshot for UI refresh
    bot_deciding = pyqtSignal(int)        # seat of bot currently deciding
    hero_turn = pyqtSignal(dict)          # {available_actions, gto_hint}
    hint_updated = pyqtSignal(dict)       # refreshed hero hint after a live solve finishes
    _live_ready = pyqtSignal()            # emitted from the solver thread
    bot_action = pyqtSignal(dict)          # {seat, action_type, amount, position}
    player_folded = pyqtSignal(int)         # seat
    # Animation signals
    card_dealt = pyqtSignal(dict)           # {seat, card_index, card_str}
    chips_bet = pyqtSignal(dict)            # {seat, amount, action_type}
    chips_to_pot = pyqtSignal(dict)         # {amount}
    winner_collects_pot = pyqtSignal(dict)   # {winner_seat, amount}
    showdown_cards = pyqtSignal(dict)        # {seat: [card1, card2], ...}
    game_over = pyqtSignal(dict)             # {won, place, hands, won_hands, ..., history}
    allin_reveal = pyqtSignal(dict)          # {seat: (card1, card2)} players in an all-in runout
    odds_updated = pyqtSignal(dict)          # {"known": {seat: (win, tie)}, "cam": {...} | None}

    def __init__(self, num_players: int = 6, stack_bb: int = 100,
                 parent: QObject | None = None):
        super().__init__(parent)
        self._hero_waiting = None
        self._live_ready.connect(self._on_live_ready)  # queued: emitted from a worker thread
        self._num_players = num_players
        self._stack_bb = stack_bb
        self._table: Table | None = None
        self._bots: dict[int, GTOBot] = {}
        self._shared_loader = StrategyLoader.get_shared()
        self._session: GameSession | None = None
        self._hand_decisions: list[dict] = []
        self._action_log: list[dict] = []   # per-hand action history for postflop hints
        self._postflop_library = None
        self._previous_street = ""  # Track street changes for animation
        self._board_shown: int | None = None  # all-in runout: board cards revealed so far
        self._revealed_seats: set[int] = set()  # bots whose cards are face up this hand
        self._hole_cam = False                  # odds from every real hand (off by default)
        self._odds_key = None
        self._odds_gen = 0
        self._rebuy_enabled = True
        self._game_over = False
        self._chip_history: list[list[int]] = []   # stacks per seat: start, then after each hand
        self._hero_results: list[int] = []         # hero's chip change in each hand played
        self._hand_start_stacks: list[int] = []

        # Card dealing animation
        self._card_deal_timer = QTimer()
        self._card_deal_timer.timeout.connect(self._deal_next_card)
        self._card_deal_timer.setSingleShot(True)
        self._dealing_cards = False
        self._deal_sequence: list[dict] = []
        self._deal_index = 0

    def new_game(self):
        """Start a new game session."""
        self._table = Table(num_players=self._num_players, stack_bb=self._stack_bb,
                            rebuy_enabled=self._rebuy_enabled)
        self._game_over = False
        self._chip_history = [[p.stack for p in self._table.state.players]]
        self._hero_results = []
        self._hand_start_stacks = []
        self._shared_loader.warmup(num_players=self._num_players,
                                    stack_depth=f"{self._stack_bb}bb")
        self._bots = {}
        for p in self._table.state.players:
            if not p.is_human:
                bot = GTOBot(p, loader=self._shared_loader)
                # Bots play pre-solved TexasSolver flops too, when the spot is covered
                bot.engine.solver_lookup = lambda state, player: self._get_postflop_hint(player)
                self._bots[p.seat] = bot
        self._session = GameSession(num_players=self._num_players,
                                     stack_depth=f"{self._stack_bb}bb")

    def start_hand(self):
        """Deal a new hand with animation."""
        if self._game_over:
            return
        self._board_shown = None
        self._revealed_seats = set()
        self._odds_key = None
        if not self._table:
            self.new_game()
        self._hand_decisions = []
        self._action_log = []
        state = self._table.start_hand()
        if getattr(self, "_live_solver", None):
            self._live_solver.cancel_except(state.hand_number)
        if self._session:
            self._session.start_hand()
        self.hand_started.emit({
            "hand_number": self._table.hand_number,
            "num_players": self._num_players,
        })
        # Chips each player had going into the hand (after any rebuy, before blinds)
        self._hand_start_stacks = [p.stack + p.total_bet for p in state.players]
        # Mark dealing before the first state emit so the UI doesn't show hole cards early
        self._dealing_cards = True
        self._emit_state()

        # Start card dealing animation
        self._deal_sequence = []
        self._deal_index = 0
        self._deal_next_card()

    def process_hero_action(self, action: Action):
        """Process a hero action from the UI."""
        if not self._table or self._table.state.is_hand_over:
            return
        state = self._table.state
        self._hero_waiting = None
        self._record_decision(0, action, "hero")
        self._log_action(0, action)

        # Emit chips bet signal for betting actions
        if action.type.value in ("bet", "raise", "call", "all-in"):
            self.chips_bet.emit({
                "seat": 0,
                "amount": action.amount or 0,
                "action_type": action.type.value,
            })

        board_before = len(state.community_cards)
        state = self._table.process_action(action)
        if not state.is_hand_over:
            self._emit_state()
            self._advance_to_next_actor()
        else:
            self._finish_hand(board_before)

    # ---- save / resume -------------------------------------------------

    def has_game(self) -> bool:
        return bool(self._table and self._table.hand_number > 0 and not self._game_over)

    def set_rebuy(self, enabled: bool):
        """Rebuys on: busted players buy back in. Off: they're out of the game."""
        self._rebuy_enabled = enabled
        if self._table:
            self._table.rebuy_enabled = enabled

    def player_names(self) -> list[str]:
        return [p.name for p in self._table.state.players] if self._table else []

    def _check_game_over(self):
        """With rebuys off: hero busted = lost; hero is the last one left = won."""
        if self._rebuy_enabled or not self._table:
            return
        hero = self._table.hero
        left = self._table.players_left()
        if hero.stack > 0 and len(left) > 1:
            return
        won = hero.stack > 0
        self._game_over = True
        res = self._hero_results
        hero_hist = [h[self._table.hero_seat] for h in self._chip_history]
        self.game_over.emit({
            "won": won,
            "place": 1 if won else len(left) + 1,
            "num_players": self._num_players,
            "hands": len(res),
            "hands_won": sum(1 for r in res if r > 0),
            "hands_lost": sum(1 for r in res if r < 0),
            "hands_even": sum(1 for r in res if r == 0),
            "biggest_win": max([r for r in res if r > 0], default=0),
            "peak": max(hero_hist) if hero_hist else 0,
            "history": [list(h) for h in self._chip_history],
            "names": self.player_names(),
            "hero_seat": self._table.hero_seat,
            "winner": left[0].name if len(left) == 1 else "",
        })

    def save_game(self, path: str = SAVE_PATH) -> bool:
        """Save the whole table (mid-hand included) so it can be resumed."""
        if not self.has_game():
            return False
        data = {
            "version": SAVE_VERSION,
            "num_players": self._num_players,
            "stack_bb": self._stack_bb,
            "table": self._table,
            "hand_decisions": self._hand_decisions,
            "action_log": getattr(self, "_action_log", None),
            "rebuy_enabled": self._rebuy_enabled,
            "chip_history": self._chip_history,
            "hero_results": self._hero_results,
            "hand_start_stacks": self._hand_start_stacks,
        }
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            pickle.dump(data, f)
        os.replace(tmp, path)
        return True

    @staticmethod
    def has_saved_game(path: str = SAVE_PATH) -> bool:
        return os.path.exists(path)

    @staticmethod
    def delete_saved_game(path: str = SAVE_PATH):
        try:
            os.remove(path)
        except OSError:
            pass

    def load_game(self, path: str = SAVE_PATH) -> bool:
        """Restore a saved table. Call resume() once the UI has been redrawn."""
        try:
            with open(path, "rb") as f:
                data = pickle.load(f)
            if data.get("version") != SAVE_VERSION:
                return False
        except Exception:
            return False
        self._num_players = data["num_players"]
        self._stack_bb = data["stack_bb"]
        self._rebuy_enabled = data.get("rebuy_enabled", True)
        self.new_game()                      # bots, session, loader warmup
        table = data["table"]
        for p in table.state.players:        # saves from before eliminations existed
            if not hasattr(p, "is_eliminated"):
                p.is_eliminated = False
        table.rebuy_enabled = self._rebuy_enabled
        self._table = table
        self._chip_history = data.get("chip_history") or [[p.stack for p in table.state.players]]
        self._hero_results = data.get("hero_results") or []
        self._hand_start_stacks = data.get("hand_start_stacks") or []
        for seat, bot in self._bots.items():  # point the bots at the restored players
            bot.player = table.state.get_player_at_seat(seat)
        self._hand_decisions = data.get("hand_decisions") or []
        if data.get("action_log") is not None:
            self._action_log = data["action_log"]
        self._dealing_cards = False
        self._previous_street = table.state.round
        if self._session and not table.state.is_hand_over:
            self._session.start_hand()
        return True

    def resume(self):
        """Continue a loaded hand: hero's turn, next bot, or hand over."""
        if not self._table:
            return
        self._emit_state()
        if self._table.state.is_hand_over:
            return
        self._advance_to_next_actor()

    def last_actions(self) -> dict:
        """{seat: "call $20"} for this street's most recent action per seat."""
        if not self._table:
            return {}
        street = self._table.state.round
        out = {}
        for d in self._hand_decisions:
            if d.get("street") == street:
                amt = d.get("amount") or 0
                out[d["seat"]] = f"{d['action']} ${amt}" if amt else d["action"]
        return out

    def set_num_players(self, n: int):
        self._num_players = n

    def set_stack_bb(self, stack_bb: int):
        """Starting stack (in big blinds) for the next new game."""
        self._stack_bb = stack_bb

    def run_it_out(self) -> dict | None:
        """After a hand ends early, show the rest of the board from the same deck.

        Display only: the hand result, pot and history are not changed.
        Returns {"board": [card strings], "hero_hand": "Two Pair"} or None.
        """
        if not self._table or not self._table.state.is_hand_over:
            return None
        state = self._table.state
        board = list(state.community_cards)
        if len(board) >= 5:
            return None
        board += [self._table.deck.deal() for _ in range(5 - len(board))]
        result = {"board": [self._card_str(c) for c in board], "hero_hand": ""}
        hero = state.get_player_at_seat(0)
        if hero and hero.hand:
            from engine.evaluator import evaluate_hand
            result["hero_hand"] = evaluate_hand(hero.hand, board).name
        return result

    def get_state_snapshot(self) -> dict:
        """Return a serializable snapshot of the current game state."""
        if not self._table:
            return {}
        s = self._table.state
        snap = {
            "round": s.round,
            "is_hand_over": s.is_hand_over,
            "pot": s.pot,
            "current_bet": s.current_bet,
            "current_seat": s.current_seat,
            "dealer_seat": s.dealer_seat,
            "community_cards": [self._card_str(c) for c in s.community_cards],
            "players": [
                {
                    "seat": p.seat,
                    "name": p.name,
                    "stack": p.stack,
                    "is_active": p.is_active,
                    "is_all_in": p.is_all_in,
                    "current_bet": p.current_bet,
                    "is_human": p.is_human,
                    "has_acted": p.has_acted,
                    "hand": (self._card_str(p.hand[0]), self._card_str(p.hand[1]))
                            if p.hand and p.is_human else None,
                    "position": self._table.get_position_name(p.seat),
                    "is_eliminated": getattr(p, "is_eliminated", False),
                }
                for p in s.players
            ],
        }
        if self._board_shown is not None:
            snap["community_cards"] = snap["community_cards"][:self._board_shown]
            snap["round"] = {0: "preflop", 3: "flop", 4: "turn"}.get(self._board_shown, "river")
            snap["is_hand_over"] = False
            snap["current_seat"] = -1
            stacks = getattr(self, "_runout_stacks", {})
            for p in snap["players"]:
                p["stack"] = stacks.get(p["seat"], p["stack"])
        return snap

    def _advance_to_next_actor(self):
        """Process only the next actor, not all bots at once."""
        if not self._table or self._table.state.is_hand_over:
            return
        state = self._table.state

        current = state.get_player_at_seat(state.current_seat)
        if not current or not current.can_act():
            return

        if current.is_human:
            # Hero's turn
            available = self._table.get_available_actions()
            pos_name = self._table.get_position_name(current.seat)
            gto_hint = self._get_gto_hint(current, available, pos_name)
            self._hero_waiting = (current, available, pos_name)
            self.hero_turn.emit({
                "available_actions": [(a.type.value, a.amount) for a in available],
                "gto_hint": gto_hint,
                "position": pos_name,
                "current_bet": state.current_bet,
                "pot": state.pot,
                "hero_stack": current.stack,
                "hero_bet": current.current_bet,
            })
        else:
            # Bot's turn - only process one bot action
            bot = self._bots.get(current.seat)
            if not bot:
                bot = GTOBot(current, loader=self._shared_loader)
                bot.engine.solver_lookup = lambda state, player: self._get_postflop_hint(player)
                self._bots[current.seat] = bot

            self.bot_deciding.emit(current.seat)
            board_before = len(state.community_cards)
            available = self._table.get_available_actions()
            pos_name = self._table.get_position_name(current.seat)
            action = bot.decide(state, available, pos_name)

            # Emit bot action signal
            self.bot_action.emit({
                "seat": current.seat,
                "action_type": action.type.value,
                "amount": action.amount,
                "position": pos_name,
            })

            # Emit chips bet signal for betting actions
            if action.type.value in ("bet", "raise", "call", "all-in"):
                self.chips_bet.emit({
                    "seat": current.seat,
                    "amount": action.amount or 0,
                    "action_type": action.type.value,
                })

            # Process action
            self._log_action(current.seat, action)
            state = self._table.process_action(action)
            self._record_decision(current.seat, action, bot.last_source)

            # Check if hand over
            if state.is_hand_over:
                self._finish_hand(board_before)
            else:
                self._emit_state()

    # ---- all-in runout ---------------------------------------------------

    RUNOUT_REVEAL_MS = 1300   # after the all-in players' cards flip
    RUNOUT_STREET_MS = 1200   # between flop, turn and river

    def _finish_hand(self, board_before: int):
        """Hand just ended. If players were all-in before the river, show it like
        a real table: flip their cards, then deal the board street by street."""
        state = self._table.state
        in_hand = [p for p in state.players if p.is_active and p.hand]
        if board_before >= 5 or len(in_hand) < 2 or len(state.community_cards) <= board_before:
            self._emit_state()
            self._end_hand()
            return
        # The engine has already paid out; show pre-payout stacks until the river is dealt
        self._runout_stacks = {p.seat: p.stack for p in state.players}
        results = self._table.get_showdown_results() or {}
        for dist in results.get("distributions", []):
            ws = dist["winners"]
            share, rem = divmod(dist["amount"], len(ws))
            for j, s in enumerate(ws):
                self._runout_stacks[s] -= share + (1 if j < rem else 0)
        self._board_shown = board_before
        self._revealed_seats = {p.seat for p in in_hand if not p.is_human}
        self._emit_state()
        self.chips_to_pot.emit({"amount": state.pot})
        self.allin_reveal.emit({p.seat: (self._card_str(p.hand[0]), self._card_str(p.hand[1]))
                                for p in in_hand if not p.is_human})
        steps = [n for n in (3, 4, 5) if n > board_before]
        delay = self.RUNOUT_REVEAL_MS
        hand_no = state.hand_number
        for n in steps:
            QTimer.singleShot(delay, lambda n=n: self._runout_step(hand_no, n))
            delay += self.RUNOUT_STREET_MS
        QTimer.singleShot(delay - self.RUNOUT_STREET_MS + 1000, lambda: self._runout_done(hand_no))

    def _runout_step(self, hand_no: int, shown: int):
        if self._table and self._table.hand_number == hand_no and self._board_shown is not None:
            self._board_shown = shown
            self._emit_state()

    def _runout_done(self, hand_no: int):
        if self._table and self._table.hand_number == hand_no and self._board_shown is not None:
            self._board_shown = None
            self._emit_state()
            self._end_hand()

    # ---- hand odds ------------------------------------------------------

    def set_hole_cam(self, enabled: bool):
        """Hole cam on: also show every player's odds from their real cards."""
        self._hole_cam = enabled
        self._odds_key = None
        self._update_odds()

    def _update_odds(self):
        """Recompute odds in the background when the cards anyone could know change.

        known: what the player can work out - their own cards, the board, and any
               cards turned face up; hands they can't see count as unknown cards.
        cam:   (hole cam only) the real odds from every hand.
        """
        if not self._table or self._dealing_cards:
            return
        state = self._table.state
        in_hand = [p for p in state.players if p.is_active and p.hand]
        n_board = len(state.community_cards) if self._board_shown is None else self._board_shown
        board = list(state.community_cards[:n_board])
        hand_over = state.is_hand_over and self._board_shown is None
        visible = {p.seat for p in in_hand
                   if p.is_human or p.seat in self._revealed_seats or hand_over}
        known_hands = {p.seat: (tuple(p.hand) if p.seat in visible else None) for p in in_hand}
        cam_hands = {p.seat: tuple(p.hand) for p in in_hand} if self._hole_cam else None
        key = (state.hand_number, tuple(board), tuple(sorted(known_hands.items(), key=lambda kv: kv[0])),
               bool(cam_hands))
        if key == self._odds_key:
            return
        self._odds_key = key
        self._odds_gen += 1
        gen = self._odds_gen
        cache = self.__dict__.setdefault("_odds_cache", {})
        if len(cache) > 64:
            cache.clear()
        k_known = ("known", tuple(board), tuple(sorted(known_hands.items(), key=lambda kv: kv[0])))
        k_cam = ("cam", tuple(board), tuple(sorted(cam_hands.items()))) if cam_hands else None

        def result():
            known = {s: v for s, v in cache.get(k_known, {}).items() if s in visible}
            return {"known": known, "cam": cache.get(k_cam) if k_cam else None,
                    "players": len(in_hand)}

        todo = [] if (k_known in cache or not visible) else [("known", k_known, known_hands)]
        if k_cam and k_cam not in cache:
            todo.append(("cam", k_cam, cam_hands))
        if not todo:
            self.odds_updated.emit(result())
            return

        def work():
            from engine.equity import equity
            for _, k, hands in todo:
                cache[k] = equity(hands, board) if len(hands) >= 2 else {s: (1.0, 0.0) for s in hands}
            if gen == self._odds_gen:
                self.odds_updated.emit(result())

        if k_known in cache or not visible:
            self.odds_updated.emit(result())   # show what we already know right away
        threading.Thread(target=work, daemon=True).start()

    def _end_hand(self):
        if not self._table:
            return
        results = self._table.get_showdown_results()
        hero = self._table.hero
        hero_change = hero.stack - (self._stack_bb * self._table.bb_amount)
        winner_name = ""
        winner_seat = 0
        pot_size = self._table.state.pot

        # What each winner actually got, across the main pot and any side pots.
        # Ties split a pot (odd chip to the first winner), same as the engine pays out.
        winnings: dict[int, int] = {}
        hand_name = ""
        if results and results.get("distributions"):
            for dist in results["distributions"]:
                ws = dist["winners"]
                share, rem = divmod(dist["amount"], len(ws))
                for j, s in enumerate(ws):
                    winnings[s] = winnings.get(s, 0) + share + (1 if j < rem else 0)
            first = results["distributions"][0]
            winner_seat = first["winners"][0]
            hand_name = first.get("hand") or ""
            names = {p.seat: p.name for p in self._table.state.players}
            winner_name = " & ".join(names[s] for s in winnings)

        # Build bot summary for the dialog — include revealed hands
        bot_cards = {}
        for p in self._table.state.players:
            if not p.is_human and p.hand:
                bot_cards[p.seat] = (
                    self._card_str(p.hand[0]), self._card_str(p.hand[1]))

        if self._session:
            self._session.end_hand(winner=winner_name, pot_size=pot_size,
                                    hero_stack_change=hero_change)

        # Emit winner collects pot signal
        self.winner_collects_pot.emit({
            "winner_seat": winner_seat,
            "amount": pot_size,
            "winnings": winnings,
        })

        # Emit showdown cards signal
        showdown_data = {
            "bot_cards": bot_cards,
        }
        if hero.hand:
            showdown_data["hero_cards"] = (
                self._card_str(hero.hand[0]),
                self._card_str(hero.hand[1]),
            )
        self.showdown_cards.emit(showdown_data)

        # Chip history / per-hand result, then knock out busted players (rebuys off)
        stacks = [p.stack for p in self._table.state.players]
        self._chip_history.append(stacks)
        if self._hand_start_stacks:
            hs = self._table.hero_seat
            self._hero_results.append(stacks[hs] - self._hand_start_stacks[hs])
        if not self._rebuy_enabled:
            self._table.update_eliminations()

        self.hand_ended.emit({
            "winnings": winnings,
            "hand_name": hand_name,
            "winner": winner_name,
            "pot_size": pot_size,
            "hero_stack_change": hero_change,
            "results": results,
            "decisions": list(self._hand_decisions),
            "bot_cards": bot_cards,
        })
        self._emit_state()          # shows OUT on busted seats right away
        self._check_game_over()

    def _emit_state(self):
        snapshot = self.get_state_snapshot()
        self.state_updated.emit(snapshot)
        self._update_odds()

        # Detect street changes and emit signals for animation
        current_street = snapshot.get("round", "")
        if self._previous_street != current_street and current_street:
            # Street changed - emit signals
            self.street_changed.emit(current_street)

            # Emit chips_to_pot signal when street changes (not at showdown)
            if current_street != "showdown":
                self.chips_to_pot.emit({
                    "amount": snapshot.get("pot", 0),
                })

            self._previous_street = current_street

        # Reset previous street when hand starts
        if current_street == "":
            self._previous_street = ""

    def _get_gto_hint(self, player, available, pos_name) -> dict | None:
        if not available:
            return None
        try:
            bot = GTOBot(player, loader=self._shared_loader)
            state = self._table.state
            from bot.strategy_query import build_query
            from bot.fallback import _hand_key
            query = build_query(state, player, pos_name)
            if query.street != "preflop":
                return self._get_postflop_hint(player)
            # Same position-aware charts the bots use
            from bot.preflop_ranges import preflop_strategy, raiser_position
            raiser = raiser_position(state) if query.scenario != "open_raise" else ""
            strategy = preflop_strategy(query.hand_name, query.position, query.scenario, raiser)
            strategy = {a: f for a, f in strategy.items() if f > 0}
            if not strategy:
                return None
            action = max(strategy, key=strategy.get)
            labels = {"open_raise": "open", "vs_raise": "vs raise", "vs_3bet": "vs 3-bet",
                      "4bet": "vs 4-bet", "allin": "vs all-in"}
            src = f"Preflop chart: {query.position} {labels.get(query.scenario, query.scenario)}"
            if raiser:
                src += f" from {raiser}"
            return {
                "strategy": strategy,
                "ev": {},
                "recommended_action": action,
                "hand_name": query.hand_name,
                "hand_strength": "",
                "source": src,
            }
        except Exception:
            return None

    def _log_action(self, seat: int, action: Action):
        """Record an action (before it is applied) for postflop hint lookups."""
        state = self._table.state
        player = state.get_player_at_seat(seat)
        if not player:
            return
        t = action.type.value
        if t == "call":
            commit_after = player.current_bet + min(player.to_call_amount(state.current_bet), player.stack)
        elif t in ("bet", "raise"):
            commit_after = action.amount
        elif t == "all_in":
            commit_after = player.current_bet + player.stack
        else:
            commit_after = player.current_bet
        self._action_log.append({
            "street": state.round,
            "seat": seat,
            "pos": self._table.get_position_name(seat),
            "type": t,
            "amount": action.amount,
            "commit_after": commit_after,
            "facing": state.current_bet,
            "pot_before": state.pot,
        })

    def _make_live_solver(self):
        """Background TexasSolver for turn/river, if the solver is installed."""
        import os
        from config.settings import load_settings
        from solver.live_solver import LiveSolver
        solver_dir = os.environ.get("TEXAS_SOLVER_DIR") or \
            load_settings().get("texas_solver_dir", "~/TexasSolver")
        live = LiveSolver(solver_dir, on_ready=lambda key: self._live_ready.emit())
        self._live_solver = live
        return live if live.available() else None

    def _on_live_ready(self):
        """A live solve finished: refresh the hero's hint if they're deciding."""
        waiting = getattr(self, "_hero_waiting", None)
        if waiting:
            hint = self._get_gto_hint(*waiting)
            self.hint_updated.emit(hint or {})

    def _get_postflop_hint(self, player) -> dict | None:
        """Solver-based hint from pre-solved flops (data/solver_postflop), if available."""
        try:
            if self._postflop_library is None:
                from strategy.postflop_library import PostflopLibrary
                self._postflop_library = PostflopLibrary(live=self._make_live_solver())
            state = self._table.state
            board = [self._card_str(c) for c in state.community_cards]
            hero_cards = [self._card_str(c) for c in player.hand]
            active = [p for p in state.players if p.is_active]
            # effective stack at the start of the street, in big blinds
            eff = min(p.stack + p.current_bet for p in active) / state.bb_amount
            two = [p for p in active if p.seat in {e["seat"] for e in self._action_log}]
            eff_chips = min(p.stack + p.current_bet for p in (two or active))
            return self._postflop_library.lookup(
                self._action_log, player.seat, hero_cards, board,
                pot_now=state.pot, current_bet=state.current_bet,
                hero_stack=player.stack, eff_stack_bb=eff,
                hand_id=state.hand_number,
                street_pot=state.pot - sum(p.current_bet for p in state.players),
                eff_stack=eff_chips,
            )
        except Exception:
            import traceback
            traceback.print_exc()
            return None

    def _record_decision(self, seat: int, action: Action, source: str):
        if not self._table:
            return
        state = self._table.state
        pos_name = self._table.get_position_name(seat)
        player = state.get_player_at_seat(seat)
        hand_str = ""
        if player and player.hand:
            from bot.fallback import _hand_key
            hand_str = _hand_key(player.hand)

        # Collect for dialog display
        self._hand_decisions.append({
            "seat": seat,
            "name": player.name if player else f"Seat{seat}",
            "position": pos_name,
            "street": state.round,
            "hand": hand_str,
            "action": action.type.value,
            "amount": action.amount,
            "source": source,
            "is_human": player.is_human if player else False,
            "pot": state.pot,
        })

        if self._session:
            self._session.record_decision(
                player_seat=seat,
                position=pos_name,
                street=state.round,
                action_taken=action.type.value,
                action_amount=action.amount,
                hand=hand_str,
                decision_source=source,
            )

    @staticmethod
    def _card_str(card_int) -> str:
        """Convert a treys card int to display string like 'As'."""
        from engine.deck import card_str
        return card_str(card_int)

    def _deal_next_card(self):
        """Deal one card at a time to each player."""
        if not self._table or not self._dealing_cards:
            return
        state = self._table.state

        # Build deal sequence if not already done
        if not self._deal_sequence:
            # Order: SB -> BB -> ... -> BTN (clockwise from SB)
            # Each player gets card 1, then card 2
            seats = state.seats_from(state.sb_seat)   # only players still in the game

            for card_idx in range(2):  # Card 1 and Card 2
                for seat in seats:
                    self._deal_sequence.append({
                        "seat": seat,
                        "card_index": card_idx,
                        "card_str": self._card_str(state.players[seat].hand[card_idx]),
                    })

        # Deal next card in sequence
        if self._deal_index < len(self._deal_sequence):
            deal_info = self._deal_sequence[self._deal_index]
            self.card_dealt.emit(deal_info)
            self._deal_index += 1

            # Schedule next card (0.2s delay between cards)
            if self._deal_index < len(self._deal_sequence):
                self._card_deal_timer.start(200)
            else:
                # All cards dealt, start preflop
                self._dealing_cards = False
                self._deal_sequence = []
                self._deal_index = 0
                self._update_odds()
                self._advance_to_next_actor()
        else:
            # Reset state
            self._dealing_cards = False
            self._deal_sequence = []
            self._deal_index = 0
