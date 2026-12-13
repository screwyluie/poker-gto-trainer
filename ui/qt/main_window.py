"""Main window: the primary application window with table display and controls."""
import sys
import math

from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                              QMenuBar, QMenu, QStatusBar, QLabel,
                              QSizePolicy, QComboBox, QPushButton, QMessageBox,
                             QApplication)
from PyQt6.QtCore import Qt, QRectF, QPointF, QTimer, QEasingCurve, QPropertyAnimation
from PyQt6.QtGui import (QPainter, QColor, QBrush, QPen, QFont, QPainterPath,
                          QLinearGradient, QAction)

from ui.qt.components.seat_widget import SeatWidget
from ui.qt.components.board_widget import BoardWidget
from ui.qt.controls.action_buttons import ActionButtons
from ui.qt.panels.gto_panel import GTOPanel
from ui.qt.panels.stats_panel import StatsPanel, DetailedStatsDialog
from ui.qt.components.chip_widget import ChipStackWidget
from ui.qt.styles.poker_styles import get_table_gradient_color, get_seat_border_color
from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPixmapItem
from ui.qt.client import GameClient
from ui.qt.shortcuts import ShortcutHandler
from ui.qt.dialogs.bot_decision_dialog import BotDecisionDialog
from ui.qt.dialogs.game_over_dialog import GameOverDialog
from ui.qt.dialogs.settings_dialog import SettingsDialog
from ui.qt.dialogs.hand_history_dialog import HandHistoryDialog
from ui.qt.animations import AnimationManager
from config.settings import load_settings, save_settings
from database.session import GameSession
from models.action import Action, ActionType


