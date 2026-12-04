"""Animation library for the poker UI.

Provides reusable animations for:
- Card dealing
- Card flipping
- Chip movement
- Fold effects
- Win celebrations
- UI transitions
"""
from dataclasses import dataclass
from typing import Callable, Optional, List
from PyQt6.QtCore import (QPropertyAnimation, QTimer, QEasingCurve, QPointF,
                         QVariantAnimation, QParallelAnimationGroup, QSequentialAnimationGroup)
from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import QPainter, QColor, QBrush, QPen

from ui.qt.styles.theme import theme


@dataclass
class AnimationConfig:
    """Configuration for animations."""
    duration: int = 400
    easing_curve: QEasingCurve.Type = QEasingCurve.Type.OutCubic
    delay: int = 0


class CardAnimations:
    """Card-specific animations."""

    @staticmethod
    def deal(card_widget: 'CardWidget', start_pos: QPointF, end_pos: QPointF,
             callback: Optional[Callable] = None, config: Optional[AnimationConfig] = None):
        """Animate card being dealt from deck to position.

        Args:
            card_widget: The card widget to animate
            start_pos: Starting position (deck position)
            end_pos: Final position
            callback: Function to call after animation completes
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig()

        # Position animation
        pos_anim = QVariantAnimation(card_widget)
        pos_anim.setDuration(config.duration)
        pos_anim.setStartValue(start_pos)
        pos_anim.setEndValue(end_pos)
        pos_anim.setEasingCurve(config.easing_curve)

        def update_pos(value: QPointF):
            card_widget.move(int(value.x()), int(value.y()))

        pos_anim.valueChanged.connect(update_pos)

        # Scale animation (card grows as it's dealt)
        from PyQt6.QtCore import pyqtProperty

        class ScaleWrapper(QWidget):
            def __init__(self, widget):
                super().__init__(widget.parent())
                self._widget = widget
                self._scale = 0.0

            @pyqtProperty(float)
            def scale(self):
                return self._scale

            @scale.setter
            def scale(self, value):
                self._scale = value
                self._widget._hover_scale = value
                self._widget.update()

        wrapper = ScaleWrapper(card_widget)
        scale_anim = QPropertyAnimation(wrapper, b"scale")
        scale_anim.setDuration(config.duration)
        scale_anim.setStartValue(0.3)
        scale_anim.setEndValue(1.0)
        scale_anim.setEasingCurve(QEasingCurve.Type.OutBack)

        # Rotation animation (slight rotation for realism)
        from PyQt6.QtCore import QPropertyAnimation as QPA
        class RotationWrapper(QWidget):
            def __init__(self, widget):
                super().__init__(widget.parent())
                self._widget = widget
                self._angle = 0.0

            @pyqtProperty(float)
            def angle(self):
                return self._angle

            @angle.setter
            def angle(self, value):
                self._angle = value
                # We'll apply rotation in the widget's paint method

        # Run animations in parallel
        group = QParallelAnimationGroup()
        group.addAnimation(pos_anim)
        group.addAnimation(scale_anim)

        if config.delay > 0:
            QTimer.singleShot(config.delay, group.start)
        else:
            group.start()

        if callback:
            group.finished.connect(callback)

    @staticmethod
    def flip(card_widget: 'CardWidget', callback: Optional[Callable] = None,
             config: Optional[AnimationConfig] = None):
        """Flip card from face up to face down or vice versa.

        Args:
            card_widget: The card widget to flip
            callback: Function to call after flip completes
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig()

        anim = QPropertyAnimation(card_widget, b"flip_scale")
        anim.setDuration(config.duration)
        anim.setStartValue(1.0)
        anim.setKeyValueAt(0.5, 0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

        # Flip face at midpoint
        QTimer.singleShot(config.duration // 2,
                        lambda: setattr(card_widget, 'face_up', not card_widget.face_up))

        if config.delay > 0:
            QTimer.singleShot(config.delay, anim.start)
        else:
            anim.start()

        if callback:
            anim.finished.connect(callback)

    @staticmethod
    def reveal(card_widget: 'CardWidget', callback: Optional[Callable] = None,
               config: Optional[AnimationConfig] = None):
        """Reveal card (flip from face down to face up).

        Args:
            card_widget: The card widget to reveal
            callback: Function to call after reveal
            config: Animation configuration
        """
        if not card_widget.face_up:
            CardAnimations.flip(card_widget, callback, config)
        elif callback:
            callback()

    @staticmethod
    def collect(card_widget: 'CardWidget', to_pos: QPointF,
                callback: Optional[Callable] = None, config: Optional[AnimationConfig] = None):
        """Animate card being collected (e.g., to pot).

        Args:
            card_widget: The card widget to collect
            to_pos: Position to collect to
            callback: Function to call after collection
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=300)

        pos_anim = QVariantAnimation(card_widget)
        pos_anim.setDuration(config.duration)
        pos_anim.setStartValue(QPointF(card_widget.x(), card_widget.y()))
        pos_anim.setEndValue(to_pos)
        pos_anim.setEasingCurve(QEasingCurve.Type.InCubic)

        def update_pos(value: QPointF):
            card_widget.move(int(value.x()), int(value.y()))

        pos_anim.valueChanged.connect(update_pos)

        # Scale down as it moves to pot
        from PyQt6.QtCore import pyqtProperty

        class ScaleWrapper(QWidget):
            def __init__(self, widget):
                super().__init__(widget.parent())
                self._widget = widget
                self._scale = 1.0

            @pyqtProperty(float)
            def scale(self):
                return self._scale

            @scale.setter
            def scale(self, value):
                self._scale = value
                self._widget._hover_scale = value
                self._widget.update()

        wrapper = ScaleWrapper(card_widget)
        scale_anim = QPropertyAnimation(wrapper, b"scale")
        scale_anim.setDuration(config.duration)
        scale_anim.setStartValue(1.0)
        scale_anim.setEndValue(0.5)
        scale_anim.setEasingCurve(QEasingCurve.Type.InCubic)

        group = QParallelAnimationGroup()
        group.addAnimation(pos_anim)
        group.addAnimation(scale_anim)

        if config.delay > 0:
            QTimer.singleShot(config.delay, group.start)
        else:
            group.start()

        if callback:
            group.finished.connect(callback)


class ChipAnimations:
    """Chip-specific animations."""

    @staticmethod
    def move(chip_widget: 'QWidget', start_pos: QPointF, end_pos: QPointF,
             callback: Optional[Callable] = None, config: Optional[AnimationConfig] = None):
        """Animate chip moving from one position to another.

        Args:
            chip_widget: The chip widget to animate
            start_pos: Starting position
            end_pos: Final position
            callback: Function to call after animation
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=500, easing_curve=QEasingCurve.Type.OutBounce)

        # Create a floating chip widget for animation
        from ui.qt.components.chip_widget import create_floating_chip
        float_chip = create_floating_chip(chip_widget.parent())
        float_chip.move(int(start_pos.x()), int(start_pos.y()))
        float_chip.show()

        # Position animation with bounce
        pos_anim = QVariantAnimation(float_chip)
        pos_anim.setDuration(config.duration)
        pos_anim.setStartValue(start_pos)
        pos_anim.setEndValue(end_pos)
        pos_anim.setEasingCurve(config.easing_curve)

        def update_pos(value: QPointF):
            float_chip.move(int(value.x()), int(value.y()))

        pos_anim.valueChanged.connect(update_pos)

        def finish():
            float_chip.deleteLater()
            if callback:
                callback()

        pos_anim.finished.connect(finish)

        if config.delay > 0:
            QTimer.singleShot(config.delay, pos_anim.start)
        else:
            pos_anim.start()

    @staticmethod
    def stack(chip_widget: 'QWidget', chips: List['QWidget'],
              callback: Optional[Callable] = None, config: Optional[AnimationConfig] = None):
        """Animate chips stacking together.

        Args:
            chip_widget: Target widget for stack
            chips: List of chip widgets to stack
            callback: Function to call after stacking
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=300)

        group = QParallelAnimationGroup()

        for i, chip in enumerate(chips):
            # Stagger animations slightly
            anim = QVariantAnimation(chip)
            anim.setDuration(config.duration)
            anim.setStartValue(QPointF(chip.x(), chip.y()))
            anim.setEndValue(QPointF(chip_widget.x(), chip_widget.y() - i * 4))
            anim.setEasingCurve(config.easing_curve)

            def update_pos(value: QPointF, c=chip):
                c.move(int(value.x()), int(value.y()))

            anim.valueChanged.connect(update_pos)
            group.addAnimation(anim)

        if callback:
            group.finished.connect(callback)

        group.start()

    @staticmethod
    def distribute(chip_widget: 'QWidget', to_positions: List[QPointF],
                  callback: Optional[Callable] = None, config: Optional[AnimationConfig] = None):
        """Animate chips being distributed to multiple positions.

        Args:
            chip_widget: Source widget
            to_positions: List of destination positions
            callback: Function to call after distribution
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=400)

        group = QParallelAnimationGroup()

        for i, end_pos in enumerate(to_positions):
            # Create a chip for each destination
            from ui.qt.components.chip_widget import create_floating_chip
            float_chip = create_floating_chip(chip_widget.parent())
            float_chip.move(int(chip_widget.x()), int(chip_widget.y()))
            float_chip.show()

            anim = QVariantAnimation(float_chip)
            anim.setDuration(config.duration)
            anim.setStartValue(QPointF(chip_widget.x(), chip_widget.y()))
            anim.setEndValue(end_pos)
            anim.setEasingCurve(config.easing_curve)

            def update_pos(value: QPointF, c=float_chip):
                c.move(int(value.x()), int(value.y()))

            def finish_chip(c=float_chip):
                c.deleteLater()

            anim.valueChanged.connect(update_pos)
            anim.finished.connect(finish_chip)
            group.addAnimation(anim)

        if callback:
            group.finished.connect(callback)

        group.start()


