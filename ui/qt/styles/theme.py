"""Unified design system for the poker UI.

Provides consistent design tokens (colors, typography, spacing, shadows)
across all UI components.
"""
from dataclasses import dataclass
from typing import Tuple
from PyQt6.QtGui import QColor, QLinearGradient, QBrush, QPen
from PyQt6.QtCore import Qt, QPointF


@dataclass
class ColorTokens:
    """Color palette for the poker UI."""
    # Backgrounds
    bg_primary: str = "#0f172a"      # Deep blue-gray
    bg_secondary: str = "#1e293b"    # Lighter blue-gray
    bg_surface: str = "#334155"      # Surface color

    # Table
    table_rim: str = "#3e2723"       # Dark wood
    table_felt_dark: str = "#14532d" # Dark green
    table_felt_light: str = "#166534" # Light green
    table_line: str = "#22c55e"      # Bright green line

    # Cards
    card_face: str = "#f8fafc"       # Off-white
    card_back: str = "#1e40af"       # Royal blue
    card_back_pattern: str = "#3b82f6" # Lighter blue

    # Suits
    suit_red: str = "#ef4444"        # Hearts/Diamonds
    suit_black: str = "#0f172a"      # Spades/Clubs

    # Actions
    action_fold: str = "#ef4444"     # Red
    action_check: str = "#64748b"    # Slate
    action_call: str = "#10b981"     # Emerald
    action_raise: str = "#f59e0b"    # Amber
    action_bet: str = "#f97316"      # Orange
    action_allin: str = "#a855f7"    # Purple

    # Status
    status_hero: str = "#3b82f6"     # Blue
    status_current: str = "#fbbf24"  # Gold
    status_active: str = "#10b981"   # Green
    status_inactive: str = "#94a3b8" # Gray
    status_allin: str = "#dc2626"    # Red

    # Chips
    chip_5: str = "#10b981"          # Green
    chip_10: str = "#3b82f6"         # Blue
    chip_25: str = "#ef4444"         # Red
    chip_100: str = "#fbbf24"        # Gold
    chip_500: str = "#8b5cf6"        # Purple

    # Gradients
    gradient_start: str = "#1e293b"
    gradient_end: str = "#0f172a"

    # Effects
    glow_hero: str = "#3b82f680"     # Semi-transparent blue
    glow_current: str = "#fbbf2480"  # Semi-transparent gold
    shadow_light: str = "#ffffff10"  # Light shadow
    shadow_dark: str = "#00000040"   # Dark shadow


@dataclass
class TypographyTokens:
    """Typography tokens for consistent text styling."""
    font_family: str = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"

    # Font sizes
    size_xs: int = 10
    size_sm: int = 12
    size_md: int = 14
    size_lg: int = 16
    size_xl: int = 18
    size_2xl: int = 24
    size_3xl: int = 32

    # Font weights
    weight_normal: int = 400
    weight_medium: int = 500
    weight_semibold: int = 600
    weight_bold: int = 700

    # Line heights
    leading_tight: float = 1.25
    leading_normal: float = 1.5
    leading_relaxed: float = 1.75


@dataclass
class SpacingTokens:
    """Spacing tokens for consistent layout."""
    xs: int = 4
    sm: int = 8
    md: int = 12
    lg: int = 16
    xl: int = 20
    xxl: int = 24
    xxxl: int = 32


@dataclass
class ShadowTokens:
    """Shadow tokens for depth effects."""
    # Format: (offset_x, offset_y, blur_radius, color)
    sm: Tuple[int, int, int, str] = (1, 1, 2, "rgba(0,0,0,0.2)")
    md: Tuple[int, int, int, str] = (2, 2, 4, "rgba(0,0,0,0.3)")
    lg: Tuple[int, int, int, str] = (4, 4, 8, "rgba(0,0,0,0.4)")
    xl: Tuple[int, int, int, str] = (8, 8, 16, "rgba(0,0,0,0.5)")

    # Glow effects
    glow_hero: Tuple[int, int, int, str] = (0, 0, 20, "rgba(59,130,246,0.5)")
    glow_current: Tuple[int, int, int, str] = (0, 0, 20, "rgba(251,191,36,0.5)")


@dataclass
class BorderTokens:
    """Border radius tokens."""
    radius_sm: int = 4
    radius_md: int = 8
    radius_lg: int = 12
    radius_xl: int = 16
    radius_full: int = 9999

    # Card radius
    card_radius: int = 6

    # Chip radius
    chip_radius: int = 9999  # Full circle


