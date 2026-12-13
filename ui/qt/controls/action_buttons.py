"""Action buttons: Fold, Check/Call, Raise, All-In controls with bet presets and manual input."""
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPushButton,
                              QSlider, QLabel, QSpinBox)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont


# Preset bet sizes: (label, pot_fraction)
BET_PRESETS = [
    ("1/3", 0.33),
    ("1/2", 0.50),
    ("2/3", 0.67),
    ("3/4", 0.75),
    ("Pot", 1.00),
    ("1.2x", 1.20),
]


class ActionButtons(QWidget):
    """Poker action buttons with raise slider, presets, and manual input."""

    fold_clicked = pyqtSignal()
    check_clicked = pyqtSignal()
    call_clicked = pyqtSignal(int)  # call amount
    raise_clicked = pyqtSignal(int)  # raise total
    all_in_clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._call_amount = 0
        self._min_raise = 0
        self._max_raise = 0
        self._can_check = False
        self._pot = 0
        self._preset_buttons: list[QPushButton] = []
        self._current_bet = 0
        self._hero_bet = 0
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(3)
        layout.setContentsMargins(8, 4, 8, 4)

        # Row 1: Slider + amount display + manual input
        slider_row = QHBoxLayout()
        slider_row.addWidget(QLabel("Raise:"))
        self._raise_slider = QSlider(Qt.Orientation.Horizontal)
        self._raise_slider.setMinimum(0)
        self._raise_slider.setMaximum(100)
        self._raise_slider.setValue(0)
        self._raise_slider.valueChanged.connect(self._on_slider_change)
        slider_row.addWidget(self._raise_slider, stretch=1)

        self._raise_label = QLabel("$0")
        self._raise_label.setFixedWidth(95)
        self._raise_label.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self._raise_label.setStyleSheet("color: #f39c12;")
        slider_row.addWidget(self._raise_label)

        # Manual input
        self._manual_input = QSpinBox()
        self._manual_input.setRange(0, 99999)
        self._manual_input.setPrefix("$")
        self._manual_input.setFixedWidth(80)
        self._manual_input.setFixedHeight(24)
        self._manual_input.setFont(QFont("Segoe UI", 9))
        self._manual_input.setStyleSheet(
            "QSpinBox { background: #2c3e50; color: #ecf0f1; border: 1px solid #555; border-radius: 3px; }"
        )
        self._manual_input.valueChanged.connect(self._on_manual_input)
        slider_row.addWidget(self._manual_input)

        layout.addLayout(slider_row)

        # Row 2: Preset bet-size buttons
        preset_row = QHBoxLayout()
        preset_row.setSpacing(3)
        for label, pct in BET_PRESETS:
            btn = QPushButton(label)
            btn.setFixedHeight(26)
            btn.setFixedWidth(42)
            btn.setFont(QFont("Segoe UI", 8))
            btn.setStyleSheet(self._preset_style())
            btn.clicked.connect(lambda checked, p=pct: self._set_raise_pct(p))
            self._preset_buttons.append(btn)
            preset_row.addWidget(btn)
        # Confirm manual raise button
        self._btn_manual_confirm = QPushButton("Set")
        self._btn_manual_confirm.setFixedHeight(26)
        self._btn_manual_confirm.setFixedWidth(42)
        self._btn_manual_confirm.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        self._btn_manual_confirm.setStyleSheet(self._confirm_style())
        self._btn_manual_confirm.clicked.connect(self._on_manual_confirm)
        preset_row.addWidget(self._btn_manual_confirm)
        preset_row.addStretch()
        layout.addLayout(preset_row)
        self._preset_row = preset_row

        # Row 3: Main action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self._btn_fold = QPushButton("Fold")
        self._btn_fold.setFixedHeight(38)
        self._btn_fold.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self._btn_fold.setStyleSheet(self._fold_style())
        self._btn_fold.clicked.connect(self.fold_clicked.emit)

        self._btn_check_call = QPushButton("Check")
        self._btn_check_call.setFixedHeight(38)
        self._btn_check_call.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self._btn_check_call.setStyleSheet(self._check_call_style())
        self._btn_check_call.clicked.connect(self._on_check_call)

        self._btn_raise = QPushButton("Raise")
        self._btn_raise.setFixedHeight(38)
        self._btn_raise.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self._btn_raise.setStyleSheet(self._raise_style())
        self._btn_raise.clicked.connect(self._on_raise)

        self._btn_allin = QPushButton("All-In")
        self._btn_allin.setFixedHeight(38)
        self._btn_allin.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self._btn_allin.setStyleSheet(self._allin_style())
        self._btn_allin.clicked.connect(self.all_in_clicked.emit)

        btn_row.addWidget(self._btn_fold)
        btn_row.addWidget(self._btn_check_call)
        btn_row.addWidget(self._btn_raise)
        btn_row.addWidget(self._btn_allin)
        layout.addLayout(btn_row)

        self.setFixedHeight(115)

    def set_actions(self, can_fold: bool = True, can_check: bool = False,
                    call_amount: int = 0, min_raise: int = 0,
                    max_raise: int = 0, can_all_in: bool = True,
                    pot: int = 0, current_bet: int = 0, hero_bet: int = 0):
        """Update available actions based on game state.

        Raise amounts are raise-to totals for this street.
        """
        self._current_bet = current_bet
        self._hero_bet = hero_bet
        self._can_check = can_check
        self._call_amount = call_amount
        self._min_raise = min_raise
        self._max_raise = max_raise
        self._pot = pot

        self._btn_fold.setEnabled(can_fold)
        self._btn_check_call.setText("Check" if can_check else f"Call ${call_amount}")
        self._btn_check_call.setEnabled(True)

        can_raise = max_raise > 0
        self._btn_raise.setEnabled(can_raise)
        self._raise_slider.setEnabled(can_raise)
        self._manual_input.setEnabled(can_raise)
        self._btn_manual_confirm.setEnabled(can_raise)
        if not can_raise:
            self._btn_raise.setText("Raise")
        if can_raise:
            self._raise_slider.setMinimum(min_raise)
            self._raise_slider.setMaximum(max_raise)
            self._raise_slider.setValue(min_raise)
            self._manual_input.setRange(min_raise, max_raise)
            self._manual_input.setValue(min_raise)
            self._update_raise_label(min_raise)

        self._btn_allin.setEnabled(can_all_in)
        self._update_preset_labels(pot)

    def get_preset_amounts(self) -> list[dict]:
        """Return the current preset amounts for keyboard shortcuts."""
        results = []
        for (_, pct), btn in zip(BET_PRESETS, self._preset_buttons):
            if self._pot > 0 and btn.isEnabled():
                results.append({"pct": pct, "amount": self._preset_amount(pct)})
        return results

    def _preset_amount(self, pct: float) -> int:
        """Raise-to total for a pot-fraction preset, clamped to the legal range.

        Opening bet: pct x pot. Facing a bet: call first, then raise by
        pct x (pot after calling) - the standard way pot-sized raises work.
        """
        return max(self._min_raise, min(self._raw_preset_amount(pct), self._max_raise))

    def _raw_preset_amount(self, pct: float) -> int:
        """Preset raise-to total before clamping to the hero's stack."""
        # Raise to = the current bet + a share of the pot after calling it.
        # With no bet that's simply a share of the pot.
        to_call = max(self._current_bet - self._hero_bet, 0)
        amount = self._current_bet + pct * (self._pot + to_call)
        return int(round(amount))

    def action_fold(self):
        if self._btn_fold.isEnabled():
            self.fold_clicked.emit()

    def action_check_call(self):
        if self._btn_check_call.isEnabled():
            self._on_check_call()

    def action_raise(self):
        if self._btn_raise.isEnabled():
            self._on_raise()

    def action_all_in(self):
        if self._btn_allin.isEnabled():
            self.all_in_clicked.emit()

    def action_bet_preset(self, index: int):
        """Activate preset by index (0-5)."""
        if 0 <= index < len(BET_PRESETS) and self._preset_buttons[index].isEnabled():
            _, pct = BET_PRESETS[index]
            self._set_raise_pct(pct)
            if self._btn_raise.isEnabled():
                self._on_raise()

    def _on_check_call(self):
        if self._can_check:
            self.check_clicked.emit()
        else:
            self.call_clicked.emit(self._call_amount)

    def _on_raise(self):
        self.raise_clicked.emit(self._manual_input.value())

    def _on_slider_change(self, value: int):
        self._update_raise_label(value)
        # Sync manual input
        self._manual_input.blockSignals(True)
        self._manual_input.setValue(value)
        self._manual_input.blockSignals(False)

    def _on_manual_input(self, value: int):
        # Sync slider
        self._raise_slider.blockSignals(True)
        self._raise_slider.setValue(value)
        self._raise_slider.blockSignals(False)
        self._update_raise_label(value)

    def _on_manual_confirm(self):
        if self._btn_raise.isEnabled():
            self.raise_clicked.emit(self._manual_input.value())

    def _set_raise_pct(self, pct: float):
        if self._pot <= 0 or not self._btn_raise.isEnabled():
            return
        amount = self._preset_amount(pct)
        self._raise_slider.setValue(amount)
        self._manual_input.setValue(amount)

    def _update_raise_label(self, value: int):
        pot_pct = f" ({value * 100 // self._pot}%)" if self._pot > 0 else ""
        self._raise_label.setText(f"${value}{pot_pct}")
        if self._btn_raise.isEnabled():
            if self._max_raise and value >= self._max_raise:
                self._btn_raise.setText(f"All-in ${value}")
            elif getattr(self, "_current_bet", 0) == 0:
                self._btn_raise.setText(f"Bet ${value}")
            else:
                self._btn_raise.setText(f"Raise to ${value}")

    def _preset_tooltip(self, label: str, pct: float, pot: int) -> str:
        """Explain how a preset's amount is worked out."""
        def part(of: str) -> str:   # "1/3 of the $70 pot", "the $70 pot", "1.2x the $70 pot"
            if pct == 1.0:
                return f"the {of}"
            if pct > 1.0:
                return f"{label} the {of}"
            return f"{label} of the {of}"

        raw = self._raw_preset_amount(pct)
        amount = self._preset_amount(pct)
        to_call = max(self._current_bet - self._hero_bet, 0)
        if raw >= self._max_raise:
            return (f"This size would be ${raw} - more than you have.\n"
                    f"Use All-In to bet your whole stack (${self._max_raise}).")
        if self._current_bet == 0:
            tip = f"Bet ${amount}\n= {part(f'${pot} pot')}"
        else:
            after_call = pot + to_call
            extra = raw - self._current_bet
            when = f" after your ${to_call} call" if to_call else ""
            tip = (f"Raise to ${amount}\n"
                   f"= the ${self._current_bet} bet + ${extra} more\n"
                   f"(${extra} is {part(f'${after_call} pot')}{when})")
        if amount > raw:
            tip += f"\nRaised to the minimum allowed (${amount})."
        return tip

    def _update_preset_labels(self, pot: int):
        """Update preset button labels with actual amounts."""
        for btn, (label, pct) in zip(self._preset_buttons, BET_PRESETS):
            if pot > 0 and self._max_raise > 0:
                if self._raw_preset_amount(pct) >= self._max_raise:
                    # More than the hero has: that's just the All-In button
                    btn.setText(f"{label}\nAll-in")
                    btn.setEnabled(False)
                else:
                    btn.setText(f"{label}\n${self._preset_amount(pct)}")
                    btn.setEnabled(True)
                btn.setToolTip(self._preset_tooltip(label, pct, pot))
            else:
                btn.setEnabled(False)

    @staticmethod
    def _fold_style():
        return """QPushButton { background-color: #c0392b; color: white; border-radius: 4px; }
                   QPushButton:hover { background-color: #e74c3c; }
                   QPushButton:disabled { background-color: #555; color: #888; }"""

    @staticmethod
    def _check_call_style():
        return """QPushButton { background-color: #27ae60; color: white; border-radius: 4px; }
                   QPushButton:hover { background-color: #2ecc71; }
                   QPushButton:disabled { background-color: #555; color: #888; }"""

    @staticmethod
    def _raise_style():
        return """QPushButton { background-color: #d35400; color: white; border-radius: 4px; }
                   QPushButton:hover { background-color: #e67e22; }
                   QPushButton:disabled { background-color: #555; color: #888; }"""

    @staticmethod
    def _allin_style():
        return """QPushButton { background-color: #8e44ad; color: white; border-radius: 4px; }
                   QPushButton:hover { background-color: #9b59b6; }
                   QPushButton:disabled { background-color: #555; color: #888; }"""

    @staticmethod
    def _preset_style():
        return """QPushButton { background-color: #2c3e50; color: #bdc3c7; border: 1px solid #555;
                               border-radius: 3px; }
                   QPushButton:hover { background-color: #34495e; color: #ecf0f1; }
                   QPushButton:disabled { background-color: #1a1a2e; color: #555; border-color: #333; }"""

    @staticmethod
    def _confirm_style():
        return """QPushButton { background-color: #2980b9; color: white; border: 1px solid #3498db;
                               border-radius: 3px; font-weight: bold; }
                   QPushButton:hover { background-color: #3498db; }
                   QPushButton:disabled { background-color: #555; color: #888; }"""

    def add_row_button(self, btn, gap: int = 0):
        """Put an extra button (Next Hand, Run It Out) on the preset row, after Set."""
        if gap:
            self._preset_row.insertSpacing(self._preset_row.count() - 1, gap)
        self._preset_row.insertWidget(self._preset_row.count() - 1, btn)

    def disable_all(self):
        self._btn_fold.setEnabled(False)
        self._btn_check_call.setEnabled(False)
        self._btn_raise.setEnabled(False)
        self._btn_allin.setEnabled(False)
        self._raise_slider.setEnabled(False)
        self._manual_input.setEnabled(False)
        self._btn_manual_confirm.setEnabled(False)
        for btn in self._preset_buttons:
            btn.setEnabled(False)
