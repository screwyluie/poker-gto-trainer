from dataclasses import dataclass, field
from models.player import Player

_MIDDLE_9 = ["UTG", "UTG+1", "MP1", "MP2", "LJ", "CO"]


def position_names(seated: int, table_size: int = 6) -> list[str]:
    """Position names clockwise from the button for `seated` players."""
    if seated <= 1:
        return ["BTN"][:seated]
    if seated == 2:
        return ["BTN/SB", "BB"]
    middle = seated - 3
    if middle <= 3:
        mids = ["UTG", "MP", "CO"][3 - middle:]
        if middle == 2:
            mids = ["MP", "CO"]
    else:
        mids = ["UTG"] + _MIDDLE_9[-(middle - 1):]
    return ["BTN", "SB", "BB"] + mids


@dataclass
class GameState:
    round: str = "preflop"          # preflop, flop, turn, river, showdown
    community_cards: list = field(default_factory=list)
    pot: int = 0
    current_bet: int = 0            # highest bet in the current round
    min_raise: int = 0              # minimum raise increment above current_bet
    players: list[Player] = field(default_factory=list)
    dealer_seat: int = 0
    current_seat: int = 0           # seat of the player to act
    sb_seat: int = 0
    bb_seat: int = 0
    sb_amount: int = 5
    bb_amount: int = 10
    last_raiser_seat: int | None = None  # seat of the last player who raised
    hand_number: int = 0
    is_hand_over: bool = False

    def active_players(self) -> list[Player]:
        return [p for p in self.players if p.is_active]

    def players_who_can_act(self) -> list[Player]:
        return [p for p in self.players if p.can_act()]

    def seated_players(self) -> list[Player]:
        """Players still in the game (not eliminated)."""
        return [p for p in self.players if not getattr(p, "is_eliminated", False)]

    def seats_from(self, seat: int) -> list[int]:
        """Seated players' seats clockwise starting at `seat` (inclusive)."""
        n = len(self.players)
        seated = {p.seat for p in self.seated_players()}
        return [(seat + i) % n for i in range(n) if (seat + i) % n in seated]

    def position_name(self, seat: int) -> str:
        """Position of `seat` counting only players still in the game."""
        order = self.seats_from(self.dealer_seat)
        if seat not in order:
            return ""
        names = position_names(len(order), len(self.players))
        return names[order.index(seat)]

    def get_player_at_seat(self, seat: int) -> Player | None:
        for p in self.players:
            if p.seat == seat:
                return p
        return None

    def positions_description(self, num_players: int) -> dict[int, str]:
        """Map seat index to position name based on number of players."""
        names_9 = ["UTG", "UTG+1", "LJ", "HJ", "CO", "BTN", "SB", "BB"]
        names_6 = ["LJ", "HJ", "CO", "BTN", "SB", "BB"]
        names_4 = ["HJ", "CO", "BTN", "SB"]  # BB is dealer+2
        names_3 = ["BTN/SB", "BB", "UTG"]
        names_2 = ["BTN/SB", "BB"]

        if num_players >= 7:
            names = names_9[:num_players]
        elif num_players == 6:
            names = names_6
        elif num_players == 5:
            names = ["HJ", "CO", "BTN", "SB", "BB"]
        elif num_players == 4:
            names = names_4
        elif num_players == 3:
            names = names_3
        else:
            names = names_2

        # Rotate so that BTN is always the button position
        # Actually, position depends on dealer_seat, not fixed
        # For simplicity, we'll compute dynamically
        return {}

    def spr(self, player: Player) -> float:
        """Stack-to-Pot Ratio for a player."""
        if self.pot == 0:
            return float('inf')
        return player.stack / self.pot
