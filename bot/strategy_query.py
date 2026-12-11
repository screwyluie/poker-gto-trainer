"""Strategy query builder: translate GameState into StrategyLoader query parameters."""
from dataclasses import dataclass

from models.game_state import GameState
from models.player import Player
from bot.fallback import _hand_key
from engine.deck import card_str


# Standard stack depth buckets (in BB)
_STACK_BUCKETS = [100, 250, 400]

# 6-max position order clockwise from dealer
_POSITIONS_6 = ["BTN", "SB", "BB", "UTG", "MP", "CO"]


@dataclass
class StrategyQuery:
    hand_name: str           # "AKs", "TT", etc.
    position: str            # "UTG", "CO", "BTN", etc.
    stack_depth: str         # "100bb", "250bb", "400bb"
    scenario: str            # "open_raise", "vs_raise", "vs_3bet", "4bet", "allin"
    street: str              # "preflop", "flop", "turn", "river"
    board: list[str]         # ["As", "Kd", "7s"] (string format)
    pot_type: str            # "srp", "3bet", "4bet"
    is_ip: bool
    num_players: int
    bet_ratio: float = 0.0   # current_bet / bb ratio for scenario classification


def build_query(state: GameState, player: Player, position_name: str = "") -> StrategyQuery:
    """Translate game state into strategy loader query parameters."""
    bb = state.bb_amount

    # Hand name from treys cards
    hand_name = _hand_key(player.hand) if player.hand else "72o"

    # Position
    position = position_name if position_name else _infer_position(state, player)

    # Stack depth: round to nearest bucket
    stack_bb = round(player.stack / bb) if bb > 0 else 100
    stack_depth = _closest_stack_depth(stack_bb)

    # Street
    num_cards = len(state.community_cards)
    street = {0: "preflop", 3: "flop", 4: "turn", 5: "river"}.get(num_cards, "preflop")

    # Board: convert treys ints to string format
    board = [card_str(c) for c in state.community_cards]

    # Preflop scenario from current_bet / BB ratio
    bet_ratio = state.current_bet / bb if bb > 0 else 0
    if bet_ratio <= 1.0:
        scenario = "open_raise"
    elif bet_ratio <= 5.0:
        scenario = "vs_raise"
    elif bet_ratio <= 15.0:
        scenario = "vs_3bet"
    elif bet_ratio < 50:
        scenario = "4bet"
    else:
        scenario = "allin"

    # Postflop pot_type from pot / BB ratio
    pot_ratio = state.pot / bb if bb > 0 else 0
    if pot_ratio <= 10:
        pot_type = "srp"
    elif pot_ratio <= 30:
        pot_type = "3bet"
    else:
        pot_type = "4bet"

    # IP/OOP: BTN and CO are IP vs BB; SB is special
    is_ip = _infer_is_ip(position, state, player)

    # Num players
    num_players = len(state.active_players())

    return StrategyQuery(
        hand_name=hand_name,
        position=position,
        stack_depth=stack_depth,
        scenario=scenario,
        street=street,
        board=board,
        pot_type=pot_type,
        is_ip=is_ip,
        num_players=num_players,
        bet_ratio=bet_ratio,
    )


def _closest_stack_depth(stack_bb: int) -> str:
    """Round to nearest standard stack depth bucket."""
    closest = min(_STACK_BUCKETS, key=lambda b: abs(b - stack_bb))
    return f"{closest}bb"


def _infer_position(state: GameState, player: Player) -> str:
    """Position name relative to the dealer, counting only players still in the game."""
    if not state.players:
        return "BTN"
    return state.position_name(player.seat) or "BTN"


def _infer_is_ip(position: str, state: GameState, player: Player) -> bool:
    """Determine if player is in position (IP) postflop."""
    # BTN and CO are IP vs BB; everyone else is OOP
    ip_positions = {"BTN", "CO", "BTN/SB"}
    return position in ip_positions
