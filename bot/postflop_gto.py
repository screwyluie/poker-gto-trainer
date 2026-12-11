"""Postflop GTO strategy module.

Implements mathematically optimal postflop decisions based on:
- Hand strength (equity vs ranges)
- Position (IP/OOP advantage)
- Pot odds
- Stack-to-pot ratio (SPR)
- Board texture
- Blocker effects
"""
import random
from enum import Enum
from typing import Dict, Tuple
from treys import Card

from engine.evaluator import equity_montecarlo


class Street(Enum):
    """Poker streets."""
    PREFLOP = "preflop"
    FLOP = "flop"
    TURN = "turn"
    RIVER = "river"


class HandCategory(Enum):
    """Hand strength categories for postflop decisions."""
    OVERPAIR = "overpair"           # AA-KK-QQ on low board
    TOP_PAIR = "top_pair"           # Top pair with good kicker
    STRONG_PAIR = "strong_pair"     # Good second pair / underpair
    MEDIUM_PAIR = "medium_pair"     # Medium pairs with equity
    WEAK_PAIR = "weak_pair"         # Low pairs, vulnerable
    TWO_PAIR = "two_pair"           # Two pair
    TRIPS = "trips"                 # Three of a kind (set on board)
    SET = "set"                     # Three of a kind (pocket pair)
    STRAIGHT = "straight"           # Straight
    FLUSH = "flush"                 # Flush
    FULL_HOUSE = "full_house"       # Full house
    QUADS = "quads"                 # Four of a kind
    STRAIGHT_FLUSH = "straight_flush"
    HIGH_CARD = "high_card"         # High card only
    DRAW = "draw"                   # Strong draws (OESD, FD+)
    WEAK_DRAW = "weak_draw"         # Gutshots, two overcards


class BoardTexture(Enum):
    """Board texture classification."""
    DRY = "dry"                     # No draws, low cards
    WET = "wet"                     # Many draws possible
    COORDINATED = "coordinated"     # Connected cards, possible straights
    PAIRED = "paired"               # Paired board
    HIGH = "high"                   # High cards
    LOW = "low"                     # Low cards
    RAINBOW = "rainbow"             # No flush possible
    TWO_TONE = "two_tone"           # One flush draw possible
    MONOTONE = "monotone"           # Three of same suit (flush possible)


