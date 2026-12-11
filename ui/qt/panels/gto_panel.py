"""GTO Panel: displays strategy distribution and EV for the current decision.

Toggle with H key. Shows a progress bar for each action with its frequency and EV.
"""
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                              QProgressBar, QFrame, QPushButton)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QColor

ACTION_COLORS = {
    "fold": "#e74c3c",
    "check": "#95a5a6",
    "call": "#2ecc71",
    "raise": "#f39c12",
    "bet": "#f39c12",
    "3bet": "#e67e22",
    "4bet": "#d35400",
    "all_in": "#9b59b6",
    "5bet": "#8e44ad",
    "squeeze": "#e67e22",
}


def _action_color(action: str) -> str:
    for key, color in ACTION_COLORS.items():
        if action.startswith(key):
            return color
    return "#3498db"


class GTOPanel(QWidget):
    """Side panel showing GTO strategy advice for the current hand."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._visible = True
        self._setup_ui()

    def _setup_ui(self):
        self.setFixedWidth(220)
        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        layout.setContentsMargins(8, 8, 8, 8)

        # Header
        header = QHBoxLayout()
        self._title = QLabel("GTO Advisor")
        self._title.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        self._title.setStyleSheet("color: #f1c40f;")
        header.addWidget(self._title)

        self._toggle_btn = QPushButton("H")
        self._toggle_btn.setFixedSize(22, 22)
        self._toggle_btn.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        self._toggle_btn.setStyleSheet(
            "QPushButton { background: #2c3e50; color: #f1c40f; border: 1px solid #555; border-radius: 3px; }"
            "QPushButton:hover { background: #34495e; }"
        )
        self._toggle_btn.clicked.connect(self.toggle_visibility)
        header.addStretch()
        header.addWidget(self._toggle_btn)
        layout.addLayout(header)

        # Separator
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #555;")
        layout.addWidget(line)

        # Hand info
        self._hand_label = QLabel("")
        self._hand_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self._hand_label.setStyleSheet("color: #ecf0f1;")
        layout.addWidget(self._hand_label)

        self._strength_label = QLabel("")
        self._strength_label.setFont(QFont("Segoe UI", 9))
        self._strength_label.setStyleSheet("color: #95a5a6;")
        layout.addWidget(self._strength_label)

        self._source_label = QLabel("")
        self._source_label.setFont(QFont("Segoe UI", 8))
        self._source_label.setStyleSheet("color: #7f8c8d;")
        layout.addWidget(self._source_label)

        # Strategy bars
        self._strategy_container = QVBoxLayout()
        self._strategy_container.setSpacing(6)
        layout.addLayout(self._strategy_container)

        # Recommended action
        self._rec_label = QLabel("")
        self._rec_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rec_label.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        layout.addWidget(self._rec_label)

        self._rec_amount_label = QLabel("")
        self._rec_amount_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rec_amount_label.setFont(QFont("Segoe UI", 10))
        self._rec_amount_label.setStyleSheet("color: #f39c12;")
        layout.addWidget(self._rec_amount_label)

        layout.addStretch()

        self._content_widget = None
        self._build_placeholder()

    def update_strategy(self, advice: dict | None):
        """Update the panel with new GTO strategy advice."""
        self._clear_strategy()

        if advice and advice.get("pending"):
            self._hand_label.setText(f"Hand: {advice.get('hand_name', '')}")
            self._strength_label.setText("")
            self._source_label.setText(f"Solving the {advice.get('street', 'street')}...")
            self._rec_label.setText("")
            self._rec_amount_label.setText("")
            self._update_visibility()
            return

        if not advice:
            self._hand_label.setText("No data")
            self._strength_label.setText("")
            self._source_label.setText("")
            self._rec_label.setText("")
            self._rec_amount_label.setText("")
            return

        strategy = advice.get("strategy", {})
        evs = advice.get("ev", {})
        recommended = advice.get("recommended_action", "")
        rec_amount = advice.get("recommended_amount", 0)
        hand_name = advice.get("hand_name", "")
        strength = advice.get("hand_strength", "").replace("_", " ").title()
        source = advice.get("source", "")

        self._hand_label.setText(f"Hand: {hand_name}")
        self._strength_label.setText(strength)
        self._source_label.setText(f"Source: {source}")

        # Sort by frequency (highest first)
        sorted_actions = sorted(strategy.items(), key=lambda x: -x[1])

        for action, freq in sorted_actions:
            if freq < 0.01:
                continue
            row = self._create_action_row(action, freq, evs.get(action),
                                          action == recommended)
            self._strategy_container.addLayout(row)

        self._update_visibility()

        # Recommended
        if recommended:
            color = _action_color(recommended)
            self._rec_label.setText(f"Recommended: {recommended}")
            self._rec_label.setStyleSheet(f"color: {color};")
            if rec_amount > 0:
                self._rec_amount_label.setText(f"Amount: ${rec_amount}")
            else:
                self._rec_amount_label.setText("")
        else:
            self._rec_label.setText("")
            self._rec_amount_label.setText("")

    def toggle_visibility(self):
        self._visible = not self._visible
        self._update_visibility()

    def _update_visibility(self):
        content = [self._hand_label, self._strength_label, self._source_label,
                   self._rec_label, self._rec_amount_label]
        for i in range(self._strategy_container.count()):
            row = self._strategy_container.itemAt(i).layout()
            if row:
                content += [row.itemAt(j).widget() for j in range(row.count())
                            if row.itemAt(j).widget()]
        for w in content:
            w.setVisible(self._visible)
        return
        if self._visible:
            self.setStyleSheet("QWidget { background-color: #16213e; border-left: 1px solid #2c3e50; }")
            for child in self.children():
                if isinstance(child, (QLabel, QFrame, QPushButton)):
                    child.setVisible(True)
        else:
            self.setStyleSheet("QWidget { background-color: transparent; border: none; }")
            for child in self.children():
                if isinstance(child, (QLabel, QFrame, QPushButton, QVBoxLayout)):
                    pass  # Keep layout, hide content via stylesheet

    def _create_action_row(self, action: str, freq: float, ev: float,
                           is_recommended: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(4)

        # Action label
        label = QLabel(action)
        label.setFixedWidth(65)
        label.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold if is_recommended else QFont.Weight.Normal))
        color = _action_color(action)
        label.setStyleSheet(f"color: {color};")

        # Progress bar
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(freq * 100))
        bar.setFixedHeight(16)
        bar.setTextVisible(False)
        bar.setStyleSheet(f"""
            QProgressBar {{ background-color: #1a1a2e; border: 1px solid #333; border-radius: 3px; }}
            QProgressBar::chunk {{ background-color: {color}; border-radius: 2px; }}
        """)

        # Percentage
        pct_label = QLabel(f"{freq*100:.0f}%")
        pct_label.setFixedWidth(35)
        pct_label.setFont(QFont("Segoe UI", 8))
        pct_label.setStyleSheet("color: #bdc3c7;")

        # EV (postflop solver data has no per-action EV -> blank)
        ev_label = QLabel("" if ev is None else f"EV:{ev:+.1f}")
        ev = ev or 0.0
        ev_label.setFixedWidth(45)
        ev_label.setFont(QFont("Segoe UI", 8))
        ev_color = "#2ecc71" if ev > 0 else "#e74c3c" if ev < 0 else "#95a5a6"
        ev_label.setStyleSheet(f"color: {ev_color};")

        row.addWidget(label)
        row.addWidget(bar, stretch=1)
        row.addWidget(pct_label)
        row.addWidget(ev_label)

        return row

    def _clear_strategy(self):
        while self._strategy_container.count():
            item = self._strategy_container.takeAt(0)
            if item.layout():
                while item.layout().count():
                    child = item.layout().takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
            elif item.widget():
                item.widget().deleteLater()

    def _build_placeholder(self):
        self._hand_label.setText("Press H for GTO hints")
        self._strength_label.setText("")
        self._source_label.setText("")
        self._rec_label.setText("")
        self._rec_amount_label.setText("")
