"""Table: manages the overall game flow (hands, rounds, showdown).

This is the main game controller that ties together deck, betting, pot,
and player management.
"""
from models.player import Player
from models.action import Action, ActionType
from models.game_state import GameState
from engine.deck import Deck
from engine.betting import BettingRound
from engine.pot import PotManager
from engine.evaluator import evaluate_showdown


class Table:
    def __init__(self, num_players: int = 6, sb: int = 5, bb: int = 10,
                 stack_bb: int = 100, hero_seat: int = 0, rebuy_enabled: bool = True):
        self.sb_amount = sb
        self.bb_amount = bb
        self.num_players = num_players
        self.stack_bb = stack_bb
        self.start_stack = stack_bb * bb      # rebuys get this even after the blinds go up
        self.rebuy_enabled = rebuy_enabled  # off: busted players are out of the game
        self.hero_seat = hero_seat
        self.deck = Deck()
        self.pot_manager = PotManager()
        self.state = GameState(sb_amount=sb, bb_amount=bb)
        self.dealer_seat = 0
        self.hand_number = 0

        # Create players
        self.state.players = []
        for i in range(num_players):
            stack = stack_bb * bb
            is_human = (i == hero_seat)
            name = "You" if is_human else f"Bot{i}"  # matches the table labels (Bot1 = seat 1)
            self.state.players.append(Player(
                name=name, seat=i, stack=stack, is_human=is_human
            ))

    @property
    def hero(self) -> Player:
        return self.state.get_player_at_seat(self.hero_seat)

    def start_hand(self) -> GameState:
        """Deal a new hand and set up the preflop betting round."""
        self.hand_number += 1
        self.deck.reset()
        self.pot_manager.reset()

        # Busted players rebuy, or (rebuys off) are out of the game
        self.update_eliminations()
        for p in self.state.players:
            p.reset_for_hand()

        # Deal hole cards to players still in the game
        for p in self.state.seated_players():
            p.hand = self.deck.deal_hand()

        # Rotate dealer button clockwise (skip first hand)
        if self.hand_number > 1:
            self.advance_dealer()
        elif getattr(self.state.get_player_at_seat(self.dealer_seat), "is_eliminated", False):
            self.advance_dealer()

        # Set dealer, SB, BB (counting only seated players)
        self.state.dealer_seat = self.dealer_seat
        self.state.hand_number = self.hand_number
        order = self.state.seats_from(self.dealer_seat)

        if len(order) == 2:
            # Heads-up: dealer/SB is the same, BB is the other
            self.state.sb_seat = order[0]
            self.state.bb_seat = order[1]
        else:
            self.state.sb_seat = order[1]
            self.state.bb_seat = order[2]

        # Post blinds
        sb_player = self.state.get_player_at_seat(self.state.sb_seat)
        bb_player = self.state.get_player_at_seat(self.state.bb_seat)

        self._post_blind(sb_player, self.sb_amount)
        self._post_blind(bb_player, self.bb_amount)

        # Set up preflop
        self.state.round = "preflop"
        self.state.community_cards = []
        self.state.pot = self.sb_amount + self.bb_amount
        self.state.current_bet = self.bb_amount
        self.state.min_raise = self.bb_amount  # minimum raise is 1 BB
        self.state.is_hand_over = False
        self.state.last_raiser_seat = None

        # Mark BB as having acted = False (they have the "option")
        # SB has also not acted
        # But BB's current_bet is already set from the blind
        sb_player.has_acted = False
        bb_player.has_acted = False

        # First to act preflop
        if len(order) == 2:
            # Heads-up: dealer/SB acts first preflop
            self.state.current_seat = self.state.sb_seat
        else:
            # UTG (next seated player after BB; the button when 3-handed)
            self.state.current_seat = order[3 % len(order)]
        # A short-stacked blind may already be all-in; skip anyone who can't act
        self._ensure_valid_current_seat()

        return self.state

    def set_blinds(self, sb: int, bb: int):
        """New blind level; takes effect from the next hand dealt."""
        self.sb_amount, self.bb_amount = sb, bb
        self.state.sb_amount, self.state.bb_amount = sb, bb

    def update_eliminations(self):
        """Busted players rebuy, or with rebuys off, are marked out of the game."""
        for p in self.state.players:
            if p.stack <= 0:
                if self.rebuy_enabled:
                    p.stack = getattr(self, "start_stack", None) or getattr(self, "stack_bb", 100) * self.bb_amount
                    p.is_eliminated = False
                else:
                    p.is_eliminated = True

    def players_left(self) -> list[Player]:
        """Players with chips who are still in the game."""
        return [p for p in self.state.players
                if not getattr(p, "is_eliminated", False) and p.stack > 0]

    def _post_blind(self, player: Player, amount: int):
        actual = min(amount, player.stack)
        player.stack -= actual
        player.current_bet = actual
        player.total_bet = actual
        if player.stack == 0:
            player.is_all_in = True

    def get_available_actions(self) -> list[Action]:
        """Get available actions for the current player."""
        player = self.state.get_player_at_seat(self.state.current_seat)
        if not player or not player.can_act():
            return []
        betting = BettingRound(self.state)
        return betting.get_available_actions(player)

    def process_action(self, action: Action) -> GameState:
        """Process an action from the current player."""
        player = self.state.get_player_at_seat(self.state.current_seat)
        if not player:
            return self.state

        betting = BettingRound(self.state)
        betting.process_action(player, action)

        # Check if only one player remains
        active = self.state.active_players()
        if len(active) <= 1:
            self._award_pot_last_standing(active)
            self.state.is_hand_over = True
            self.state.round = "showdown"
            return self.state

        # Check if betting round is complete
        if betting.is_complete():
            self._end_betting_round()

        # Skip to next player who can act, if needed
        self._ensure_valid_current_seat()

        return self.state

    def _ensure_valid_current_seat(self):
        """Make sure current_seat points to a player who can act, or we advance round."""
        if self.state.is_hand_over:
            return
        player = self.state.get_player_at_seat(self.state.current_seat)
        if player and not player.can_act():
            betting = BettingRound(self.state)
            next_seat = betting.get_next_seat()
            if next_seat is not None:
                self.state.current_seat = next_seat
            elif betting.is_complete():
                self._end_betting_round()

    def _end_betting_round(self):
        """Transition to the next street or showdown."""
        # Reset for next round
        for p in self.state.players:
            p.reset_for_round()

        self.state.current_bet = 0
        self.state.min_raise = self.bb_amount
        self.state.last_raiser_seat = None

        # Check if we can skip to showdown (all remaining players are all-in)
        can_act = self.state.players_who_can_act()

        if self.state.round == "preflop":
            self.state.round = "flop"
            self.state.community_cards.extend(self.deck.deal(3))
        elif self.state.round == "flop":
            self.state.round = "turn"
            self.state.community_cards.append(self.deck.deal())
        elif self.state.round == "turn":
            self.state.round = "river"
            self.state.community_cards.append(self.deck.deal())
        elif self.state.round == "river":
            self._showdown()
            return

        # If 0 or 1 players can act, run out remaining cards and go to showdown
        if len(can_act) <= 1:
            # Also check: is there anyone to act against?
            active = self.state.active_players()
            if len(active) <= 1:
                self._award_pot_last_standing(active)
                self.state.is_hand_over = True
                self.state.round = "showdown"
                return
            self._run_out_and_showdown()
            return

        # First to act postflop: first active player after dealer
        seat = self.state.dealer_seat
        num = self.num_players
        for _ in range(num):
            seat = (seat + 1) % num
            p = self.state.get_player_at_seat(seat)
            if p and p.can_act():
                self.state.current_seat = seat
                break

    def _run_out_and_showdown(self):
        """Deal remaining community cards and go to showdown."""
        while len(self.state.community_cards) < 5:
            self.state.community_cards.append(self.deck.deal())
        self._showdown()

    def _showdown(self):
        """Evaluate hands and distribute the pot."""
        active = self.state.active_players()
        if len(active) <= 1:
            self._award_pot_last_standing(active)
            self.state.is_hand_over = True
            self.state.round = "showdown"
            return

        # Evaluate hands
        hands = {}
        for p in active:
            if p.hand:
                hands[p.seat] = p.hand

        hand_results = evaluate_showdown(hands, self.state.community_cards)
        distributions = self.pot_manager.distribute(self.state.players, hand_results)

        self.state.is_hand_over = True
        self.state.round = "showdown"
        # Store results for display
        self._last_showdown = {
            'hand_results': hand_results,
            'distributions': distributions,
        }

    def _award_pot_last_standing(self, active: list[Player]):
        """Award the pot when only one player remains (everyone else folded)."""
        if not active:
            return
        winner = active[0]
        total = self.pot_manager.total_pot(self.state.players)
        winner.stack += total
        self._last_showdown = {
            'hand_results': {},
            'distributions': [{'pot_index': 0, 'amount': total, 'winners': [winner.seat], 'hand': None}],
        }

    def advance_dealer(self):
        """Move the dealer button to the next player still in the game."""
        num = self.num_players
        for _ in range(num):
            self.dealer_seat = (self.dealer_seat + 1) % num
            p = self.state.get_player_at_seat(self.dealer_seat)
            if p and p.stack > 0 and not getattr(p, "is_eliminated", False):
                break

    def get_showdown_results(self) -> dict | None:
        return getattr(self, '_last_showdown', None)

    def get_position_name(self, seat: int) -> str:
        """Position name for a seat, counting only players still in the game."""
        return self.state.position_name(seat)