class HandClassifier:
    """Classifies a hand on a board into a strength category.

    Card ranks come from treys' Card.get_rank_int: 0 = deuce ... 12 = ace.
    Only made hands the hero actually contributes to count (a pair on the
    board alone is not "our" pair).
    """

    _GOOD_KICKER = 10  # queen or better counts as a good top-pair kicker

    @staticmethod
    def classify(hand: list[int], board: list[int]) -> HandCategory:
        if not board:
            return HandCategory.HIGH_CARD
        from treys import Evaluator
        ev = Evaluator()
        score = ev.evaluate(list(board), list(hand))
        rank_class = ev.get_rank_class(score)  # 1 SF, 2 quads, 3 FH, 4 flush, 5 straight, 6 trips, 7 two pair, 8 pair, 9 high

        # On a 5-card board, "playing the board" means we contribute nothing
        if len(board) == 5 and ev.evaluate(list(board[:3]), list(board[3:])) == score:
            return HandCategory.HIGH_CARD

        h = [Card.get_rank_int(c) for c in hand]
        b = [Card.get_rank_int(c) for c in board]
        pocket_pair = h[0] == h[1]
        board_counts = {r: b.count(r) for r in set(b)}
        board_sorted = sorted(set(b), reverse=True)
        top = board_sorted[0]

        if rank_class == 1:
            return HandCategory.STRAIGHT_FLUSH
        if rank_class == 2:
            return HandCategory.QUADS
        if rank_class == 3:
            return HandCategory.FULL_HOUSE
        if rank_class == 4:
            return HandCategory.FLUSH
        if rank_class == 5:
            return HandCategory.STRAIGHT
        if rank_class == 6:
            if pocket_pair and h[0] in board_counts:
                return HandCategory.SET
            if any(board_counts.get(r, 0) == 2 for r in h):
                return HandCategory.TRIPS
            return HandClassifier._pair_or_draw(h, b, hand, board, None)  # trips on board
        if rank_class == 7:
            paired = [r for r in set(h) if r in board_counts]
            if not pocket_pair and len(paired) == 2:
                return HandCategory.TWO_PAIR
            # One of the pairs is on the board: we really have one pair
            return HandClassifier._pair_or_draw(h, b, hand, board, paired)
        if rank_class == 8:
            return HandClassifier._pair_or_draw(h, b, hand, board,
                                                [r for r in set(h) if r in board_counts])
        return HandClassifier._pair_or_draw(h, b, hand, board, [])

    @staticmethod
    def _pair_or_draw(h, b, hand, board, paired) -> HandCategory:
        """Category for hands that are at most one pair of our own."""
        board_sorted = sorted(set(b), reverse=True)
        top = board_sorted[0]
        second = board_sorted[1] if len(board_sorted) > 1 else -1
        category = HandCategory.HIGH_CARD
        if h[0] == h[1] and h[0] not in b:
            if h[0] > top:
                category = HandCategory.OVERPAIR
            elif h[0] > second:
                category = HandCategory.STRONG_PAIR
            else:
                category = HandCategory.WEAK_PAIR
        elif paired:
            r = max(paired)
            kicker = h[0] if h[1] == r else h[1]
            if r == top:
                category = (HandCategory.TOP_PAIR if kicker >= HandClassifier._GOOD_KICKER
                            else HandCategory.STRONG_PAIR)
            elif r == second:
                category = HandCategory.MEDIUM_PAIR
            else:
                category = HandCategory.WEAK_PAIR

        if len(board) < 5:
            draw = HandClassifier.draw_strength(hand, board)
            if draw == 2 and category in (HandCategory.HIGH_CARD, HandCategory.WEAK_PAIR,
                                          HandCategory.MEDIUM_PAIR):
                return HandCategory.DRAW
            if category == HandCategory.HIGH_CARD:
                overcards = h[0] > top and h[1] > top
                if draw == 1 or (overcards and len(board) == 3):
                    return HandCategory.WEAK_DRAW
        return category

    @staticmethod
    def draw_strength(hand, board) -> int:
        """2 = flush draw or open-ended straight draw, 1 = gutshot, 0 = none."""
        cards = list(hand) + list(board)
        # Flush draw: four of a suit, at least one of them ours
        for suit in {Card.get_suit_int(c) for c in cards}:
            n = sum(1 for c in cards if Card.get_suit_int(c) == suit)
            mine = sum(1 for c in hand if Card.get_suit_int(c) == suit)
            if n == 4 and mine >= 1:
                return 2
        # Straight draws: ranks that would complete a straight using a hole card
        def ranks_of(cs):
            rs = {Card.get_rank_int(c) for c in cs}
            if 12 in rs:
                rs.add(-1)  # ace plays low too
            return rs

        def has_straight(rs):
            return any(all((s + i) in rs for i in range(5)) for s in range(-1, 9))

        all_ranks = ranks_of(cards)
        board_ranks = ranks_of(board)
        if has_straight(all_ranks):
            return 0
        outs = 0
        for r in range(13):
            add = {r} | ({-1} if r == 12 else set())
            if has_straight(all_ranks | add) and not has_straight(board_ranks | add):
                outs += 1
        return 2 if outs >= 2 else (1 if outs == 1 else 0)


