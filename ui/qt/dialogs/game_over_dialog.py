"""End-of-game screen: win/lose banner, short summary, chip-count graph."""
import math
import random

from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QBrush
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton,
                             QVBoxLayout, QWidget)

_BOT_COLORS = ["#e67e22", "#9b59b6", "#1abc9c", "#e74c3c", "#95a5a6",
               "#d35400", "#16a085", "#c0392b", "#8e44ad"]


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class ChipChart(QWidget):
    """Line chart of every player's chips after each hand; the hero is drawn bold."""

    def __init__(self, history, names, hero_seat, hero_color, parent=None):
        super().__init__(parent)
        self._history = history or [[0]]
        self._names = names
        self._hero = hero_seat
        self._hero_color = QColor(hero_color)
        self.setMinimumSize(560, 250)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 58, 12, 10, 48
        plot = QRectF(left, top, w - left - right, h - top - bottom)
        p.fillRect(self.rect(), QColor("#141a26"))

        hands = len(self._history) - 1
        peak = max(max(row) for row in self._history) or 1
        raw = peak / 4
        mag = 10 ** int(math.floor(math.log10(raw))) if raw >= 1 else 1
        tick = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
        ymax = tick * 4

        def pt(i, v):
            x = plot.left() + (plot.width() * i / hands if hands else 0)
            y = plot.bottom() - plot.height() * v / ymax
            return QPointF(x, y)

        # grid + axis labels
        small = QFont("Segoe UI", 8)
        p.setFont(small)
        for k in range(5):
            v = ymax * k / 4
            y = plot.bottom() - plot.height() * k / 4
            p.setPen(QPen(QColor("#2a3346"), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor("#7f8c9d"))
            p.drawText(QRectF(0, y - 8, left - 6, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"${int(v):,}")
        ticks = sorted({0, hands} | {round(hands * k / 4) for k in range(1, 4)}) if hands else [0]
        for t in ticks:
            x = pt(t, 0).x()
            p.drawText(QRectF(x - 20, plot.bottom() + 4, 40, 14), Qt.AlignmentFlag.AlignCenter, str(t))

        # bot lines first, hero on top
        seats = [s for s in range(len(self._names)) if s != self._hero] + [self._hero]
        legend = []
        for s in seats:
            path = QPainterPath()
            for i, row in enumerate(self._history):
                v = row[s] if s < len(row) else 0
                (path.moveTo if i == 0 else path.lineTo)(pt(i, v))
            if s == self._hero:
                color, width = self._hero_color, 3.0
            else:
                color = QColor(_BOT_COLORS[s % len(_BOT_COLORS)])
                color.setAlpha(150)
                width = 1.4
            p.setPen(QPen(color, width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            legend.append((self._names[s] if s < len(self._names) else f"Seat{s}", color, s == self._hero))

        # legend along the bottom
        x = plot.left()
        y = h - 12
        for name, color, is_hero in [legend[-1]] + legend[:-1]:
            p.setPen(QPen(color, 3 if is_hero else 2))
            p.drawLine(QPointF(x, y), QPointF(x + 14, y))
            p.setPen(QColor("#ecf0f1" if is_hero else "#aab4c3"))
            f = QFont("Segoe UI", 8, QFont.Weight.Bold if is_hero else QFont.Weight.Normal)
            p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(name)
            p.drawText(QPointF(x + 18, y + 4), name)
            x += 18 + tw + 14
        p.end()


class Confetti(QWidget):
    """Falling confetti drawn over the dialog for a few seconds."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        colors = ["#f1c40f", "#e74c3c", "#2ecc71", "#3498db", "#9b59b6", "#e67e22"]
        self._bits = [{
            "x": random.uniform(0, 1), "y": random.uniform(-1.2, 0),
            "vy": random.uniform(0.004, 0.011), "vx": random.uniform(-0.002, 0.002),
            "rot": random.uniform(0, 360), "vr": random.uniform(-9, 9),
            "c": QColor(random.choice(colors)), "s": random.uniform(5, 10),
        } for _ in range(140)]
        self._frames = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(30)

    def _tick(self):
        self._frames += 1
        for b in self._bits:
            b["y"] += b["vy"]
            b["x"] += b["vx"]
            b["rot"] += b["vr"]
        if self._frames > 180 and all(b["y"] > 1.05 for b in self._bits):
            self._timer.stop()
            self.hide()
        elif self._frames <= 90:
            for b in self._bits:            # keep it raining for the first ~3 seconds
                if b["y"] > 1.05:
                    b["y"] = random.uniform(-0.2, 0)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        for b in self._bits:
            if -0.05 < b["y"] < 1.05:
                p.save()
                p.translate(b["x"] * w, b["y"] * h)
                p.rotate(b["rot"])
                p.setBrush(QBrush(b["c"]))
                p.drawRect(QRectF(-b["s"] / 2, -b["s"] / 4, b["s"], b["s"] / 2))
                p.restore()
        p.end()


class GameOverDialog(QDialog):
    """Shown when the game ends. exec() returns Accepted if they chose New Game."""

    def __init__(self, info: dict, parent=None):
        super().__init__(parent)
        won = info.get("won", False)
        self.setWindowTitle("You won!" if won else "Game over")
        self.setModal(True)
        self.setStyleSheet("QDialog { background-color: #1b2130; } "
                           "QLabel { color: #ecf0f1; background: transparent; }")
        accent = "#f1c40f" if won else "#e74c3c"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(10)

        icon = QLabel("🏆" if won else "🃏")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet("font-size: 52px;")
        lay.addWidget(icon)

        title = QLabel("You won the game!" if won else "You're out")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"color: {accent}; font-size: 26px; font-weight: 800;")
        lay.addWidget(title)

        n = info.get("num_players", 0)
        if won:
            sub = f"Last player standing out of {n}"
        else:
            sub = f"Finished {_ordinal(info.get('place', n))} of {n}"
            if info.get("winner"):
                sub += f" · {info['winner']} won the table"
        subtitle = QLabel(sub)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet("color: #aab4c3; font-size: 13px;")
        lay.addWidget(subtitle)

        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        for label, value, color in (
                ("Hands played", f"{info.get('hands', 0)}", "#ecf0f1"),
                ("Won", f"{info.get('hands_won', 0)}", "#2ecc71"),
                ("Lost", f"{info.get('hands_lost', 0)}", "#e74c3c"),
                ("Biggest win", f"${info.get('biggest_win', 0):,}", "#f1c40f"),
                ("Peak chips", f"${info.get('peak', 0):,}", "#3498db")):
            box = QLabel(f"<div style='font-size:20px; font-weight:800; color:{color}'>{value}</div>"
                         f"<div style='font-size:11px; color:#8b97a8'>{label}</div>")
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setTextFormat(Qt.TextFormat.RichText)
            box.setStyleSheet("background-color: #232b3d; border-radius: 6px; padding: 8px 4px;")
            tiles.addWidget(box)
        lay.addLayout(tiles)

        chart_title = QLabel("Chip counts by hand")
        chart_title.setStyleSheet("color: #8b97a8; font-size: 12px; margin-top: 4px;")
        lay.addWidget(chart_title)
        lay.addWidget(ChipChart(info.get("history"), info.get("names", []),
                                info.get("hero_seat", 0), accent if won else "#3498db"), stretch=1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        close = QPushButton("Close")
        close.setStyleSheet("QPushButton { background-color: #34495e; color: white; border-radius: 4px; "
                            "padding: 8px 18px; } QPushButton:hover { background-color: #3d566e; }")
        close.clicked.connect(self.reject)
        new = QPushButton("New Game")
        new.setDefault(True)
        new.setStyleSheet("QPushButton { background-color: #2980b9; color: white; border-radius: 4px; "
                          "padding: 8px 18px; font-weight: bold; } QPushButton:hover { background-color: #3498db; }")
        new.clicked.connect(self.accept)
        buttons.addWidget(close)
        buttons.addWidget(new)
        lay.addLayout(buttons)

        self.resize(680, 600)
        self._confetti = Confetti(self) if won else None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._confetti:
            self._confetti.setGeometry(self.rect())
            self._confetti.raise_()
