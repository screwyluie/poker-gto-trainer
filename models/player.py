from dataclasses import dataclass, field


@dataclass
class Player:
    name: str
    seat: int               # 0-8, fixed seat at the table
    stack: int              # current chip count
    is_human: bool = False
    hand: tuple | None = None  # (card1, card2) as treys Card objects
    is_active: bool = True      # still in the current hand (not folded)
    has_acted: bool = False     # has acted in the current betting round
    current_bet: int = 0        # amount bet in the current betting round
    total_bet: int = 0          # total amount bet in the current hand
    is_all_in: bool = False
    last_action: str | None = None
    is_eliminated: bool = False  # busted with rebuys off: out of the game for good

    def reset_for_hand(self):
        self.hand = None
        self.is_active = not getattr(self, "is_eliminated", False)
        self.has_acted = False
        self.current_bet = 0
        self.total_bet = 0
        self.is_all_in = False
        self.last_action = None

    def reset_for_round(self):
        self.has_acted = False
        self.current_bet = 0

    def can_act(self) -> bool:
        return self.is_active and not self.is_all_in

    def to_call_amount(self, current_bet: int) -> int:
        return max(0, current_bet - self.current_bet)

    def __repr__(self):
        status = "FOLD" if not self.is_active else ("ALLIN" if self.is_all_in else "OK")
        return f"Player({self.name}, seat={self.seat}, stack={self.stack}, {status})"
