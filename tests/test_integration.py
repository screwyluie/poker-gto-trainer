"""Integration tests for complete Poker GTO Trainer system.

Tests all features together including UI, database, analytics, and game flow.
"""
import pytest
import sqlite3
from pathlib import Path
import tempfile
import os

# Test paths
@pytest.fixture(scope="session")
def temp_db_path():
    """Provide a temporary database for testing."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".db", delete=False) as f:
        yield f.name

@pytest.fixture
def initialized_db(temp_db_path):
    """Initialize database with tables."""
    from database.models import init_db, get_connection

    conn = get_connection(temp_db_path)
    init_db(conn)
    conn.close()
    yield temp_db_path

@pytest.fixture
def clean_db(temp_db_path):
    """Clean up test database after tests."""
    yield
    if os.path.exists(temp_db_path):
        os.unlink(temp_db_path)


class TestDatabaseIntegration:
    """Test database integration with game flow."""

    def test_database_creation(self, temp_db_path):
        """Test database tables are created correctly."""
        from database.models import init_db, get_connection

        conn = get_connection(temp_db_path)
        init_db(conn)  # Initialize tables
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()

        table_names = [t[0] for t in tables]
        assert "hand_record" in table_names
        assert "decision_record" in table_names
        assert "game_snapshot" in table_names
        assert "player_stats" in table_names

        conn.close()

    def test_hand_record(self, temp_db_path):
        """Test hand records can be inserted and queried."""
        from database.models import get_connection, insert_hand, query_hands

        conn = get_connection(temp_db_path)
        hand_id = insert_hand(
            conn,
            hand_number=1,
            num_players=6,
            stack_depth="100bb",
            winner="Hero",
            pot_size=1000,
            hero_stack_change=500,
        )

        assert hand_id > 0

        hands = query_hands(conn, limit=10)
        assert len(hands) == 1
        assert hands[0]["winner"] == "Hero"
        assert hands[0]["pot_size"] == 1000

        conn.close()

    def test_decision_record(self, temp_db_path):
        """Test decision records can be inserted."""
        from database.models import get_connection, insert_hand, insert_decision

        conn = get_connection(temp_db_path)
        hand_id = insert_hand(conn, hand_number=1, num_players=6, stack_depth="100bb")

        decision_id = insert_decision(
            conn,
            hand_id=hand_id,
            player_seat=0,
            position="BTN",
            street="preflop",
            action_taken="raise",
            action_amount=100,
            hand="AsKs",
            gto_strategy={"raise": 80, "call": 20},
            gto_ev=50.0,
            actual_ev=55.0,
            decision_source="solver",
        )

        assert decision_id > 0

        conn.close()


class TestAnalyticsIntegration:
    """Test analytics modules integration."""

    def test_ev_analyzer(self, initialized_db):
        """Test EV analyzer calculations."""
        from analytics.ev_analyzer import EVAnalyzer
        from database.models import get_connection, insert_hand, insert_decision

        conn = get_connection(initialized_db)
        hand_id = insert_hand(conn, hand_number=1, num_players=6, stack_depth="100bb")

        insert_decision(
            conn, hand_id=hand_id, player_seat=0, position="BTN",
            street="preflop", action_taken="raise", action_amount=100,
            hand="AsKs", gto_strategy={"raise": 80, "call": 20},
            gto_ev=50.0, actual_ev=55.0,
        )
        conn.close()

        analyzer = EVAnalyzer(initialized_db)  # Pass db path, not connection
        result = analyzer.calculate_decision_ev(decision_id=1)

        assert "actual_ev" in result
        assert "gto_ev" in result
        assert "ev_loss" in result

    def test_leak_detector(self, initialized_db):
        """Test leak detection functionality."""
        from analytics.leak_detector import LeakDetector
        from database.models import get_connection

        conn = get_connection(initialized_db)
        detector = LeakDetector(initialized_db)  # LeakDetector takes db_path
        leaks = detector.detect_all()

        assert "position_leaks" in leaks
        assert "hand_strength_leaks" in leaks
        assert "action_frequency_leaks" in leaks

        conn.close()

    def test_stats_calculator(self, initialized_db):
        """Test statistics calculation."""
        from analytics.stats_calculator import StatsCalculator

        calc = StatsCalculator(initialized_db)  # StatsCalculator takes db_path
        stats = calc.calculate_all_stats()

        assert "vpip_pfr" in stats
        assert "af" in stats
        assert "win_rate" in stats

    def test_report_generator(self, initialized_db):
        """Test report generation."""
        from analytics.report_generator import ReportGenerator

        with tempfile.TemporaryDirectory() as tmpdir:
            report_path = os.path.join(tmpdir, "report.txt")

            generator = ReportGenerator(initialized_db)  # Pass db path
            generator.export_to_text(report_path)

            assert os.path.exists(report_path)

            with open(report_path) as f:
                content = f.read()
                assert "Poker GTO Trainer" in content


class TestGameFlowIntegration:
    """Test complete game flow with all components."""

    def test_game_client_initialization(self):
        """Test game client can be initialized."""
        from ui.qt.client import GameClient

        client = GameClient(num_players=6, stack_bb=100)
        assert client is not None
        assert client._num_players == 6
        assert client._stack_bb == 100

    def test_game_client_new_game(self):
        """Test new game can be started."""
        from ui.qt.client import GameClient

        client = GameClient(num_players=6, stack_bb=100)
        client.new_game()

        assert client._table is not None
        assert client._table.state is not None
        assert len(client._table.state.players) == 6

    def test_strategy_loading(self):
        """Test strategy data can be loaded."""
        from strategy.loader import StrategyLoader

        loader = StrategyLoader.get_shared()
        loader.warmup(num_players=6, stack_depth="100bb")

        assert loader.cache is not None


class TestUIComponents:
    """Test UI components work correctly."""

    @pytest.fixture(autouse=True, scope="class")
    def _qapp(self):
        # Qt widgets can't be created before a QApplication exists (Qt aborts)
        from PyQt6.QtWidgets import QApplication
        yield QApplication.instance() or QApplication([])

    def test_card_widget_imports(self):
        """Test card widget can be imported."""
        from ui.qt.components.card_widget import CardWidget

        widget = CardWidget()
        assert widget is not None
        assert widget.card_str is None
        assert widget.face_up is True

    def test_seat_widget_imports(self):
        """Test seat widget can be imported."""
        from ui.qt.components.seat_widget import SeatWidget

        widget = SeatWidget(seat=0)
        assert widget is not None
        assert widget.seat == 0

    def test_board_widget_imports(self):
        """Test board widget can be imported."""
        from ui.qt.components.board_widget import BoardWidget

        widget = BoardWidget()
        assert widget is not None


class TestSettings:
    """Test settings management."""

    def test_load_settings(self):
        """Test settings can be loaded."""
        from config.settings import load_settings

        settings = load_settings()
        assert settings is not None
        assert isinstance(settings, dict)

    def test_save_settings(self):
        """Test settings can be saved."""
        from config.settings import save_settings, load_settings

        test_settings = {"num_players": 9, "stack_bb": 250, "gto_hints_enabled": False}
        save_settings(test_settings)

        loaded = load_settings()
        assert loaded["num_players"] == 9
        assert loaded["stack_bb"] == 250
        assert loaded["gto_hints_enabled"] is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
