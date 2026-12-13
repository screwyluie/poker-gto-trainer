"""Board widget: displays community cards and pot in 3D style.

Redesigned with:
- 3D community card area
- Prominent pot display with glow
- Street indicator with progress
- Card animations integration
"""
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel, QFrame
from PyQt6.QtCore import Qt, QSize, QTimer
from PyQt6.QtGui import (QColor, QFont, QPen, QLinearGradient,
                         QBrush, QPainter, QRadialGradient)

from ui.qt.components.card_widget import CardWidget
from ui.qt.styles.theme import theme

# Dimensions
BOARD_W = 380
BOARD_H = 184
CARD_GAP = 6
POT_HEIGHT = 36
STREET_HEIGHT = 24


class PotDisplay(QLabel):
    """Prominent pot display with glow effect."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Pot: $0", parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(POT_HEIGHT)
        self._pot_amount = 0

        # Apply 3D pot display style
        self._apply_style(0)

    def set_pot(self, amount: int):
        """Update pot amount with animation."""
        if amount == self._pot_amount:
            return

        old_amount = self._pot_amount
        self._pot_amount = amount
        self._apply_style(amount)

        # Animate count up
        if amount > old_amount:
            self._animate_countup(old_amount, amount)
        else:
            self._countup_gen = getattr(self, "_countup_gen", 0) + 1  # cancel any count-up
            self.setText(f"Pot: ${amount}")

    def _apply_style(self, amount: int):
        """Apply pot display style based on amount."""
        style = theme.get_pot_style(amount)

        # Add glow effect
        if amount >= 50:
            glow = theme.get_glow_css("hero")
        else:
            glow = ""

        self.setStyleSheet(f"""
            PotDisplay {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                            stop:0 rgba(15,23,42,0.9),
                                            stop:1 rgba(15,23,42,0.7));
                {style}
                border-radius: 8px;
                border: 2px solid rgba(251,191,36,0.5);
                {glow}
                padding: 6px 16px;
                font-family: Inter, -apple-system, sans-serif;
            }}
        """)

    def _animate_countup(self, from_amount: int, to_amount: int):
        """Animate pot counting up. A newer count-up cancels any still running."""
        if from_amount >= to_amount:
            return
        self._countup_gen = getattr(self, "_countup_gen", 0) + 1
        gen = self._countup_gen

        steps = min(10, to_amount - from_amount)
        delay = 200 // steps
        for i in range(1, steps + 1):
            value = to_amount if i == steps else from_amount + (to_amount - from_amount) * i // steps

            def update(v=value):
                if gen == self._countup_gen:
                    self.setText(f"Pot: ${v}")

            QTimer.singleShot((i - 1) * delay, update)

    def paintEvent(self, event):
        """Add subtle depth effect to pot display."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Draw top highlight (3D effect)
        highlight = QColor(255, 255, 255, 15)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(highlight)
        w = self.width()
        painter.drawRoundedRect(2, 2, w - 4, 10, 6, 6)

        painter.end()


class StreetIndicator(QFrame):
    """Street indicator with progress dots."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._current_street = ""

        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        self._setup_street_dots(layout)

    def _setup_street_dots(self, layout):
        """Create street indicator dots."""
        streets = ["PRE", "FLOP", "TURN", "RIV", "SHOW"]
        self._dots = []

        for street in streets:
            dot = QLabel(street[0])
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dot.setFixedSize(24, STREET_HEIGHT)
            dot.setFont(QFont("Inter", 9, QFont.Weight.Bold))
            dot.setStyleSheet(f"""
                QLabel {{
                    color: {theme.colors.status_inactive};
                    background-color: rgba(0,0,0,0.3);
                    border-radius: 4px;
                    padding: 2px 6px;
                }}
            """)
            layout.addWidget(dot)
            self._dots.append(dot)

        # Separator lines
        for i in range(len(streets) - 1):
            sep = QLabel("|")
            sep.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sep.setFixedWidth(8)
            sep.setStyleSheet(f"color: {theme.colors.bg_surface};")
            layout.addWidget(sep)

    def set_street(self, street: str):
        """Update current street indicator."""
        self._current_street = street

        street_map = {
            "preflop": 0,
            "flop": 1,
            "turn": 2,
            "river": 3,
            "showdown": 4,
        }

        current_idx = street_map.get(street.lower(), -1)

        for i, dot in enumerate(self._dots):
            if i <= current_idx:
                # Active dot
                bg_color = theme.colors.status_active
                text_color = theme.colors.bg_primary
            else:
                # Inactive dot
                bg_color = "rgba(255,255,255,0.1)"
                text_color = theme.colors.status_inactive

            dot.setStyleSheet(f"""
                QLabel {{
                    color: {text_color};
                    background-color: {bg_color};
                    border-radius: 4px;
                    padding: 2px 6px;
                    font-weight: {theme.typography.weight_medium};
                    font-family: Inter, -apple-system, sans-serif;
                }}
            """)


class BoardWidget(QWidget):
    """Community cards area with 3D effects."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._community_cards: list[str] = []
        self._setup_ui()

    def _setup_ui(self):
        """Setup board widget UI."""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Street indicator
        self._street_indicator = StreetIndicator(self)
        main_layout.addWidget(self._street_indicator, 0, Qt.AlignmentFlag.AlignCenter)

        # Pot display
        self._pot_display = PotDisplay(self)
        main_layout.addWidget(self._pot_display, 0, Qt.AlignmentFlag.AlignCenter)

        # Card area (3D raised effect)
        card_area = QWidget()
        card_area.setStyleSheet(f"""
            QWidget {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                            stop:0 rgba(26,54,93,0.4),
                                            stop:1 rgba(15,23,42,0.6));
                border-radius: 12px;
                border: 1px solid rgba(255,255,255,0.1);
            }}
        """)
        card_layout = QHBoxLayout(card_area)
        card_layout.setSpacing(CARD_GAP)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Community cards
        self._cards = [CardWidget(face_up=False) for _ in range(5)]
        for card in self._cards:
            card_layout.addWidget(card)

        main_layout.addWidget(card_area, 0, Qt.AlignmentFlag.AlignCenter)

        # Set widget size
        self.setFixedSize(BOARD_W, BOARD_H)

    def set_community_cards(self, cards: list[str] | None = None):
        """Set community cards with update animation."""
        self._community_cards = cards or []

        # Update each card
        for i, card_widget in enumerate(self._cards):
            if cards and i < len(cards):
                card_str = cards[i]
                # Only animate if card is new
                if (not card_widget.card_str or
                    card_widget.card_str != card_str):
                    card_widget.set_card(card_str, face_up=False)
                    # Slight delay for sequential reveal with flip animation
                    QTimer.singleShot(i * 150,
                                    lambda c=card_widget: c.flip_card(duration=300))
                else:
                    card_widget.set_card(card_str, face_up=True)
            else:
                card_widget.clear()

    def set_pot(self, pot: int):
        """Update pot display."""
        self._pot_display.set_pot(pot)

    def set_street(self, street: str):
        """Update street indicator."""
        self._street_indicator.set_street(street)

    def clear(self):
        """Clear all board displays."""
        self._community_cards = []
        for card in self._cards:
            card.clear()

        self._pot_display.set_pot(0)
        self._street_indicator.set_street("")

    def sizeHint(self):
        return QSize(BOARD_W, BOARD_H)

    def paintEvent(self, event):
        """Add subtle border effect to board area."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Draw subtle border
        painter.setPen(QPen(QColor(theme.colors.bg_surface).lighter(120), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(0, 0, self.width() - 1, self.height() - 1)

        painter.end()