class Theme:
    """Unified theme providing all design tokens."""

    def __init__(self):
        self.colors = ColorTokens()
        self.typography = TypographyTokens()
        self.spacing = SpacingTokens()
        self.shadow = ShadowTokens()
        self.border = BorderTokens()

    # --- Convenience methods ---

    def get_color(self, name: str) -> str:
        """Get a color by name."""
        return getattr(self.colors, name, "#ffffff")

    def get_font_size(self, size: str) -> int:
        """Get font size by name."""
        return getattr(self.typography, f"size_{size}", 14)

    def get_spacing(self, size: str) -> int:
        """Get spacing by name."""
        return getattr(self.spacing, size, 8)

    def get_border_radius(self, size: str = "md") -> int:
        """Get border radius by name."""
        return getattr(self.border, f"radius_{size}", 8)

    # --- Gradient creators ---

    def create_table_gradient(self, width: int, height: int) -> QLinearGradient:
        """Create the table felt gradient."""
        gradient = QLinearGradient(0, 0, 0, height)
        gradient.setColorAt(0.0, QColor(self.colors.table_felt_dark))
        gradient.setColorAt(0.3, QColor(self.colors.table_felt_light))
        gradient.setColorAt(0.5, QColor("#22c55e"))
        gradient.setColorAt(0.7, QColor(self.colors.table_felt_light))
        gradient.setColorAt(1.0, QColor(self.colors.table_felt_dark))
        return gradient

    def create_card_gradient(self, is_face_up: bool = True) -> QLinearGradient:
        """Create card gradient."""
        if is_face_up:
            gradient = QLinearGradient(0, 0, 50, 72)
            gradient.setColorAt(0.0, QColor("#ffffff"))
            gradient.setColorAt(1.0, QColor("#f1f5f9"))
            return gradient
        else:
            gradient = QLinearGradient(0, 0, 50, 72)
            gradient.setColorAt(0.0, QColor(self.colors.card_back))
            gradient.setColorAt(0.5, QColor(self.colors.card_back_pattern))
            gradient.setColorAt(1.0, QColor(self.colors.card_back))
            return gradient

    def create_chip_gradient(self, amount: int) -> QLinearGradient:
        """Create chip gradient based on amount."""
        base_color = self._get_chip_color(amount)

        gradient = QLinearGradient(0, 0, 30, 30)
        # Create a subtle 3D effect
        gradient.setColorAt(0.0, QColor(base_color).lighter(120))
        gradient.setColorAt(0.3, QColor(base_color))
        gradient.setColorAt(0.7, QColor(base_color))
        gradient.setColorAt(1.0, QColor(base_color).darker(110))
        return gradient

    def _get_chip_color(self, amount: int) -> str:
        """Get chip color based on amount."""
        if amount >= 500:
            return self.colors.chip_500
        elif amount >= 100:
            return self.colors.chip_100
        elif amount >= 25:
            return self.colors.chip_25
        elif amount >= 10:
            return self.colors.chip_10
        else:
            return self.colors.chip_5

    # --- Shadow creators ---

    def get_shadow_css(self, size: str = "md") -> str:
        """Get CSS shadow string.

        Qt stylesheets don't support box-shadow (it only prints 'Unknown property'); use QGraphicsDropShadowEffect for real shadows.
        """
        return ""

    def get_glow_css(self, type_: str = "hero") -> str:
        """Get CSS glow string.

        Qt stylesheets don't support box-shadow (it only prints 'Unknown property'); use QGraphicsDropShadowEffect for real shadows.
        """
        return ""

    # --- Border styles ---

    def get_seat_border_style(self, is_hero: bool, is_current: bool,
                              is_active: bool) -> Tuple[str, int, bool]:
        """Get seat border style (color, width, glow)."""
        if is_current:
            return self.colors.status_current, 3, True
        elif is_hero:
            return self.colors.status_hero, 2, False
        elif is_active:
            return self.colors.status_active, 1, False
        else:
            return self.colors.status_inactive, 1, False

    def get_seat_background(self, is_hero: bool, is_current: bool) -> str:
        """Get seat background color."""
        if is_current:
            return self.colors.bg_surface
        elif is_hero:
            return self.colors.bg_secondary
        else:
            return self.colors.bg_primary

    # --- Action colors ---

    def get_action_color(self, action: str) -> str:
        """Get color for an action type."""
        action_lower = action.lower()
        if action_lower == "fold":
            return self.colors.action_fold
        elif action_lower == "check":
            return self.colors.action_check
        elif action_lower == "call":
            return self.colors.action_call
        elif action_lower == "raise":
            return self.colors.action_raise
        elif action_lower == "bet":
            return self.colors.action_bet
        elif action_lower == "all_in" or action_lower == "all-in":
            return self.colors.action_allin
        return "#ffffff"

    # --- Pot styling ---

    def get_pot_style(self, pot_size: int) -> str:
        """Get CSS style for pot display."""
        if pot_size >= 500:
            color = self.colors.action_allin
            size = self.typography.size_2xl
        elif pot_size >= 200:
            color = self.colors.action_fold
            size = self.typography.size_xl
        elif pot_size >= 50:
            color = self.colors.action_raise
            size = self.typography.size_lg
        else:
            color = self.colors.status_current
            size = self.typography.size_md

        return f"color: {color}; font-size: {size}px; font-weight: {self.typography.weight_bold};"


# Global theme instance
theme = Theme()