class UIAnimations:
    """General UI animations."""

    @staticmethod
    def fade_in(widget: QWidget, callback: Optional[Callable] = None,
                config: Optional[AnimationConfig] = None):
        """Fade in a widget.

        Args:
            widget: Widget to fade in
            callback: Function to call after fade
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=300)

        widget.setWindowOpacity(0.0)
        widget.show()

        anim = QVariantAnimation(widget)
        anim.setDuration(config.duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def update_opacity(value):
            widget.setWindowOpacity(value)

        anim.valueChanged.connect(update_opacity)

        if callback:
            anim.finished.connect(callback)

        if config.delay > 0:
            QTimer.singleShot(config.delay, anim.start)
        else:
            anim.start()

    @staticmethod
    def fade_out(widget: QWidget, callback: Optional[Callable] = None,
                 config: Optional[AnimationConfig] = None):
        """Fade out a widget.

        Args:
            widget: Widget to fade out
            callback: Function to call after fade
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=300)

        anim = QVariantAnimation(widget)
        anim.setDuration(config.duration)
        anim.setStartValue(widget.windowOpacity())
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)

        def update_opacity(value):
            widget.setWindowOpacity(value)

        anim.valueChanged.connect(update_opacity)

        def finish():
            widget.hide()
            widget.setWindowOpacity(1.0)  # Reset for next use
            if callback:
                callback()

        anim.finished.connect(finish)

        if config.delay > 0:
            QTimer.singleShot(config.delay, anim.start)
        else:
            anim.start()

    @staticmethod
    def slide_in(widget: QWidget, direction: str = "left",
                callback: Optional[Callable] = None, config: Optional[AnimationConfig] = None):
        """Slide widget in from a direction.

        Args:
            widget: Widget to slide in
            direction: 'left', 'right', 'top', or 'bottom'
            callback: Function to call after slide
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=400)

        parent = widget.parent()
        if parent:
            parent_w, parent_h = parent.width(), parent.height()
        else:
            parent_w, parent_h = 800, 600

        # Determine start position
        if direction == "left":
            start_pos = QPointF(-widget.width(), widget.y())
        elif direction == "right":
            start_pos = QPointF(parent_w, widget.y())
        elif direction == "top":
            start_pos = QPointF(widget.x(), -widget.height())
        else:  # bottom
            start_pos = QPointF(widget.x(), parent_h)

        widget.move(int(start_pos.x()), int(start_pos.y()))
        widget.show()

        anim = QVariantAnimation(widget)
        anim.setDuration(config.duration)
        anim.setStartValue(start_pos)
        anim.setEndValue(QPointF(widget.x(), widget.y()))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def update_pos(value: QPointF):
            widget.move(int(value.x()), int(value.y()))

        anim.valueChanged.connect(update_pos)

        if callback:
            anim.finished.connect(callback)

        if config.delay > 0:
            QTimer.singleShot(config.delay, anim.start)
        else:
            anim.start()

    @staticmethod
    def pulse(widget: 'SeatWidget', callback: Optional[Callable] = None,
              config: Optional[AnimationConfig] = None):
        """Create a pulsing glow effect on a widget.

        Args:
            widget: Widget to pulse
            callback: Function to call after pulse
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=1000, easing_curve=QEasingCurve.Type.InOutSine)

        # Use a property for glow intensity
        class GlowWrapper(QWidget):
            def __init__(self, target):
                super().__init__(target.parent())
                self._target = target
                self._intensity = 0.0

            @pyqtProperty(float)
            def intensity(self):
                return self._intensity

            @intensity.setter
            def intensity(self, value):
                self._intensity = value
                # Update widget style based on intensity
                alpha = int(value * 255)
                glow_color = f"rgba(251, 191, 36, {alpha})"
                self._target.setStyleSheet(
                    f"SeatWidget {{ border: 2px solid {glow_color}; }}"
                )

        wrapper = GlowWrapper(widget)
        anim = QPropertyAnimation(wrapper, b"intensity")
        anim.setDuration(config.duration)
        anim.setStartValue(0.0)
        anim.setKeyValueAt(0.5, 1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(config.easing_curve)

        if config.delay > 0:
            QTimer.singleShot(config.delay, anim.start)
        else:
            anim.start()

        if callback:
            anim.finished.connect(callback)


class FoldAnimation:
    """Animation for player folding."""

    @staticmethod
    def fold_card(card_widget: 'CardWidget', direction: str = "right",
                  callback: Optional[Callable] = None, config: Optional[AnimationConfig] = None):
        """Animate card being folded (slides away and fades).

        Args:
            card_widget: Card to fold
            direction: Direction to slide
            callback: Function to call after fold
            config: Animation configuration
        """
        if config is None:
            config = AnimationConfig(duration=400, easing_curve=QEasingCurve.Type.InCubic)

        start_pos = QPointF(card_widget.x(), card_widget.y())

        # Determine end position
        if direction == "right":
            end_pos = QPointF(start_pos.x() + 200, start_pos.y())
        elif direction == "left":
            end_pos = QPointF(start_pos.x() - 200, start_pos.y())
        elif direction == "top":
            end_pos = QPointF(start_pos.x(), start_pos.y() - 200)
        else:  # bottom
            end_pos = QPointF(start_pos.x(), start_pos.y() + 200)

        # Position animation
        pos_anim = QVariantAnimation(card_widget)
        pos_anim.setDuration(config.duration)
        pos_anim.setStartValue(start_pos)
        pos_anim.setEndValue(end_pos)
        pos_anim.setEasingCurve(config.easing_curve)

        def update_pos(value: QPointF):
            card_widget.move(int(value.x()), int(value.y()))

        pos_anim.valueChanged.connect(update_pos)

        # Opacity animation
        opacity_anim = QVariantAnimation(card_widget)
        opacity_anim.setDuration(config.duration)
        opacity_anim.setStartValue(1.0)
        opacity_anim.setEndValue(0.0)

        def update_opacity(value):
            card_widget.setWindowOpacity(value)

        opacity_anim.valueChanged.connect(update_opacity)

        # Rotate animation
        class RotationWrapper(QWidget):
            def __init__(self, target):
                super().__init__(target.parent())
                self._target = target
                self._angle = 0.0

            @pyqtProperty(float)
            def angle(self):
                return self._angle

            @angle.setter
            def angle(self, value):
                self._angle = value
                # Apply rotation in paint event

        wrapper = RotationWrapper(card_widget)
        rotate_anim = QPropertyAnimation(wrapper, b"angle")
        rotate_anim.setDuration(config.duration)
        rotate_anim.setStartValue(0.0)
        rotate_anim.setEndValue(180.0)
        rotate_anim.setEasingCurve(config.easing_curve)

        # Run all animations
        group = QParallelAnimationGroup()
        group.addAnimation(pos_anim)
        group.addAnimation(opacity_anim)
        group.addAnimation(rotate_anim)

        def finish():
            card_widget.hide()
            card_widget.setWindowOpacity(1.0)  # Reset
            if callback:
                callback()

        group.finished.connect(finish)

        if config.delay > 0:
            QTimer.singleShot(config.delay, group.start)
        else:
            group.start()


class WinAnimation:
    """Animation for winning a pot."""

    @staticmethod
    def celebrate(widget: QWidget, text: str, callback: Optional[Callable] = None):
        """Show a celebration animation.

        Args:
            widget: Parent widget
            text: Celebration text
            callback: Function to call after animation
        """
        # Create overlay label
        from PyQt6.QtWidgets import QLabel
        label = QLabel(text, widget)
        label.setStyleSheet("""
            QLabel {
                background-color: rgba(0,0,0,0.8);
                color: #fbbf24;
                font-size: 32px;
                font-weight: bold;
                padding: 20px;
                border-radius: 10px;
                border: 2px solid #fbbf24;
            }
        """)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Center the label
        rect = widget.rect()
        label.setGeometry(rect.width() // 2 - 100, rect.height() // 2 - 50, 200, 100)

        # Fade in
        UIAnimations.fade_in(label)

        # Fade out after delay
        def finish():
            UIAnimations.fade_out(label, callback)

        QTimer.singleShot(2000, finish)
