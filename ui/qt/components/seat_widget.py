"""Seat widget: displays a player as a circular badge with cards, chips, and status.

Redesigned with:
- Circular badge design
- Glowing border effects
- Avatar/name display
- Compact card layout
- Action indicators
- Chip stack integration
"""
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QColor, QFont, QPen, QRadialGradient, QPainter

from ui.qt.components.card_widget import CardWidget
from ui.qt.styles.theme import theme

# Seat dimensions
SEAT_SIZE = 100
AVATAR_SIZE = 40
CARD_SIZE_W = 50
CARD_SIZE_H = 72


class CircularBadge(QWidget):
    """A circular badge container for player info."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._is_hero = False
        self._is_active = True
        self._is_current = False
        self._glow_intensity = 0.0
        self.setFixedSize(SEAT_SIZE, SEAT_SIZE + 50)

    def set_state(self, is_hero: bool, is_active: bool, is_current: bool):
        """Update badge state."""
        self._is_hero = is_hero
        self._is_active = is_active
        self._is_current = is_current
        self.update()

    def paintEvent(self, event):
        """Paint circular badge with glow effects."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx, cy = SEAT_SIZE / 2, SEAT_SIZE / 2
        radius = 40

        # Get border style
        border_color, border_width, has_glow = theme.get_seat_border_style(
            self._is_hero, self._is_current, self._is_active
        )
        bg_color = theme.get_seat_background(self._is_hero, self._is_current)

        # Draw glow if active
        if has_glow:
            self._draw_glow(painter, cx, cy, border_color)

        # Draw background circle
        bg_gradient = QRadialGradient(cx, cy, radius)
        bg_gradient.setColorAt(0.0, QColor(bg_color).lighter(120))
        bg_gradient.setColorAt(1.0, QColor(bg_color))
        painter.setPen(QPen(QColor(border_color), border_width))
        painter.setBrush(bg_gradient)
        painter.drawEllipse(int(cx - radius), int(cy - radius), radius * 2, radius * 2)

        # Draw inner border (ring effect)
        if self._is_current:
            inner_radius = radius - 8
            painter.setPen(QPen(QColor(theme.colors.status_current), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(int(cx - inner_radius), int(cy - inner_radius),
                           inner_radius * 2, inner_radius * 2)

        painter.end()

    def _draw_glow(self, painter: QPainter, cx: float, cy: float, color: str):
        """Draw glowing effect around badge."""
        ox, oy, blur, glow_color = theme.shadow.glow_hero if self._is_hero else theme.shadow.glow_current

        glow_qcolor = QColor(glow_color)

        # Draw multiple layers for soft glow
        for i in range(3):
            radius = 40 + (3 - i) * 8
            alpha = int(255 / (i + 1) * 0.15)
            glow_qcolor.setAlpha(alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow_qcolor)
            painter.drawEllipse(int(cx - radius), int(cy - radius), radius * 2, radius * 2)


class SeatWidget(QWidget):
    """A player seat at poker table - circular badge design."""

    clicked = pyqtSignal(int)  # seat number

    def __init__(self, seat: int, parent: QWidget | None = None):
        super().__init__(parent)
        self._seat = seat
        self._is_hero = False
        self._is_active = True
        self._is_folded = False
        self._is_current = False
        self._position = ""
        self._name = ""
        self._stack = 0
        self._current_bet = 0
        self._last_action = ""
        self._face_up = False
        self._eliminated = False

        self._setup_ui()

    def event(self, e):
        from PyQt6.QtCore import QEvent, QTimer
        if e.type() == QEvent.Type.LayoutRequest:
            result = super().event(e)
            if self.size() != self.sizeHint():
                self.adjustSize()
                parent = self.parentWidget()
                if parent is not None and hasattr(parent, "_update_layout"):
                    QTimer.singleShot(0, parent._update_layout)
            return result
        return super().event(e)

    def _setup_ui(self):
        """Setup circular badge layout."""
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        # Position badge (small, top-left)
        self._pos_badge = QLabel("")
        self._pos_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pos_badge.setFixedSize(40, 20)
        pos_font = QFont("Inter", 8, QFont.Weight.Bold)
        self._pos_badge.setFont(pos_font)
        self._pos_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {theme.colors.bg_primary};
                color: {theme.colors.status_current};
                border-radius: 10px;
                border: 1px solid {theme.colors.status_current};
            }}
        """)
        layout.addWidget(self._pos_badge, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        # Main badge area
        badge_layout = QVBoxLayout()
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge_layout.setSpacing(4)
        layout.addLayout(badge_layout)

        # Circular badge widget
        self._badge = CircularBadge(self)
        badge_layout.addWidget(self._badge, 0, Qt.AlignmentFlag.AlignCenter)
        self._badge.hide()  # empty circle pushed name/cards far from the seat

        # Player name (below badge)
        self._name_label = QLabel("")
        self._name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._name_label.setFont(QFont("Inter", 10, QFont.Weight.Medium))
        badge_layout.addWidget(self._name_label)

        # Stack display
        self._stack_label = QLabel("")
        self._stack_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stack_font = QFont("Inter", 9, QFont.Weight.Bold)
        self._stack_label.setFont(stack_font)
        badge_layout.addWidget(self._stack_label)

        # Bet amount (compact, inline)
        bet_layout = QHBoxLayout()
        bet_layout.setSpacing(2)
        bet_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._bet_label = QLabel("")
        self._bet_label.setFont(QFont("Inter", 8))
        bet_layout.addWidget(self._bet_label)
        badge_layout.addLayout(bet_layout)

        # Action indicator
        self._action_label = QLabel("")
        self._action_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._action_label.setFont(QFont("Inter", 8, QFont.Weight.Bold))
        badge_layout.addWidget(self._action_label)

        # Chips display overlay
        self._chips_label = QLabel("")
        self._chips_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._chips_label.setFont(QFont("Inter", 11, QFont.Weight.Bold))
        self._chips_label.hide()
        layout.addWidget(self._chips_label, 0, Qt.AlignmentFlag.AlignCenter)

        # Win display overlay
        self._win_label = QLabel("")
        self._win_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._win_label.setFont(QFont("Inter", 14, QFont.Weight.Bold))
        self._win_label.hide()
        layout.addWidget(self._win_label, 0, Qt.AlignmentFlag.AlignCenter)

        # Cards area (below badge)
        card_layout = QHBoxLayout()
        card_layout.setSpacing(2)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._card1 = CardWidget(face_up=False)
        self._card2 = CardWidget(face_up=False)
        card_layout.addWidget(self._card1)
        card_layout.addWidget(self._card2)
        layout.addLayout(card_layout)

        # Odds badge over the bottom of the hole cards (not in the layout)
        self._odds_known = None
        self._odds_cam = None
        self._odds_players = 2
        self._odds_label = QLabel(self)
        self._odds_label.setTextFormat(Qt.TextFormat.RichText)
        self._odds_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._odds_label.setStyleSheet(
            "background-color: rgba(15, 20, 30, 215); border-radius: 5px; padding: 1px 6px;")
        self._odds_label.hide()

        # Initial positioning of pos badge
        self._pos_badge.move(0, 5)

    @staticmethod
    def _odds_color(win: float, tie: float, players: int) -> str:
        """Green = better than an even share of the pot, amber = about even, red = worse."""
        # Judged on the win figure the badge shows (rounded the same way), so the
        # color always agrees with the number and the ranges in the tooltip.
        fair = 100.0 / max(players, 2)
        pct = round(win * 100)
        if pct > round(fair * 1.2):
            return "#2ecc71"
        if pct < round(fair * 0.8):
            return "#ec7063"
        return "#f5b041"

    def set_odds(self, known=None, cam=None, players: int = 2):
        """known/cam: (win, tie) fractions or None. Shown as a badge on the cards."""
        self._odds_known, self._odds_cam, self._odds_players = known, cam, players
        parts, tips = [], []
        fair = 100.0 / max(players, 2)
        if known is not None:
            win, tie = known
            col = self._odds_color(win, tie, players)
            parts.append(f"<span style='color:#d5dbdb; font-size:11px'>Win</span> "
                         f"<span style='color:{col}; font-size:13px; font-weight:800'>{win * 100:.0f}%</span>")
            tips.append(f"Chance to win, from the cards you can see: {win * 100:.1f}% "
                        f"(tie {tie * 100:.1f}%)")
        if cam is not None and (known is None or abs(cam[0] - known[0]) >= 0.005):
            win, tie = cam
            col = self._odds_color(win, tie, players)
            parts.append(f"<span style='color:#c39bd3; font-size:12px'>👁</span> "
                         f"<span style='color:{col}; font-size:12px; font-weight:700'>{win * 100:.0f}%</span>")
            tips.append(f"Hole cam - real chance to win using every hand: {win * 100:.1f}% "
                        f"(tie {tie * 100:.1f}%)")
        tie_src = known or cam
        if tie_src and tie_src[1] >= 0.01:
            parts[0] += f"&nbsp;<span style='color:#95a5a6; font-size:10px'>tie {tie_src[1] * 100:.0f}%</span>"
        if not parts or not self._card1.isVisible():
            self._odds_label.hide()
            return
        lo, hi = fair * 0.8, fair * 1.2
        tips.append(f"An even share with {players} in the hand is {fair:.0f}%.\n"
                    f"Green = above {hi:.0f}%   Amber = {lo:.0f}-{hi:.0f}%   Red = below {lo:.0f}%")
        self._odds_label.setText("<br>".join(parts))
        self._odds_label.setToolTip("\n".join(tips))
        self._odds_label.adjustSize()
        self._place_odds()
        self._odds_label.show()
        self._odds_label.raise_()

    def _place_odds(self):
        if not self._card1.isVisible():
            return
        r = self._card1.geometry().united(self._card2.geometry())
        lw, lh = self._odds_label.width(), self._odds_label.height()
        x = max(0, min(int(r.center().x() - lw / 2), self.width() - lw))
        self._odds_label.move(x, int(r.bottom() - lh - 4))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._odds_label.isVisible():
            self._place_odds()

    def set_player(self, name: str, stack: int, position: str = "",
                   is_hero: bool = False):
        """Set player information."""
        self._name = name
        self._stack = stack
        self._position = position
        self._is_hero = is_hero
        self._face_up = is_hero

        self._name_label.setText(name)
        self._name_label.setStyleSheet(
            f"color: {theme.colors.status_hero if is_hero else '#ecf0f1'}; "
            f"font-weight: {theme.typography.weight_semibold};"
        )

        self._refresh_badge()
        self._refresh_stack()
        if self._eliminated:
            self._apply_eliminated()

    def set_eliminated(self, eliminated: bool):
        """Out of the game (busted, no rebuy): seat stays but is clearly empty."""
        if eliminated == self._eliminated:
            if eliminated:
                self._apply_eliminated()
            return
        self._eliminated = eliminated
        if eliminated:
            self._apply_eliminated()
        else:
            self._pos_badge.show()
            self.set_player(self._name, self._stack, self._position, self._is_hero)

    def _apply_eliminated(self):
        # Cards from the hand they busted on stay visible until the next deal
        self._pos_badge.hide()
        self._bet_label.setText("")
        self._action_label.setText("")
        self._name_label.setStyleSheet(
            "color: #6c7a89; text-decoration: line-through; "
            f"font-weight: {theme.typography.weight_semibold};")
        self._refresh_stack()
        self._badge.set_state(self._is_hero, False, False)

    def set_cards(self, card1: str | None = None, card2: str | None = None,
                  face_up: bool | None = None):
        """Set hole cards."""
        if face_up is not None:
            self._face_up = face_up

        self._card1.set_card(card1, self._face_up)
        self._card2.set_card(card2, self._face_up)

        # Update card visibility based on fold state
        if self._is_folded or self._eliminated:
            self._card1.hide()
            self._card2.hide()
        else:
            self._card1.show()
            self._card2.show()

    def set_stack(self, stack: int, all_in: bool = False):
        """Set player stack. all_in: no chips left but still in the hand."""
        self._stack = stack
        self._all_in = all_in
        self._refresh_stack()

    def _refresh_stack(self):
        """Refresh stack label display."""
        if getattr(self, "_eliminated", False):
            self._stack_label.setText("OUT")
            self._stack_label.setStyleSheet(
                "color: #f5b7b1; background-color: #641e16; border-radius: 4px; "
                f"padding: 0px 6px; font-weight: {theme.typography.weight_bold};")
            return
        if self._stack > 0:
            self._stack_label.setText(f"${self._stack}")
            self._stack_label.setStyleSheet(f"""
                color: {theme.colors.status_active};
                font-weight: {theme.typography.weight_bold};
            """)
        elif getattr(self, "_all_in", False):
            self._stack_label.setText("ALL-IN")
            self._stack_label.setStyleSheet(f"""
                color: {theme.colors.action_raise};
                font-weight: {theme.typography.weight_bold};
            """)
        else:
            self._stack_label.setText("BUST")
            self._stack_label.setStyleSheet(f"""
                color: {theme.colors.status_inactive};
                font-weight: {theme.typography.weight_bold};
            """)

    def set_bet(self, amount: int):
        """Set current bet amount."""
        self._current_bet = amount
        if amount > 0:
            self._bet_label.setText(f"Bet: ${amount}")
            self._bet_label.setStyleSheet(f"""
                color: {theme.colors.action_raise};
                font-weight: {theme.typography.weight_medium};
            """)
        else:
            self._bet_label.setText("")
            self._bet_label.setStyleSheet("")

    def set_action(self, action: str):
        """Set last action display."""
        if self._eliminated:
            return
        self._last_action = action
        self._action_label.setText(action)
        color = theme.get_action_color(action)
        self._action_label.setStyleSheet(f"color: {color}; font-weight: {theme.typography.weight_semibold};")

    def set_current(self, is_current: bool):
        """Set whether it's this player's turn."""
        self._is_current = is_current and not self._eliminated
        self._refresh_badge()

    def set_active(self, is_active: bool):
        """Set whether player is still in hand."""
        self._is_active = is_active
        self._refresh_badge()

    def _refresh_badge(self):
        """Refresh badge state."""
        self._badge.set_state(self._is_hero, self._is_active, self._is_current)
        self._update_pos_badge()

    def _update_pos_badge(self):
        """Update position badge."""
        self._pos_badge.setText(self._position)

        bg_color = theme.colors.status_current if self._is_current else theme.colors.bg_primary
        text_color = theme.colors.bg_primary if self._is_current else theme.colors.status_current

        self._pos_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {bg_color};
                color: {text_color};
                border-radius: 10px;
                border: 1px solid {theme.colors.status_current};
                font-size: {theme.typography.size_sm}px;
                font-weight: {theme.typography.weight_semibold};
            }}
        """)

    def reveal_folded_cards(self, card1: str, card2: str):
        """After the hand: show a folded player's cards face up, faded."""
        from PyQt6.QtWidgets import QGraphicsOpacityEffect
        for card, c in ((self._card1, card1), (self._card2, card2)):
            card.set_card(c, face_up=True)
            effect = QGraphicsOpacityEffect(card)
            effect.setOpacity(0.5)
            card.setGraphicsEffect(effect)
            card.show()

    def clear(self):
        """Reset all displays."""
        self.set_odds(None, None)
        self._card1.setGraphicsEffect(None)
        self._card2.setGraphicsEffect(None)
        self._card1.clear()
        self._card2.clear()
        if getattr(self, "_eliminated", False):
            self._card1.hide()          # out of the game: no cards from here on
            self._card2.hide()
        else:
            self._card1.show()
            self._card2.show()

        self._bet_label.setText("")
        self._action_label.setText("")

        self._chips_label.setText("")
        self._chips_label.hide()

        self._win_label.setText("")
        self._win_label.hide()

        self._current_bet = 0
        self._last_action = ""
        self._is_folded = False

        self._refresh_badge()

    def set_folded(self, folded: bool):
        """Set player folded state."""
        self._is_folded = folded

        if folded:
            # Show folded indicator in badge
            self._action_label.setText("🏴")  # Fold emoji
            self._action_label.setStyleSheet(f"font-size: 20px;")

            # Hide cards
            self._card1.hide()
            self._card2.hide()
        else:
            # Show cards
            self._card1.show()
            self._card2.show()

            self._card1.set_face_up(self._face_up)
            self._card2.set_face_up(self._face_up)

        self._refresh_badge()

    def show_chips(self, amount: int, action_type: str):
        """Show chips amount overlay."""
        if amount == 0:
            return

        self._chips_label.setText(f"💰 ${amount}")
        color = theme.get_action_color(action_type)
        self._chips_label.setStyleSheet(f"""
            color: {color};
            font-size: {theme.typography.size_lg}px;
            font-weight: {theme.typography.weight_bold};
        """)
        self._chips_label.show()

    def clear_chips(self):
        """Clear chips overlay."""
        self._chips_label.setText("")
        self._chips_label.hide()

    def show_win_animation(self, win_amount: str):
        """Show win celebration."""
        self._win_label.setText(f"🏆 {win_amount}")
        self._win_label.setStyleSheet(f"""
            color: {theme.colors.status_active};
            font-size: {theme.typography.size_xl}px;
            font-weight: {theme.typography.weight_bold};
        """)
        self._win_label.show()

        # Auto-hide after 3 seconds
        QTimer.singleShot(3000, lambda: self.clear_chips())

    @property
    def seat(self) -> int:
        return self._seat
