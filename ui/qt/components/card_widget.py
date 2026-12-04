"""Card widget: displays a poker card with 3D design and smooth animations.

Redesigned with:
- 3D card effect with gradients and shadows
- Large, prominent suit symbols
- Edge highlights for realism
- Smooth flip animations
- Suit-colored details
"""
from PyQt6.QtWidgets import QWidget, QLabel, QFrame
from PyQt6.QtCore import Qt, QSize, QPropertyAnimation, pyqtProperty, QEasingCurve, QTimer, QPointF
from PyQt6.QtGui import (QPainter, QColor, QFont, QPen, QLinearGradient,
                         QBrush, QPainterPath, QRadialGradient)

from ui.qt.styles.theme import theme

# Card dimensions
CARD_W = 60
CARD_H = 84
CORNER_RADIUS = 6

# Rank and suit display
RANK_DISPLAY = {
    2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9",
    10: "10", 11: "J", 12: "Q", 13: "K", 14: "A",
}

SUIT_DISPLAY = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}
SUIT_NAME = {"s": "spades", "h": "hearts", "d": "diamonds", "c": "clubs"}


class CardWidget(QWidget):
    """A single playing card widget with 3D design."""

    def __init__(self, card_str: str | None = None, face_up: bool = True,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(CARD_W, CARD_H)
        self._card_str = card_str
        self._face_up = face_up
        self._flip_scale = 1.0
        self._hover_scale = 1.0
        self._is_hovered = False
        self._is_dealt = False  # For deal animation

    @pyqtProperty(float)
    def flip_scale(self) -> float:
        return self._flip_scale

    @flip_scale.setter
    def flip_scale(self, value: float):
        self._flip_scale = value
        self.update()

    @pyqtProperty(float)
    def hover_scale(self) -> float:
        return self._hover_scale

    @hover_scale.setter
    def hover_scale(self, value: float):
        self._hover_scale = value
        self.update()

    def flip_card(self, duration: int = 400, callback=None):
        """Flip the card face up with a smooth animation (always ends face up)."""
        if self._face_up:
            if callback:
                callback()
            return
        anim = QPropertyAnimation(self, b"flip_scale", self)
        anim.setDuration(duration)
        anim.setStartValue(1.0)
        anim.setKeyValueAt(0.5, 0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        anim.start()

        # Change face_up at midpoint
        QTimer.singleShot(duration // 2, lambda: setattr(self, 'face_up', True))

        if callback:
            anim.finished.connect(callback)

    def deal_card(self, start_pos: QPointF | None = None, duration: int = 500, callback=None):
        """Animate card being dealt from deck to position."""
        if start_pos:
            # Create position animation
            from PyQt6.QtCore import QVariantAnimation

            def update_pos(value: QPointF):
                self.move(value.x(), value.y())

            anim = QVariantAnimation(self)
            anim.setDuration(duration)
            anim.setStartValue(start_pos)
            anim.setEndValue(QPointF(self.x(), self.y()))
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(update_pos)

            # Combined with scale animation
            scale_anim = QPropertyAnimation(self, b"hover_scale")
            scale_anim.setDuration(duration)
            scale_anim.setStartValue(0.5)
            scale_anim.setEndValue(1.0)
            scale_anim.setEasingCurve(QEasingCurve.Type.OutBack)

            anim.start()
            scale_anim.start()

            if callback:
                anim.finished.connect(callback)
        else:
            # Just scale animation
            anim = QPropertyAnimation(self, b"hover_scale")
            anim.setDuration(duration)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutBack)
            anim.start()

            if callback:
                anim.finished.connect(callback)

    @property
    def card_str(self) -> str | None:
        return self._card_str

    @card_str.setter
    def card_str(self, value: str | None):
        self._card_str = value
        self.update()

    @property
    def face_up(self) -> bool:
        return self._face_up

    @face_up.setter
    def face_up(self, value: bool):
        self._face_up = value
        self.update()

    def set_card(self, card_str: str | None, face_up: bool = True):
        self._card_str = card_str
        self._face_up = face_up
        self.update()

    def clear(self):
        self._card_str = None
        self._face_up = True
        self._flip_scale = 1.0
        self._hover_scale = 1.0
        self.update()

    def enterEvent(self, event):
        """Handle hover enter event."""
        self._is_hovered = True
        if self._face_up and self._card_str:
            # Animate hover scale
            anim = QPropertyAnimation(self, b"hover_scale")
            anim.setDuration(150)
            anim.setStartValue(1.0)
            anim.setEndValue(1.05)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        """Handle hover leave event."""
        self._is_hovered = False
        if self._face_up and self._card_str:
            # Animate back to normal
            anim = QPropertyAnimation(self, b"hover_scale")
            anim.setDuration(150)
            anim.setStartValue(self._hover_scale)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event):
        """Paint the card with 3D effect."""
        if not self._card_str:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Apply transformations
        w = self.width()
        h = self.height()

        # Center point
        cx, cy = w / 2, h / 2

        # Apply hover scale
        if abs(self._hover_scale - 1.0) > 0.01:
            painter.translate(cx, cy)
            painter.scale(self._hover_scale, self._hover_scale)
            painter.translate(-cx, -cy)

        # Apply flip scale
        if abs(self._flip_scale - 1.0) > 0.01:
            painter.translate(cx, 0)
            painter.scale(self._flip_scale, 1.0)
            painter.translate(-cx, 0)

        # Draw card shadow
        self._draw_shadow(painter)

        if not self._face_up:
            self._paint_back(painter)
        else:
            self._paint_face(painter)

        painter.end()

    def _draw_shadow(self, painter: QPainter):
        """Draw card shadow for 3D effect."""
        ox, oy, blur, color = theme.shadow.lg
        shadow_color = QColor(color)

        # Create shadow path
        path = QPainterPath()
        path.addRoundedRect(ox, oy, CARD_W - ox*2, CARD_H - oy*2, CORNER_RADIUS, CORNER_RADIUS)

        # Draw shadow with blur effect (simulated with layered drawing)
        for i in range(3):
            offset = (3 - i) * 2
            alpha = int(255 / (i + 1) * 0.15)
            shadow_color.setAlpha(alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow_color)
            painter.drawPath(path.translated(offset, offset))

    def _paint_back(self, painter: QPainter):
        """Paint the card back with 3D design."""
        # Main background with gradient
        gradient = theme.create_card_gradient(is_face_up=False)
        painter.setBrush(QBrush(gradient))
        painter.setPen(QPen(QColor("#1e3a8a"), 2))
        painter.drawRoundedRect(1, 1, CARD_W - 2, CARD_H - 2, CORNER_RADIUS, CORNER_RADIUS)

        # Inner border (3D edge effect)
        inner_gradient = QLinearGradient(4, 4, CARD_W - 4, CARD_H - 4)
        inner_gradient.setColorAt(0.0, QColor("#60a5fa"))
        inner_gradient.setColorAt(1.0, QColor("#1d4ed8"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QBrush(inner_gradient), 2))
        painter.drawRoundedRect(5, 5, CARD_W - 10, CARD_H - 10, CORNER_RADIUS - 2, CORNER_RADIUS - 2)

        # Geometric pattern (diamond)
        painter.setPen(QPen(QColor("#93c5fd"), 1))
        cx, cy = CARD_W / 2, CARD_H / 2

        # Draw diamond pattern
        path = QPainterPath()
        path.moveTo(cx, cy - 15)
        path.lineTo(cx + 12, cy)
        path.lineTo(cx, cy + 15)
        path.lineTo(cx - 12, cy)
        path.closeSubpath()
        painter.drawPath(path)

        # Smaller inner diamond
        path = QPainterPath()
        path.moveTo(cx, cy - 8)
        path.lineTo(cx + 6, cy)
        path.lineTo(cx, cy + 8)
        path.lineTo(cx - 6, cy)
        path.closeSubpath()
        painter.drawPath(path)

        # Corner accents
        corner_color = QColor("#60a5fa80")  # Semi-transparent
        painter.setPen(QPen(corner_color, 1))

        # Top-left corner
        painter.drawLine(8, 8, 16, 8)
        painter.drawLine(8, 8, 8, 16)

        # Bottom-right corner
        painter.drawLine(CARD_W - 8, CARD_H - 8, CARD_W - 16, CARD_H - 8)
        painter.drawLine(CARD_W - 8, CARD_H - 8, CARD_W - 8, CARD_H - 16)

    def _paint_face(self, painter: QPainter):
        """Paint the card face with 3D design."""
        # Card background with gradient
        gradient = theme.create_card_gradient(is_face_up=True)
        painter.setBrush(QBrush(gradient))
        painter.setPen(QPen(QColor("#cbd5e1"), 1))
        painter.drawRoundedRect(1, 1, CARD_W - 2, CARD_H - 2, CORNER_RADIUS, CORNER_RADIUS)

        # Parse card
        card = self._card_str
        if len(card) == 2:
            rank_ch, suit_ch = card[0], card[1]
        elif len(card) == 3 and card[:2] == "10":
            rank_ch, suit_ch = "T", card[2]
        else:
            return

        suit_sym = SUIT_DISPLAY.get(suit_ch, suit_ch)

        # Get suit color
        if suit_ch in ("h", "d"):
            suit_color = QColor(theme.colors.suit_red)
            suit_color_light = QColor("#fca5a5")
        else:
            suit_color = QColor(theme.colors.suit_black)
            suit_color_light = QColor("#64748b")

        # Draw corner rank and suit (top-left)
        self._draw_corner(painter, rank_ch, suit_sym, suit_color, is_top_left=True)

        # Draw corner rank and suit (bottom-right, inverted)
        self._draw_corner(painter, rank_ch, suit_sym, suit_color, is_top_left=False)

        # Draw large center suit
        self._draw_center_suit(painter, suit_sym, suit_color, suit_color_light)

    def _draw_corner(self, painter: QPainter, rank: str, suit: str,
                     color: QColor, is_top_left: bool):
        """Draw corner rank and suit."""
        if is_top_left:
            x, y = 10, 14
            rotation = 0
        else:
            x, y = CARD_W - 10, CARD_H - 14
            rotation = 180

        painter.save()
        painter.translate(x, y)
        painter.rotate(rotation)

        # Rank
        rank_font = QFont("Inter", 11, QFont.Weight.Bold)
        painter.setFont(rank_font)
        painter.setPen(color)
        painter.drawText(-8, -10, 16, 16, Qt.AlignmentFlag.AlignCenter, rank)

        # Suit (smaller)
        suit_font = QFont("Segoe UI Symbol", 9)
        painter.setFont(suit_font)
        painter.drawText(-8, 4, 16, 12, Qt.AlignmentFlag.AlignCenter, suit)

        painter.restore()

    def _draw_center_suit(self, painter: QPainter, suit: str,
                          color: QColor, light_color: QColor):
        """Draw large center suit symbol with 3D effect."""
        cx, cy = CARD_W / 2, CARD_H / 2

        # Create gradient for 3D effect
        gradient = QRadialGradient(cx, cy, 25)
        gradient.setColorAt(0.0, light_color)
        gradient.setColorAt(0.6, color)
        gradient.setColorAt(1.0, color)

        # Draw suit
        suit_font = QFont("Segoe UI Symbol", 36)
        painter.setFont(suit_font)
        painter.setPen(QPen(QBrush(gradient), 0.5))

        # Measure suit to center it
        fm = painter.fontMetrics()
        suit_w = fm.horizontalAdvance(suit)
        suit_h = fm.height()

        # Draw centered
        painter.drawText(int(cx - suit_w / 2), int(cy + suit_h / 3), suit)

    def sizeHint(self) -> QSize:
        return QSize(CARD_W, CARD_H)