class BoardAnalyzer:
    """Analyzes board texture and characteristics."""

    @staticmethod
    def get_texture(board: list[int]) -> list[BoardTexture]:
        """Get list of board texture characteristics."""
        if len(board) < 3:
            return []

        textures = []

        # Get suits and ranks
        suits = [Card.get_suit_int(c) for c in board]
        ranks = [Card.get_rank_int(c) for c in board]

        # Check for flush possibilities
        suit_counts = {}
        for suit in suits:
            suit_counts[suit] = suit_counts.get(suit, 0) + 1

        max_same_suit = max(suit_counts.values()) if suit_counts else 0
        if max_same_suit == 3:
            textures.append(BoardTexture.MONOTONE)
        elif max_same_suit == 2:
            textures.append(BoardTexture.TWO_TONE)
        else:
            textures.append(BoardTexture.RAINBOW)

        # Check for paired board
        if len(set(ranks)) < len(ranks):
            textures.append(BoardTexture.PAIRED)

        # Check for high/low cards
        avg_rank = sum(ranks) / len(ranks)
        if avg_rank >= 8:  # T+ (treys ranks: 0 = deuce, 8 = ten)
            textures.append(BoardTexture.HIGH)
        else:
            textures.append(BoardTexture.LOW)

        # Check for connectedness (straight possibilities)
        unique_ranks = sorted(set(ranks))
        is_connected = False
        for i in range(len(unique_ranks) - 1):
            if unique_ranks[i + 1] - unique_ranks[i] == 1:
                is_connected = True
                break

        if is_connected:
            textures.append(BoardTexture.COORDINATED)
        elif len(unique_ranks) == 3 and max(unique_ranks) - min(unique_ranks) <= 4:
            textures.append(BoardTexture.WET)
        else:
            textures.append(BoardTexture.DRY)

        return textures

    @staticmethod
    def get_pot_odds(pot: int, to_call: int) -> float:
        """Calculate pot odds (equity needed to call)."""
        if pot + to_call == 0:
            return 0.0
        return to_call / (pot + to_call)

    @staticmethod
    def get_spr(hero_stack: int, pot: int) -> float:
        """Calculate stack-to-pot ratio."""
        if pot == 0:
            return float('inf')
        return hero_stack / pot


