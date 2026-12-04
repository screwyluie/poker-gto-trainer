"""Styling enhancements for poker table components.

Provides improved visual styling with gradients, shadows, and polished UI elements.
"""
from PyQt6.QtGui import QColor, QLinearGradient, QBrush, QPainterPath
from PyQt6.QtCore import Qt, QPointF


def get_table_gradient_color(width: int, height: int) -> QLinearGradient:
    """Create a realistic poker table felt gradient.

    Args:
        width: Table width in pixels
        height: Table height in pixels

    Returns:
        QLinearGradient for the table surface
    """
    gradient = QLinearGradient(0, 0, 0, height)
    gradient.setColorAt(0.0, QColor("#1a6b3c"))   # Top: deeper green
    gradient.setColorAt(0.3, QColor("#1e8449"))   # Upper mid: bright green
    gradient.setColorAt(0.5, QColor("#27ae60"))   # Center: brightest green
    gradient.setColorAt(0.7, QColor("#1e8449"))   # Lower mid: bright green
    gradient.setColorAt(1.0, QColor("#1a6b3c"))   # Bottom: deeper green
    return gradient


def get_card_shadow_color() -> QColor:
    """Get card shadow color."""
    return QColor("#00000040")  # Semi-transparent black


def get_seat_border_color(is_hero: bool, is_active: bool,
                       is_current: bool) -> tuple[str, int]:
    """Get seat border color and width based on state.

    Args:
        is_hero: Whether this is the player's seat
        is_active: Whether the player is still in the hand
        is_current: Whether it's this player's turn

    Returns:
        (color_hex, width_px) tuple
    """
    if is_current:
        return ("#f1c40f", 3)  # Gold/yellow for current turn
    elif is_hero:
        return ("#3498db", 2)  # Blue for hero
    elif is_active:
        return ("#2ecc71", 1)  # Green for active
    else:
        return ("#95a5a6", 1)  # Gray for inactive


def get_seat_background_color(is_hero: bool, is_active: bool,
                           is_current: bool) -> str:
    """Get seat background color based on state."""
    if is_current:
        return "#34495e"  # Slightly darker blue-gray
    elif is_hero:
        return "#1a3a4a"  # Dark green-blue
    elif is_active:
        return("#2c3e50")  # Blue-gray
    else:
        return("#1a1a2e")  # Very dark


def get_chip_color(amount: int) -> str:
    """Get color for chip stack display based on amount.

    Args:
        amount: Chip amount in dollars

    Returns:
        Color hex string
    """
    if amount >= 500:
        return "#e74c3c"  # Red for large amounts
    elif amount >= 100:
        return "#f39c12"  # Orange for medium amounts
    elif amount >= 20:
        return "#f1c40f"  # Yellow for small amounts
    else:
        return "#2ecc71"  # Green for tiny amounts


def get_action_color(action_type: str) -> str:
    """Get color for action text display.

    Args:
        action_type: Action type string (fold, check, call, raise, bet, all-in)

    Returns:
        Color hex string
    """
    color_map = {
        "fold": "#e74c3c",     # Red
        "check": "#95a5a6",    # Gray
        "call": "#2ecc71",      # Green
        "raise": "#f39c12",    # Orange
        "bet": "#e67e22",      # Orange-yellow
        "all-in": "#9b59b6",   # Purple
    }
    return color_map.get(action_type.lower(), "#ffffff")


def get_pot_style(pot_size: int) -> str:
    """Get style sheet for pot display based on size.

    Args:
        pot_size: Current pot size

    Returns:
        CSS style string
    """
    if pot_size >= 200:
        color = "#e74c3c"  # Red for large pots
        size = "18px"
    elif pot_size >= 50:
        color = "#f39c12"  # Orange for medium pots
        size = "16px"
    else:
        color = "#f1c40f"  # Yellow for small pots
        size = "14px"

    return f"color: {color}; font-size: {size}; font-weight: bold;"


def get_button_style(button_type: str) -> str:
    """Get style sheet for action buttons.

    Args:
        button_type: 'fold', 'check', 'call', 'raise', 'all-in'

    Returns:
        CSS style string
    """
    base_style = """
        QPushButton {{
            border: none;
            border-radius: 4px;
            padding: 8px 16px;
            font-weight: bold;
            font-size: 12px;
        }}
        QPushButton:hover {{
            filter: brightness(1.1);
        }}
        QPushButton:pressed {{
            filter: brightness(0.9);
        }}
        QPushButton:disabled {{
            background-color: #34495e;
            color: #7f8c8d;
        }}
    """

    color_map = {
        "fold": """
            background-color: #e74c3c;
            color: white;
        """,
        "check": """
            background-color: #95a5a6;
            color: white;
        """,
        "call": """
            background-color: #2ecc71;
            color: white;
        """,
        "raise": """
            background-color: #f39c12;
            color: white;
        """,
        "all-in": """
            background-color: #9b59b6;
            color: white;
        """,
    }

    button_style = color_map.get(button_type, color_map["check"])
    return base_style.replace("QPushButton {", f"QPushButton {{{button_style}")


def create_shadow_effect() -> str:
    """Create a drop shadow effect CSS string.

    Qt stylesheets don't support box-shadow (it only prints 'Unknown property'); use QGraphicsDropShadowEffect for real shadows.
    """
    return ""


def get_card_highlight_color() -> QColor:
    """Get color for card highlight effect."""
    return QColor("#f1c40f80")  # Semi-transparent yellow/gold