class TableSurface(QWidget):
    """The green felt poker table surface with seats arranged in an ellipse."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._seats: list[SeatWidget] = []
        self._num_players = 6
        self._board = BoardWidget()
        self._board.setParent(self)
        self._chip_widgets: dict[int, ChipStackWidget] = {}  # seat -> ChipStackWidget
        self.setMinimumSize(700, 500)
        self._animation_manager = None  # Will be set after initialization

    def setup_seats(self, num_players: int):
        self._num_players = num_players

        # Remove old seats
        for s in self._seats:
            s.setParent(None)
            s.deleteLater()
        self._seats.clear()

        # Create new seats
        for i in range(num_players):
            seat = SeatWidget(seat=i, parent=self)
            self._seats.append(seat)

        self._update_layout()
        self._update_chip_positions()
        self.update()

    def _update_chip_positions(self):
        """Position chip widgets in front of each player (toward player, not center)."""
        if not self._seats:
            return

        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2

        # 椭圆椭圆参数
        rx = w / 2 - 100
        ry = h / 2 - 80
        n = len(self._seats)
        angle_step = (2 * math.pi) / n

        # 筹码在玩家桌前方位置（更接近实际德州扑克体验）
        for i, seat in enumerate(self._seats):
            # 计算角度（Hero在底部，其他顺时针）
            if i == 0:
                angle = math.pi / 2  # Hero在底部
            else:
                angle = (math.pi / 2) + (i - 1) * angle_step

            # 座位位置（在椭圆上）
            seat_ex = cx + rx * math.cos(angle)
            seat_ey = cy + ry * math.sin(angle)

            # 筹码位置：从座位位置向外延伸（向桌外方向）
            # 延伸距离：从座位中心向外推80像素
            chip_distance = 80

            ex = seat_ex - chip_distance * math.cos(angle)
            ey = seat_ey - chip_distance * math.sin(angle)

            # 确保筹码widget存在
            if i not in self._chip_widgets:
                chip_stack = ChipStackWidget(seat=i, parent=self)
                chip_stack.hide()
                self._chip_widgets[i] = chip_stack

            chip_stack = self._chip_widgets[i]
            chip_stack.move(int(ex - chip_stack.width() / 2), int(ey))

    def _update_layout(self):
        """Position seats in an ellipse around the table."""
        if not self._seats:
            return

        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2

        # Ellipse radii (leave margin for seat widgets)
        rx = w / 2 - 100
        ry = h / 2 - 80

        n = len(self._seats)
        angle_step = (2 * math.pi) / n

        for i, seat in enumerate(self._seats):
            # Angle: Hero at bottom (90 degrees), others distributed clockwise
            # Qt: 0°=right, 90°=bottom, 180°=left, 270°=top
            angle = (math.pi / 2) + (i * angle_step)

            # Calculate ellipse position
            ex = cx + rx * math.cos(angle)
            ey = cy + ry * math.sin(angle)

            # Adjust for seat widget size (center the widget on the point)
            sx = ex - seat.width() / 2
            sy = ey - seat.height() / 2

            # Keep the whole seat (including hole cards) inside the table area
            sx = max(0, min(sx, w - seat.width()))
            sy = max(0, min(sy, h - seat.height()))

            seat.move(int(sx), int(sy))

        # Board in center
        bw = self._board.sizeHint().width()
        bh = self._board.sizeHint().height()
        self._board.move(int(cx - bw / 2), int(cy - bh / 2))

        # Position chip widgets in front of each seat
        self._update_chip_positions()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_layout()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2
        rx = w / 2 - 40
        ry = h / 2 - 30

        # Outer rim (dark wood)
        painter.setBrush(QBrush(QColor("#4a3728")))
        painter.setPen(QPen(QColor("#3a2718"), 3))
        painter.drawEllipse(QRectF(cx - rx - 8, cy - ry - 8, (rx + 8) * 2, (ry + 8) * 2))

        # Felt gradient - using styles module
        gradient = get_table_gradient_color(int(rx * 2), int(ry * 2))
        painter.setBrush(QBrush(gradient))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(cx - rx, cy - ry, rx * 2, ry * 2))

        # Inner line
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#2ecc71"), 1, Qt.PenStyle.DashLine))
        painter.drawEllipse(QRectF(cx - rx + 15, cy - ry + 15,
                                    (rx - 15) * 2, (ry - 15) * 2))

        painter.end()

    def get_seats(self) -> list[SeatWidget]:
        return self._seats

    def get_board(self) -> BoardWidget:
        return self._board

    def set_animation_manager(self, animation_manager):
        """Set the animation manager for this table surface."""
        self._animation_manager = animation_manager

    def get_animation_manager(self):
        """Get the animation manager for this table surface."""
        return self._animation_manager


class MainWindow(QMainWindow):
    """Main application window for the Poker GTO Trainer."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Poker GTO Trainer")
        self.setMinimumSize(900, 700)
        self.resize(1100, 800)

        # Load settings
        self._settings = load_settings()
        self._num_players = self._settings.get("num_players", 6)
        self._stack_bb = self._settings.get("stack_bb", 100)
        self.gto_hints_enabled = self._settings.get("gto_hints_enabled", True)

        # Readable tooltips everywhere (light text on a dark box)
        app = QApplication.instance()
        if app is not None and "QToolTip" not in app.styleSheet():
            app.setStyleSheet(app.styleSheet() + """
                QToolTip { background-color: #1e293b; color: #f1f5f9; border: 1px solid #475569;
                           border-radius: 4px; padding: 6px 10px; font-size: 12px; }""")

        self._client = GameClient(num_players=self._num_players,
                                   stack_bb=self._stack_bb)
        self._client.set_rebuy(self._settings.get("rebuy_enabled", False))

        # Initialize database session for recording decisions
        self._session = GameSession(num_players=self._num_players,
                                     stack_depth=f"{self._stack_bb}bb")

        # Initialize panels before setup_ui
        self._gto_panel = GTOPanel()
        # H button goes through the same toggle as the H key / menu
        self._gto_panel._toggle_btn.clicked.disconnect()
        self._gto_panel._toggle_btn.clicked.connect(self._toggle_gto_hints)
        self._stats_panel = StatsPanel()
        self._stats_panel.hide()

        self._setup_menu()
        self._setup_ui()
        self._setup_statusbar()
        self._connect_signals()

        # Initialize animation manager
        self._animation_manager = AnimationManager(self._table_surface)
        self._table_surface.set_animation_manager(self._animation_manager)

        # Set deck position for dealing animations (center of table)
        QTimer.singleShot(100, self._setup_deck_position)

        # Bot action delay timer
        self._bot_delay_timer = QTimer()
        self._bot_delay_timer.timeout.connect(self._continue_after_bot)
        self._bot_delay_timer.setSingleShot(True)

        # Initialize table with default 6 players
        self._table_surface.setup_seats(self._num_players)
        self._init_seats_display()

        # Keyboard shortcuts
        self._shortcuts = ShortcutHandler(
            self._action_buttons, self._gto_panel, self._on_next_hand,
            gto_toggle_fn=self._toggle_gto_hints)
        self._shortcuts.install(self)

        # Initial GTO panel state
        if not self.gto_hints_enabled:
            self._gto_panel.toggle_visibility()

        # Offer to resume a saved game once the window is up
        if GameClient.has_saved_game():
            QTimer.singleShot(300, self._offer_resume)

    # ---- save / resume -------------------------------------------------

    def closeEvent(self, event):
        """Ask to save the game (if one is going) before closing."""
        if getattr(self, "_skip_save_prompt", False) or not self._client.has_game():
            event.accept()
            return
        answer = QMessageBox.question(
            self, "Save game?",
            "Save this game so you can resume it next time?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Yes)
        if answer == QMessageBox.StandardButton.Cancel:
            event.ignore()
            return
        self._bot_delay_timer.stop()
        if answer == QMessageBox.StandardButton.Yes:
            try:
                self._client.save_game()
            except Exception as e:
                QMessageBox.warning(self, "Save failed", f"Couldn't save the game:\n{e}")
                event.ignore()
                return
        else:
            GameClient.delete_saved_game()  # don't offer an older save next time
        event.accept()

    def _offer_resume(self):
        answer = QMessageBox.question(
            self, "Resume game?",
            "You have a saved game. Load it and pick up where you left off?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if answer != QMessageBox.StandardButton.Yes:
            GameClient.delete_saved_game()
            return
        if not self._client.load_game():
            GameClient.delete_saved_game()
            QMessageBox.warning(self, "Couldn't load",
                                "The saved game couldn't be loaded, so it was removed.")
            return
        self._client.set_rebuy(self._rebuy_action.isChecked())  # menu setting wins
        self._restore_table_view()
        self._client.resume()

    def _restore_table_view(self):
        """Redraw the table from the loaded game state (no deal animations)."""
        c = self._client
        state = c._table.state
        self._num_players = c._num_players
        self._stack_bb = c._stack_bb
        for combo, text in ((self._table_combo, None), (self._stack_combo, f"{self._stack_bb}bb")):
            combo.blockSignals(True)
            if text is None:
                combo.setCurrentIndex(0 if self._num_players == 6 else 1)
            else:
                combo.setCurrentText(text)
            combo.blockSignals(False)
        self._6max_action.setChecked(self._num_players == 6)
        self._9max_action.setChecked(self._num_players == 9)
        self._table_surface.setup_seats(self._num_players)
        self._init_seats_display()
        for chip_stack in self._table_surface._chip_widgets.values():
            chip_stack.set_amount(0)
            chip_stack.hide()

        self._game_started = True
        seats = self._table_surface.get_seats()
        hand_over = state.is_hand_over
        for p in state.players:
            if p.seat >= len(seats):
                continue
            seat = seats[p.seat]
            seat.clear()
            seat.set_player(name=p.name, stack=p.stack,
                            position=c._table.get_position_name(p.seat), is_hero=p.is_human)
            seat.set_eliminated(getattr(p, "is_eliminated", False))
            if not p.is_active:
                seat.set_active(False)
                seat.set_folded(True)
            elif p.hand:
                seat.set_cards(c._card_str(p.hand[0]), c._card_str(p.hand[1]),
                               face_up=p.is_human)
            if p.current_bet > 0 and not hand_over:
                self._animation_manager.show_bet_chips(p.seat, p.current_bet, "bet")
        for seat_idx, text in c.last_actions().items():
            if seat_idx < len(seats) and not seats[seat_idx]._is_folded:
                seats[seat_idx].set_action(text)

        self._btn_run_out.setVisible(False)
        if hand_over:
            self._btn_next_hand.setText("Next Hand")
            self._btn_next_hand.setVisible(True)
            self._status_label.setText("Game resumed - hand over")
        else:
            self._btn_next_hand.setVisible(False)
            self._status_label.setText("Game resumed")
        self._status_label.setStyleSheet("color: #2ecc71;")
        self.statusBar().showMessage(f"Resumed saved game - hand #{c._table.hand_number}", 5000)

    def _setup_menu(self):
        menubar = self.menuBar()

        # File menu
        file_menu = menubar.addMenu("&File")

        new_game_action = QAction("&New Game", self)
        new_game_action.setShortcut("Ctrl+N")
        new_game_action.triggered.connect(self._on_new_game)
        file_menu.addAction(new_game_action)

        file_menu.addSeparator()

        exit_action = QAction("E&xit", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # Settings menu
        settings_menu = menubar.addMenu("&Settings")

        settings_action = QAction("&Settings...", self)
        settings_action.triggered.connect(self._on_settings)
        settings_menu.addAction(settings_action)

        settings_menu.addSeparator()

        self._6max_action = QAction("6-Max Table", self)
        self._6max_action.setCheckable(True)
        self._6max_action.setChecked(True)
        self._6max_action.triggered.connect(lambda: self._switch_table(6))

        self._9max_action = QAction("9-Max Table", self)
        self._9max_action.setCheckable(True)
        self._9max_action.triggered.connect(lambda: self._switch_table(9))

        settings_menu.addAction(self._6max_action)
        settings_menu.addAction(self._9max_action)

        settings_menu.addSeparator()
        self._rebuy_action = QAction("Rebuy When Busted", self)
        self._rebuy_action.setCheckable(True)
        self._rebuy_action.setChecked(self._settings.get("rebuy_enabled", False))
        self._rebuy_action.setToolTip("On: busted players buy back in. Off: they're out, "
                                      "and the game ends when you bust or you're the last one left.")
        self._rebuy_action.toggled.connect(self._on_rebuy_toggled)
        settings_menu.addAction(self._rebuy_action)

        # View menu
        view_menu = menubar.addMenu("&View")

        self._gto_toggle_action = QAction("Toggle GTO &Hints", self)
        self._gto_toggle_action.setShortcut("H")
        self._gto_toggle_action.setCheckable(True)
        self._gto_toggle_action.setChecked(self.gto_hints_enabled)
        self._gto_toggle_action.triggered.connect(self._toggle_gto_hints)
        view_menu.addAction(self._gto_toggle_action)

        view_menu.addSeparator()

        hand_history_action = QAction("&Hand History", self)
        hand_history_action.setShortcut("Ctrl+H")
        hand_history_action.triggered.connect(self._on_hand_history)
        view_menu.addAction(hand_history_action)

        view_menu.addSeparator()

        self._stats_toggle_action = QAction("Show &Statistics", self)
        self._stats_toggle_action.setShortcut("Ctrl+S")
        self._stats_toggle_action.setCheckable(True)
        self._stats_toggle_action.setChecked(False)
        self._stats_toggle_action.triggered.connect(self._toggle_stats_panel)
        view_menu.addAction(self._stats_toggle_action)

        view_menu.addSeparator()

        last_decisions_action = QAction("&Bot Decisions (Last Hand)", self)
        last_decisions_action.setShortcut("Ctrl+B")
        last_decisions_action.triggered.connect(self._show_last_bot_decisions)
        view_menu.addAction(last_decisions_action)

        self._bot_popup_action = QAction("Show Bot Decisions After Every Hand", self)
        self._bot_popup_action.setCheckable(True)
        self._bot_popup_action.setChecked(self._settings.get("show_bot_decisions", False))
        self._bot_popup_action.toggled.connect(self._on_bot_popup_toggled)
        view_menu.addAction(self._bot_popup_action)

        view_menu.addSeparator()
        self._hole_cam_action = QAction("&Hole Cam Odds (All Hands)", self)
        self._hole_cam_action.setShortcut("O")
        self._hole_cam_action.setCheckable(True)
        self._hole_cam_action.toggled.connect(lambda on: self._hole_cam_btn.setChecked(on))
        view_menu.addAction(self._hole_cam_action)

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # Table selector bar
        selector_bar = QHBoxLayout()
        selector_bar.setContentsMargins(10, 4, 10, 4)
        selector_label = QLabel("Table:")
        selector_label.setFont(QFont("Segoe UI", 9))
        selector_label.setStyleSheet("color: #bdc3c7;")
        selector_bar.addWidget(selector_label)

        self._table_combo = QComboBox()
        self._table_combo.addItems(["6-Max", "9-Max"])
        self._table_combo.setFixedWidth(100)
        self._table_combo.currentIndexChanged.connect(self._on_table_combo_changed)
        selector_bar.addWidget(self._table_combo)
        selector_bar.addStretch()

        # Stack depth selector
        stack_label = QLabel("Stack:")
        stack_label.setFont(QFont("Segoe UI", 9))
        stack_label.setStyleSheet("color: #bdc3c7;")
        selector_bar.addWidget(stack_label)
        self._stack_combo = QComboBox()
        self._stack_combo.addItems(["100bb", "250bb", "400bb", "20bb"])
        self._stack_combo.setCurrentText(f"{self._stack_bb}bb")  # show the saved choice
        self._stack_combo.setFixedWidth(80)
        self._stack_combo.currentTextChanged.connect(self._on_stack_changed)
        selector_bar.addWidget(self._stack_combo)

        # Hole cam: every player's real odds. A training "cheat", so it is off by
        # default and never remembered between sessions.
        selector_bar.addSpacing(16)
        self._hole_cam_btn = QPushButton("👁 Hole Cam")
        self._hole_cam_btn.setCheckable(True)
        self._hole_cam_btn.setToolTip("Show every player's real odds of winning (O).\n"
                                      "The game can see all the cards - you can't. Off by default.")
        self._hole_cam_btn.setStyleSheet(
            "QPushButton { background-color: #2c3e50; color: #bdc3c7; border: 1px solid #4a5f78; "
            "border-radius: 4px; padding: 2px 10px; font-size: 11px; }"
            "QPushButton:checked { background-color: #8e44ad; color: white; border-color: #a569bd; }")
        self._hole_cam_btn.toggled.connect(self._on_hole_cam_toggled)
        selector_bar.addWidget(self._hole_cam_btn)
        selector_bar.addStretch()

        self._status_label = QLabel("Ready")
        self._status_label.setFont(QFont("Segoe UI", 9))
        self._status_label.setStyleSheet("color: #2ecc71;")
        selector_bar.addWidget(self._status_label)

        main_layout.addLayout(selector_bar)

        # Table area + GTO panel + Stats panel
        table_area = QHBoxLayout()
        table_area.setSpacing(0)

        # Poker table surface
        self._table_surface = TableSurface()
        self._table_surface.setSizePolicy(QSizePolicy.Policy.Expanding,
                                           QSizePolicy.Policy.Expanding)
        table_area.addWidget(self._table_surface, stretch=1)

        # GTO panel (right side)
        table_area.addWidget(self._gto_panel)

        # Stats panel (right side, toggleable)
        table_area.addWidget(self._stats_panel)

        main_layout.addLayout(table_area, stretch=1)

        # Action buttons + Next Hand
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(0)

        self._action_buttons = ActionButtons()
        self._action_buttons.disable_all()
        bottom_row.addWidget(self._action_buttons, stretch=1)

        self._btn_next_hand = QPushButton("Next Hand")
        self._btn_next_hand.setFixedSize(100, 26)
        self._btn_next_hand.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self._btn_next_hand.setStyleSheet(
            "QPushButton { background-color: #2980b9; color: white; border-radius: 4px; }"
            "QPushButton:hover { background-color: #3498db; }"
        )
        self._btn_next_hand.clicked.connect(self._on_next_hand)
        # Before the first hand this button starts a new game
        self._game_started = False
        self._btn_next_hand.setText("New Game")
        self._btn_next_hand.setVisible(True)
        # Sits on the bet-size row after Set, so the big action buttons never resize
        self._action_buttons.add_row_button(self._btn_next_hand, gap=12)

        # After a hand that ended before the river: deal the rest of the board
        self._btn_run_out = QPushButton("Run It Out")
        self._btn_run_out.setFixedSize(100, 26)
        self._btn_run_out.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self._btn_run_out.setStyleSheet(
            "QPushButton { background-color: #d35400; color: white; border-radius: 4px; }"
            "QPushButton:hover { background-color: #e67e22; }"
        )
        self._btn_run_out.clicked.connect(self._on_run_out)
        self._btn_run_out.setVisible(False)
        self._action_buttons.add_row_button(self._btn_run_out, gap=6)

        main_layout.addLayout(bottom_row)

        # Dark theme
        self.setStyleSheet("""
            QMainWindow { background-color: #1a1a2e; }
            QWidget { background-color: #1a1a2e; color: #ecf0f1; }
            QMenuBar { background-color: #16213e; color: #ecf0f1; }
            QMenuBar::item:selected { background-color: #2c3e50; }
            QMenu { background-color: #16213e; color: #ecf0f1; border: 1px solid #2c3e50; }
            QMenu::item:selected { background-color: #2c3e50; }
            QComboBox { background-color: #2c3e50; color: #ecf0f1; border: 1px solid #555;
                        border-radius: 3px; padding: 2px 6px; }
            QComboBox QAbstractItemView { background-color: #2c3e50; color: #ecf0f1;
                                           selection-background-color: #3498db; }
            QStatusBar {
                background-color: #0a1628;
                color: #ecf0f1;
                border-top: 1px solid #2c3e50;
                padding: 2px 5px;
                font-size: 11px;
            }
        """)

    def _setup_statusbar(self):
        self.statusBar().showMessage("Poker GTO Trainer | Press Ctrl+N to start a new game")

    def _connect_signals(self):
        self._client.state_updated.connect(self._on_state_updated)
        self._client.hero_turn.connect(self._on_hero_turn)
        self._client.hint_updated.connect(lambda hint: self._gto_panel.update_strategy(hint or None))
        self._client.hand_started.connect(self._on_hand_started)
        self._client.hand_ended.connect(self._on_hand_ended)
        self._client.bot_deciding.connect(self._on_bot_deciding)
        self._client.game_over.connect(self._on_game_over)
        self._client.allin_reveal.connect(self._on_allin_reveal)
        self._client.odds_updated.connect(self._on_odds_updated)
        self._client.bot_action.connect(self._on_bot_action)
        self._client.player_folded.connect(self._on_player_folded)

        # Animation signals
        self._client.card_dealt.connect(self._on_card_dealt)
        self._client.chips_bet.connect(self._on_chips_bet)
        self._client.chips_to_pot.connect(self._on_chips_to_pot)
        self._client.winner_collects_pot.connect(self._on_winner_collects_pot)
        self._client.showdown_cards.connect(self._on_showdown_cards)

        self._action_buttons.fold_clicked.connect(
            lambda: self._client.process_hero_action(Action(ActionType.FOLD)))
        self._action_buttons.check_clicked.connect(
            lambda: self._client.process_hero_action(Action(ActionType.CHECK)))
        self._action_buttons.call_clicked.connect(
            lambda amt: self._client.process_hero_action(Action(ActionType.CALL, amt)))
        self._action_buttons.raise_clicked.connect(
            lambda amt: self._client.process_hero_action(Action(
                ActionType.BET if self._action_buttons._current_bet == 0 else ActionType.RAISE, amt)))
        self._action_buttons.all_in_clicked.connect(
            lambda: self._client.process_hero_action(Action(ActionType.ALL_IN, 0)))

    def _init_seats_display(self):
        """Initialize seat display with player info from GameClient."""
        seats = self._table_surface.get_seats()
        state_snapshot = self._client.get_state_snapshot()

        # Always use configured num_players for seat count
        # Only use actual players if a hand is in progress
        players = state_snapshot.get("players", [])
        is_game_in_progress = (state_snapshot.get("round") in
                             ("preflop", "flop", "turn", "river") and
                             not state_snapshot.get("is_hand_over", True))

        # If game in progress, use actual player data
        if is_game_in_progress and players:
            # Use actual game state
            for p in players:
                seat_idx = p["seat"]
                if seat_idx < len(seats):
                    seat = seats[seat_idx]
                    seat.show()
                    pos = p.get("position", f"Seat{seat_idx}")
                    name = p.get("name", f"Player{seat_idx}")
                    stack = p.get("stack", 0)
                    is_hero = p.get("is_human", False)
                    seat.set_player(name=name, stack=stack, position=pos, is_hero=is_hero)
                    seat.set_current(False)
                    seat.clear()
        else:
            # Use default player info based on configured table size
            # Default positions for display (will be updated when game starts)
            # These assume dealer_seat=0; actual positions will be updated from game state
            positions_6 = ["BTN", "SB", "BB", "UTG", "MP", "CO"]
            positions_9 = ["BTN", "SB", "BB", "UTG", "UTG+1", "MP1", "MP2", "LJ", "CO"]
            positions = positions_6 if self._num_players <= 6 else positions_9

            for i, seat in enumerate(seats):
                if i >= self._num_players:
                    seat.hide()
                    continue
                seat.show()
                pos = positions[i] if i < len(positions) else f"Seat{i}"
                is_hero = (i == 0)
                name = "You" if is_hero else f"Bot{i}"
                seat.set_player(name=name, stack=self._stack_bb * (self._client._table.bb_amount if self._client._table else 2),
                                position=pos, is_hero=is_hero)
                seat.set_current(False)
                seat.clear()

        # Hide extra seats based on configured table size
        for i in range(self._num_players, len(seats)):
            seats[i].hide()

    def _on_new_game(self):
        self._game_started = True
        self._btn_next_hand.setVisible(False)
        self._btn_run_out.setVisible(False)

        # 清除所有筹码
        for chip_stack in self._table_surface._chip_widgets.values():
            chip_stack.set_amount(0)
            chip_stack.hide()

        self._client.new_game()
        self._client.start_hand()
        self._status_label.setText("Game in progress")
        self._status_label.setStyleSheet("color: #2ecc71;")

    def _on_table_combo_changed(self, index: int):
        np_ = 6 if index == 0 else 9
        self._switch_table(np_)

    def _switch_table(self, num_players: int):
        self._num_players = num_players
        self._6max_action.setChecked(num_players == 6)
        self._9max_action.setChecked(num_players == 9)
        self._table_combo.setCurrentIndex(0 if num_players == 6 else 1)
        self._table_surface.setup_seats(num_players)
        self._init_seats_display()
        self._client.set_num_players(num_players)

    def _show_last_bot_decisions(self):
        info = getattr(self, "_last_hand_info", None)
        if not info or not info.get("decisions"):
            self.statusBar().showMessage("No bot decisions to show yet - finish a hand first")
            return
        dlg = BotDecisionDialog(info, self)
        dlg.show()

    def _on_hole_cam_toggled(self, on: bool):
        if self._hole_cam_action.isChecked() != on:
            self._hole_cam_action.setChecked(on)
        self._client.set_hole_cam(on)
        if not on:
            for seat in self._table_surface.get_seats():
                seat.set_odds(seat._odds_known, None, seat._odds_players)

    def _on_odds_updated(self, info: dict):
        """Odds badges on the cards: the player's own view, plus hole cam if on."""
        known = info.get("known") or {}
        cam = info.get("cam") if self._hole_cam_btn.isChecked() else None
        players = info.get("players", 2)
        for i, seat in enumerate(self._table_surface.get_seats()):
            seat.set_odds(known.get(i), (cam or {}).get(i), players)

    def _on_rebuy_toggled(self, checked: bool):
        self._settings["rebuy_enabled"] = checked
        save_settings(self._settings)
        self._client.set_rebuy(checked)
        self.statusBar().showMessage(
            "Rebuys on: busted players buy back in at the next hand" if checked else
            "Rebuys off: busted players are out - last one standing wins", 5000)

    def _on_game_over(self, info: dict):
        """Rebuys off and the game is decided: show the result after a beat."""
        self._game_started = False
        self._btn_next_hand.setText("New Game")
        self._btn_next_hand.setVisible(True)
        self._btn_run_out.setVisible(False)
        self._action_buttons.disable_all()
        won = info.get("won")
        self._status_label.setText("You won the game!" if won else "You're out - game over")
        self._status_label.setStyleSheet("color: #f1c40f;" if won else "color: #e74c3c;")
        GameClient.delete_saved_game()
        QTimer.singleShot(1500, lambda: self._show_game_over(info))

    def _show_game_over(self, info: dict):
        dlg = GameOverDialog(info, self)
        if dlg.exec():
            self._on_new_game()

    def _on_bot_popup_toggled(self, checked: bool):
        self._settings["show_bot_decisions"] = checked
        save_settings(self._settings)

    def _on_run_out(self):
        """Deal the remaining board cards after the hand is over (display only)."""
        self._btn_run_out.setVisible(False)
        result = self._client.run_it_out()
        if not result:
            return
        board = self._table_surface.get_board()
        board.set_community_cards(result["board"])
        board.set_street("river")
        if result["hero_hand"]:
            self.statusBar().showMessage(
                f"Run out: {' '.join(result['board'])} | You would have had: {result['hero_hand']}")

    def _on_next_hand(self):
        if not self._game_started:
            self._on_new_game()
            return
        self._btn_next_hand.setVisible(False)
        self._btn_run_out.setVisible(False)
        self._client.start_hand()

    def _on_stack_changed(self, stack_depth: str):
        """Starting stack for new games (it used to only relabel the seats)."""
        self._stack_bb = int(stack_depth.replace("bb", ""))
        if not hasattr(self, "_client"):
            return
        self._client.set_stack_bb(self._stack_bb)
        self._settings["stack_bb"] = self._stack_bb
        save_settings(self._settings)
        if getattr(self, "_game_started", False):
            self.statusBar().showMessage(
                f"Stack set to {stack_depth} - it applies when you start a new game (File > New Game)", 6000)
        else:
            self._init_seats_display()

    def _toggle_gto_hints(self):
        """Toggle GTO hints display and persist to settings."""
        self.gto_hints_enabled = not self.gto_hints_enabled
        self._gto_panel.toggle_visibility()
        self._settings["gto_hints_enabled"] = self.gto_hints_enabled
        save_settings(self._settings)
        self.statusBar().showMessage(
            f"GTO Hints {'enabled' if self.gto_hints_enabled else 'disabled'}",
            2000,
        )

    def _on_settings(self):
        """Open settings dialog and apply changes."""
        dlg = SettingsDialog(self)
        if dlg.exec():
            # Reload settings after dialog OK
            self._settings = load_settings()
            new_players = self._settings.get("num_players", self._num_players)
            new_stack = self._settings.get("stack_bb", self._stack_bb)
            new_hints = self._settings.get("gto_hints_enabled", True)

            # Update GTO hints toggle
            if new_hints != self.gto_hints_enabled:
                self.gto_hints_enabled = new_hints
                self._gto_toggle_action.setChecked(new_hints)
                if not new_hints:
                    self._gto_panel.update_strategy(None)

            # Apply table changes (requires new game)
            if new_players != self._num_players or new_stack != self._stack_bb:
                self._num_players = new_players
                self._stack_bb = new_stack
                self._table_combo.setCurrentIndex(0 if new_players == 6 else 1)
                self._stack_combo.setCurrentText(f"{new_stack}bb")
                self.statusBar().showMessage(
                    "Settings saved — Start new game to apply table changes",
                    4000,
                )
            else:
                self.statusBar().showMessage("Settings saved", 2000)

    def _on_hand_history(self):
        dlg = HandHistoryDialog(self)
        dlg.exec()

    def _toggle_stats_panel(self):
        """Toggle statistics panel visibility."""
        visible = self._stats_toggle_action.isChecked()
        self._stats_panel.setVisible(visible)
        if visible:
            # Load stats from database
            self._update_stats_panel()
            self.statusBar().showMessage("Statistics panel shown", 2000)
        else:
            self.statusBar().showMessage("Statistics panel hidden", 2000)

    def _update_stats_panel(self):
        """Update stats panel with current statistics."""
        from analytics.stats_calculator import StatsCalculator
        from database.models import get_connection

        conn = get_connection()
        try:
            calc = StatsCalculator(conn)
            stats = calc.calculate_all_stats()
            self._stats_panel.update_stats(stats)
        finally:
            conn.close()

    def _on_hero_turn(self, info: dict):
        available = info.get("available_actions", [])
        has_check = any(a[0] == "check" for a in available)
        call_amount = 0
        for a in available:
            if a[0] == "call":
                call_amount = a[1]
                break
        min_raise = 0
        max_raise = 0
        # Handle both "raise" and "bet" actions for postflop
        for a in available:
            if a[0] in ("raise", "bet"):
                if min_raise == 0 or a[1] < min_raise:
                    min_raise = a[1]
                if a[1] > max_raise:
                    max_raise = a[1]

        can_all_in = any(a[0] == "all_in" for a in available)
        pot = info.get("pot", 0)
        hero_bet = info.get("hero_bet", 0)
        if min_raise > 0 and "hero_stack" in info:
            # The engine only lists min and a suggested pot-size raise; the real
            # maximum is everything the hero has (raise-to total).
            max_raise = max(max_raise, hero_bet + info["hero_stack"])
        self._action_buttons.set_actions(
            can_fold=True,
            can_check=has_check,
            call_amount=call_amount,
            min_raise=min_raise,
            max_raise=max_raise,
            can_all_in=can_all_in,
            pot=pot,
            current_bet=info.get("current_bet", 0),
            hero_bet=hero_bet,
        )
        self._status_label.setText("Your turn")
        self._status_label.setStyleSheet("color: #f1c40f; font-weight: bold;")
        mode = "Training" if self.gto_hints_enabled else "Challenge"
        self.statusBar().showMessage(
            f"Your turn | Position: {info.get('position', '')} | "
            f"Pot: ${pot} | Mode: {mode}"
        )

        # Update GTO panel only if hints enabled
        # Always give the panel the latest hint; the H toggle only controls visibility
        self._gto_panel.update_strategy(info.get("gto_hint"))

    def _on_hand_started(self, info: dict):
        self.statusBar().showMessage(f"Hand #{info.get('hand_number', '?')}")
        # Reset seat displays
        seats = self._table_surface.get_seats()
        board = self._table_surface.get_board()
        board.clear()
        for seat in seats:
            seat.clear()
            seat.set_active(True)

    def _on_hand_ended(self, info: dict):
        self._action_buttons.disable_all()
        self._btn_next_hand.setText("Next Hand")
        self._btn_next_hand.setVisible(True)
        board_len = len(self._client.get_state_snapshot().get("community_cards", []))
        self._btn_run_out.setVisible(board_len < 5)
        winner = info.get("winner", "?")
        pot = info.get("pot_size", 0)
        hero_change = info.get("hero_stack_change", 0)
        winnings = info.get("winnings") or {}
        names = {p["seat"]: p["name"] for p in self._client.get_state_snapshot().get("players", [])}
        hand = f" ({info['hand_name']})" if info.get("hand_name") else ""
        if len(winnings) > 1:
            parts = ", ".join(f"{names.get(s, s)} ${a}" for s, a in winnings.items())
            self._status_label.setText(f"Split pot: {parts}{hand}")
        else:
            self._status_label.setText(f"Hand over: {winner} wins ${pot}{hand}")
        self._status_label.setStyleSheet(
            "color: #2ecc71;" if hero_change >= 0 else "color: #e74c3c;")
        self.statusBar().showMessage(
            f"Winner: {winner} | Pot: ${pot} | Your change: ${hero_change:+d}"
        )
        self._gto_panel.update_strategy(None)

        # Update stats panel if visible
        if self._stats_panel.isVisible():
            self._update_stats_panel()

        # Bot decision review: kept for View > Bot Decisions; pops up only if enabled
        self._last_hand_info = info
        if info.get("decisions") and self._bot_popup_action.isChecked():
            self._show_last_bot_decisions()

    def _on_bot_deciding(self, seat: int):
        seats = self._table_surface.get_seats()
        if seat < len(seats):
            self._status_label.setText(f"Bot {seat + 1} thinking...")
            self._status_label.setStyleSheet("color: #95a5a6;")

    def _on_bot_action(self, info: dict):
        """Handle bot action signal and display the action."""
        seat = info["seat"]
        action_type = info["action_type"]
        amount = info.get("amount", 0)
        position = info["position"]

        # Update status label
        self._status_label.setText(f"Bot {seat} ({position}): {action_type} ${amount}")
        self._status_label.setStyleSheet("color: #f39c12;")

        # Update seat widget
        seats = self._table_surface.get_seats()
        if seat < len(seats):
            seat_widget = seats[seat]
            seat_widget.set_action(f"{action_type} ${amount}")

            # Handle folded players
            if action_type == "fold":
                seat_widget.set_active(False)
                # Trigger fold signal to show robot avatar
                self._client.player_folded.emit(seat)
            else:
                seat_widget.set_active(True)

        # Delay 1 second before processing next bot
        self._bot_delay_timer.start(1000)

    def _on_player_folded(self, seat: int):
        """Handle player folded signal - trigger fold animation."""
        self._animation_manager.fold_cards(seat)

    def _on_card_dealt(self, info: dict):
        """Handle card dealt signal - add card to seat with animation."""
        seat = info["seat"]
        card_index = info["card_index"]
        card_str = info["card_str"]

        self._animation_manager.deal_card(seat, card_index, card_str)

        # Hero's own cards are shown face up as they arrive
        seats = self._table_surface.get_seats()
        if seat < len(seats) and seats[seat]._is_hero:
            card = seats[seat]._card1 if card_index == 0 else seats[seat]._card2
            card.set_card(card_str, face_up=True)

    def _on_chips_bet(self, info: dict):
        """Handle chips bet signal - show chips with animation."""
        seat = info["seat"]
        amount = info["amount"]
        action_type = info["action_type"]

        self._animation_manager.show_bet_chips(seat, amount, action_type)

        # Also show action text on seat
        self._animation_manager.animate_action(seat, action_type, amount)

    def _on_chips_to_pot(self, info: dict):
        """Handle chips to pot signal - animate chips moving to pot."""
        amount = info["amount"]

        # Animate chips moving to pot
        self._animation_manager.move_chips_to_pot()

        # Update pot display in status
        self._status_label.setText(f"Pot: ${amount}")
        self._status_label.setStyleSheet("color: #f39c12;")

    def _on_winner_collects_pot(self, info: dict):
        """Handle winner collects pot signal - animate chips collection."""
        winnings = info.get("winnings") or {info["winner_seat"]: info["amount"]}
        seats = self._table_surface.get_seats()
        for s in seats:                 # no bet chips left beside anyone once the pot is awarded
            s.clear_chips()
        for i, (seat, amount) in enumerate(winnings.items()):
            if i == 0:
                self._animation_manager.collect_chips_by_winner(seat, amount)
            elif seat < len(seats):
                seats[seat].show_win_animation(f"+${amount}")

    def _on_allin_reveal(self, cards: dict):
        """All-in before the river: flip the players' cards before the board runs out."""
        seats = self._table_surface.get_seats()
        self._revealed_seats = set(cards)
        self._action_buttons.disable_all()
        self._gto_panel.update_strategy(None)
        self._status_label.setText("All-in - running it out")
        self.statusBar().showMessage("All-in - dealing the rest of the board")
        self._status_label.setStyleSheet("color: #f39c12;")
        for seat, (c1, c2) in cards.items():
            if seat < len(seats):
                seats[seat]._card1.set_card(c1, face_up=False)
                seats[seat]._card2.set_card(c2, face_up=False)
                QTimer.singleShot(150, lambda s=seat: self._animation_manager.flip_card(s, 0))
                QTimer.singleShot(300, lambda s=seat: self._animation_manager.flip_card(s, 1))

    def _on_showdown_cards(self, info: dict):
        """Handle showdown cards signal - reveal all cards with animations."""
        revealed = getattr(self, "_revealed_seats", set())
        self._revealed_seats = set()
        bot_cards = {s: c for s, c in info.get("bot_cards", {}).items() if s not in revealed}
        hero_cards = info.get("hero_cards")

        seats = self._table_surface.get_seats()

        # Reveal bot cards with flip animation
        for seat, cards in bot_cards.items():
            if seat < len(seats):
                seat_widget = seats[seat]
                if seat_widget._is_folded:
                    # Folded hands are shown face up but faded
                    seat_widget.reveal_folded_cards(cards[0], cards[1])
                else:
                    seat_widget._card1.set_card(cards[0], face_up=False)
                    seat_widget._card2.set_card(cards[1], face_up=False)
                    # Flip animations with slight delay
                    QTimer.singleShot(100, lambda s=seat: self._animation_manager.flip_card(s, 0))
                    QTimer.singleShot(200, lambda s=seat: self._animation_manager.flip_card(s, 1))

        # Reveal hero cards
        if hero_cards:
            hero_seat = 0  # Assuming hero is seat 0
            if hero_seat < len(seats) and seats[hero_seat]._is_folded:
                seats[hero_seat].reveal_folded_cards(hero_cards[0], hero_cards[1])
            elif hero_seat < len(seats):
                seat_widget = seats[hero_seat]
                seat_widget._card1.set_card(hero_cards[0], face_up=False)
                seat_widget._card2.set_card(hero_cards[1], face_up=False)
                QTimer.singleShot(100, lambda: self._animation_manager.flip_card(hero_seat, 0))
                QTimer.singleShot(200, lambda: self._animation_manager.flip_card(hero_seat, 1))

    def _continue_after_bot(self):
        """Continue to next actor after bot action delay."""
        if self._client and self._client._table:
            state = self._client._table.state
            if not state.is_hand_over:
                self._client._advance_to_next_actor()

    def _setup_deck_position(self):
        """Setup deck position for dealing animations."""
        w = self._table_surface.width()
        h = self._table_surface.height()
        # Deck position at center of table
        deck_pos = QPointF(w / 2 - 30, h / 2 - 42)
        self._animation_manager.set_deck_position(deck_pos)

        # Update pot center
        self._animation_manager.update_pot_center(QPointF(w / 2, h / 2))

    def _on_state_updated(self, state: dict):
        seats = self._table_surface.get_seats()
        board = self._table_surface.get_board()

        # Update community cards
        community = state.get("community_cards", [])
        board.set_community_cards(community if community else None)
        board.set_pot(state.get("pot", 0))
        board.set_street(state.get("round", ""))

        # Update seats
        for p in state.get("players", []):
            seat_idx = p["seat"]
            if seat_idx < len(seats):
                seat = seats[seat_idx]
                old_stack = seat._stack
                # No chips left but still in the hand = all-in, not bust
                seat.set_stack(p.get("stack", 0),
                               all_in=(p.get("is_active", True)
                                       and not state.get("is_hand_over", False)))
                seat.set_bet(p.get("current_bet", 0))
                seat.set_active(p.get("is_active", True))
                seat.set_eliminated(p.get("is_eliminated", False))
                is_current = (p["seat"] == state.get("current_seat") and
                              not state.get("is_hand_over", False))
                seat.set_current(is_current)

                # Animate stack change
                if old_stack != seat._stack:
                    self._animation_manager.animate_stack_update(
                        seat_idx, old_stack, seat._stack
                    )

                # Update position label from game state
                pos = p.get("position", "")
                if pos:
                    seat._pos_badge.setText(pos)
                # Show hero's cards
                if p.get("is_human") and p.get("hand") and not self._client._dealing_cards:
                    c1, c2 = p["hand"]
                    seat.set_cards(c1, c2, face_up=True)


def main():
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