class PostflopStrategy:
    """Postflop strategy by hand category, position, street and bet size.

    Hand-built approximation of solver tendencies: value-bet strong hands,
    bluff some air, continue against bets roughly in line with pot odds.
    """

    # First to act (no bet yet): (bet 75% pot, bet 33% pot); the rest checks
    _OPEN = {
        HandCategory.STRAIGHT_FLUSH: (0.35, 0.30),
        HandCategory.QUADS: (0.35, 0.30),
        HandCategory.FULL_HOUSE: (0.40, 0.30),
        HandCategory.FLUSH: (0.50, 0.25),
        HandCategory.STRAIGHT: (0.50, 0.25),
        HandCategory.SET: (0.50, 0.25),
        HandCategory.TRIPS: (0.40, 0.30),
        HandCategory.TWO_PAIR: (0.45, 0.30),
        HandCategory.OVERPAIR: (0.35, 0.35),
        HandCategory.TOP_PAIR: (0.25, 0.40),
        HandCategory.STRONG_PAIR: (0.08, 0.32),
        HandCategory.MEDIUM_PAIR: (0.00, 0.20),
        HandCategory.WEAK_PAIR: (0.00, 0.12),
        HandCategory.DRAW: (0.30, 0.25),
        HandCategory.WEAK_DRAW: (0.05, 0.25),
    }
    # Pure air: bluff more often on the flop, bigger and more polarised on the river
    _AIR_OPEN = {Street.FLOP: (0.05, 0.20), Street.TURN: (0.08, 0.07), Street.RIVER: (0.12, 0.0)}

    # Facing a ~half-pot bet: (raise, call); the rest folds
    _DEFEND = {
        HandCategory.STRAIGHT_FLUSH: (0.50, 0.50),
        HandCategory.QUADS: (0.50, 0.50),
        HandCategory.FULL_HOUSE: (0.50, 0.50),
        HandCategory.FLUSH: (0.40, 0.60),
        HandCategory.STRAIGHT: (0.40, 0.60),
        HandCategory.SET: (0.45, 0.55),
        HandCategory.TRIPS: (0.25, 0.75),
        HandCategory.TWO_PAIR: (0.30, 0.68),
        HandCategory.OVERPAIR: (0.12, 0.84),
        HandCategory.TOP_PAIR: (0.08, 0.86),
        HandCategory.STRONG_PAIR: (0.03, 0.72),
        HandCategory.MEDIUM_PAIR: (0.00, 0.55),
        HandCategory.WEAK_PAIR: (0.00, 0.35),
        HandCategory.DRAW: (0.20, 0.65),
        HandCategory.WEAK_DRAW: (0.04, 0.36),
        HandCategory.HIGH_CARD: (0.04, 0.04),
    }
    _VALUE = {HandCategory.STRAIGHT_FLUSH, HandCategory.QUADS, HandCategory.FULL_HOUSE,
              HandCategory.FLUSH, HandCategory.STRAIGHT, HandCategory.SET,
              HandCategory.TRIPS, HandCategory.TWO_PAIR}

    @staticmethod
    def get_action_frequencies(hand, board, is_ip, street=Street.FLOP, facing_bet=False,
                               pot=0, to_call=0, hero_stack=0) -> Dict[str, float]:
        category = HandClassifier.classify(hand, board)
        if facing_bet:
            return PostflopStrategy._defend(category, street, pot, to_call)
        return PostflopStrategy._open(category, street, is_ip, pot, hero_stack)

    @staticmethod
    def _open(category, street, is_ip, pot, hero_stack) -> Dict[str, float]:
        if category == HandCategory.HIGH_CARD:
            big, small = PostflopStrategy._AIR_OPEN[street]
        else:
            big, small = PostflopStrategy._OPEN.get(category, (0.0, 0.0))
        if not is_ip:
            # Out of position checks more; monsters still bet (or check-raise)
            mult = 0.85 if category in PostflopStrategy._VALUE else 0.7
            big, small = big * mult, small * mult
        if pot and hero_stack / max(pot, 1) < 2 and category in PostflopStrategy._VALUE:
            big, small = big + small, 0.0  # low stack-to-pot: bet big with value
        return {"bet_75": big, "bet_33": small, "check": max(0.0, 1.0 - big - small)}

    @staticmethod
    def _defend(category, street, pot, to_call) -> Dict[str, float]:
        if street == Street.RIVER and category in (HandCategory.DRAW, HandCategory.WEAK_DRAW):
            category = HandCategory.HIGH_CARD
        raise_f, call_f = PostflopStrategy._DEFEND.get(category, (0.0, 0.0))
        pot_before = max(pot - to_call, 1)
        size = to_call / pot_before  # bet as a fraction of the pot before it
        if category not in PostflopStrategy._VALUE:
            # Continue less against bigger bets, more against small ones
            factor = min(1.4, max(0.35, 0.75 / (size + 0.25)))
            call_f = min(1.0 - raise_f, call_f * factor)
            if category in (HandCategory.DRAW, HandCategory.WEAK_DRAW) and street == Street.TURN:
                call_f *= 0.7  # one card to come: draws need better odds
        return {"raise": raise_f, "call": call_f, "fold": max(0.0, 1.0 - raise_f - call_f)}

    @staticmethod
    def get_equity_adjusted_frequencies(hand, board, is_ip, pot=0, to_call=0, hero_stack=0,
                                        num_simulations=500) -> Dict[str, float]:
        """Kept for API compatibility; uses the category strategy."""
        return postflop_decision(hand, board, is_ip, to_call > 0, pot, to_call, hero_stack)


def _street_of(board) -> Street:
    return {3: Street.FLOP, 4: Street.TURN}.get(len(board), Street.RIVER)


# Convenience function for direct use
def postflop_decision(hand: list[int], board: list[int], is_ip: bool, facing_bet: bool = False,
                      pot: int = 0, to_call: int = 0, hero_stack: int = 0,
                      use_equity: bool = False) -> Dict[str, float]:
    """Get postflop action frequencies (bet_75/bet_33/check, or raise/call/fold)."""
    return PostflopStrategy.get_action_frequencies(
        hand, board, is_ip, _street_of(board), facing_bet, pot, to_call, hero_stack)
