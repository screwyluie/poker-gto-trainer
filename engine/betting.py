"""Betting round logic with full action tracking.

Key invariants:
1. A betting round ends when every player who can act has acted AND
   all active non-all-in players have equal current_bet.
2. The big blind has an "option" preflop: if everyone just calls,
   BB gets to check or raise.
3. When a raise occurs, has_acted resets for all players except the raiser,
   so everyone gets a chance to respond.
4. All-in players are skipped for action but their chips stay in the pot.
"""
from models.player import Player
from models.action import Action, ActionType
from models.game_state import GameState


class BettingRound:
    """Manages a single betting round (preflop/flop/turn/river)."""

    def __init__(self, state: GameState):
        self.state = state

    def get_next_seat(self) -> int | None:
        """Find the next seat that should act, or None if round is complete."""
        seat = self.state.current_seat
        num = len(self.state.players)

        for _ in range(num):
            player = self.state.get_player_at_seat(seat)
            if player and player.can_act() and not player.has_acted:
                return seat
            seat = (seat + 1) % num

        return None

    def is_complete(self) -> bool:
        """Check if the betting round is over.

        A round is complete when:
        - Only 0 or 1 players can act (everyone else folded or is all-in)
        - All players who can act have acted AND have equal current_bet
        """
        can_act = self.state.players_who_can_act()

        if len(can_act) == 0:
            return True

        if len(can_act) == 1:
            # Round is complete if this player has acted or can't match bet
            p = can_act[0]
            if p.has_acted and p.current_bet == self.state.current_bet:
                return True
            # One player left facing a bet - they still need to act
            if not p.has_acted:
                return False
            # If their bet matches, round is done
            return p.current_bet == self.state.current_bet

        # Multiple players can act - check if all have acted at the current bet level
        for p in can_act:
            if not p.has_acted:
                return False
            if p.current_bet != self.state.current_bet:
                return False

        return True

    def get_available_actions(self, player: Player) -> list[Action]:
        """Return the list of legal actions for a player."""
        actions = []
        to_call = player.to_call_amount(self.state.current_bet)

        if to_call == 0:
            # No bet to match
            actions.append(Action(ActionType.CHECK))
            # Can bet (opening)
            min_bet = self.state.bb_amount
            max_bet = player.stack + player.current_bet  # total they can put in
            if min_bet <= player.stack:
                actions.append(Action(ActionType.BET, min_bet))
                if max_bet > min_bet:
                    # Pot-sized bet as a suggestion
                    pot_bet = self.state.pot
                    suggested = min(pot_bet, max_bet)
                    if suggested >= min_bet:
                        actions.append(Action(ActionType.BET, suggested))
            # Going all-in is always an option when you have chips
            # (it used to be offered only when facing a bet)
            if player.stack > 0:
                actions.append(Action(ActionType.ALL_IN, player.stack))
        else:
            # Facing a bet
            actions.append(Action(ActionType.FOLD))

            if to_call >= player.stack:
                # Can only go all-in to call
                actions.append(Action(ActionType.ALL_IN, player.stack))
            else:
                actions.append(Action(ActionType.CALL, to_call))

                # Can raise
                min_raise_total = self.state.current_bet + self.state.min_raise
                max_raise_total = player.current_bet + player.stack

                # Check if player can raise at all (have enough stack)
                raise_cost = min_raise_total - player.current_bet
                if raise_cost >= player.stack:
                    # The smallest raise takes every chip (or more): that's an all-in
                    actions.append(Action(ActionType.ALL_IN, player.stack))
                else:
                    # Normal raise is possible
                    actions.append(Action(ActionType.RAISE, min_raise_total))
                    # Suggested pot-sized raise
                    pot_raise = self.state.pot + to_call + self.state.pot
                    suggested_raise = min(pot_raise, max_raise_total)
                    if suggested_raise >= min_raise_total and suggested_raise != min_raise_total:
                        actions.append(Action(ActionType.RAISE, suggested_raise))
                    # All-in option
                    if max_raise_total > min_raise_total:
                        actions.append(Action(ActionType.ALL_IN, player.stack))

        return actions

    def process_action(self, player: Player, action: Action) -> None:
        """Process a player's action and update game state."""
        to_call = player.to_call_amount(self.state.current_bet)

        if action.type == ActionType.FOLD:
            player.is_active = False
            player.last_action = "fold"

        elif action.type == ActionType.CHECK:
            player.last_action = "check"

        elif action.type == ActionType.CALL:
            call_amount = min(to_call, player.stack)
            player.stack -= call_amount
            player.current_bet += call_amount
            player.total_bet += call_amount
            self.state.pot += call_amount
            if player.stack == 0:
                player.is_all_in = True
            player.last_action = f"call {call_amount}"

        elif action.type == ActionType.BET:
            bet_amount = min(action.amount, player.stack)
            player.stack -= bet_amount
            player.current_bet = bet_amount
            player.total_bet += bet_amount
            self.state.pot += bet_amount
            if player.stack == 0:
                player.is_all_in = True
            # Update min_raise and current_bet
            self.state.min_raise = max(self.state.min_raise, bet_amount - self.state.current_bet)
            self.state.current_bet = bet_amount
            self.state.last_raiser_seat = player.seat
            player.last_action = f"bet {bet_amount}"

        elif action.type == ActionType.RAISE:
            # action.amount is the TOTAL amount to make it (current_bet of the raiser)
            raise_total = action.amount  # total bet the player wants to have
            actual_cost = min(raise_total - player.current_bet, player.stack)
            new_total_bet = player.current_bet + actual_cost

            player.stack -= actual_cost
            player.current_bet = new_total_bet
            player.total_bet += actual_cost
            self.state.pot += actual_cost

            if player.stack == 0:
                player.is_all_in = True

            # Update raise tracking
            raise_increment = new_total_bet - self.state.current_bet
            self.state.min_raise = max(self.state.min_raise, raise_increment)
            self.state.current_bet = new_total_bet
            self.state.last_raiser_seat = player.seat
            player.last_action = f"raise to {new_total_bet}"

        elif action.type == ActionType.ALL_IN:
            all_in_amount = player.stack
            player.stack = 0
            player.current_bet += all_in_amount
            player.total_bet += all_in_amount
            self.state.pot += all_in_amount
            player.is_all_in = True

            new_bet = player.current_bet
            if new_bet > self.state.current_bet:
                # This is a raise via all-in
                raise_increment = new_bet - self.state.current_bet
                self.state.min_raise = max(self.state.min_raise, raise_increment)
                self.state.current_bet = new_bet
                self.state.last_raiser_seat = player.seat
                player.last_action = f"all-in {all_in_amount} (raise)"
            else:
                player.last_action = f"all-in {all_in_amount} (call)"

        # Mark player as having acted
        player.has_acted = True

        # If this was a raise (not all-in), reset has_acted for everyone else
        # so they get a chance to respond
        if action.type in (ActionType.RAISE, ActionType.BET):
            self._reset_acted_except(player.seat)
        elif action.type == ActionType.ALL_IN and player.current_bet >= self.state.current_bet:
            # All-in that functions as a raise also resets
            self._reset_acted_except(player.seat)

        # Advance to next player
        self._advance_seat()

    def _reset_acted_except(self, raiser_seat: int):
        """Reset has_acted for all players except the raiser."""
        for p in self.state.players:
            if p.seat != raiser_seat and p.can_act():
                p.has_acted = False

    def _advance_seat(self):
        """Move current_seat to the next player who needs to act."""
        num = len(self.state.players)
        seat = self.state.current_seat

        for _ in range(num):
            seat = (seat + 1) % num
            player = self.state.get_player_at_seat(seat)
            if player and player.can_act() and not player.has_acted:
                self.state.current_seat = seat
                return

        # No one left to act
        self.state.current_seat = seat
