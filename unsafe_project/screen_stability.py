"""Screen-frame stability helpers used to ignore active piece dragging/animation."""
from __future__ import annotations

import cv2
import numpy as np


class ImageMotionGate:
    """Accept only frames that have settled relative to the previous capture.

    Comparison happens on a small grayscale image to keep the cost negligible.
    A moving chess piece changes many board pixels; clocks and cursor highlights
    tend to change only a small fraction and are suppressed by the mean metric.
    """

    def __init__(self, threshold: float = 1.5, width: int = 64, height: int = 64):
        if threshold <= 0:
            raise ValueError("threshold must be positive")
        self.threshold = float(threshold)
        self.width = max(16, int(width))
        self.height = max(16, int(height))
        self.previous: np.ndarray | None = None
        self.last_difference: float | None = None

    def observe(self, image_bgr: np.ndarray) -> bool:
        """Return True when the current frame is stable; first frame is accepted."""
        if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
            self.reset()
            self.last_difference = None
            return False
        if image_bgr.ndim == 3:
            gray = cv2.cvtColor(image_bgr[:, :, :3], cv2.COLOR_BGR2GRAY)
        elif image_bgr.ndim == 2:
            gray = image_bgr
        else:
            self.reset()
            return False
        small = cv2.resize(gray, (self.width, self.height), interpolation=cv2.INTER_AREA)
        current = small.astype(np.int16)
        if self.previous is None or self.previous.shape != current.shape:
            self.previous = current
            self.last_difference = None
            return True
        delta = np.abs(current - self.previous)
        difference = float(np.mean(delta))
        # A piece can move across a relatively small part of the board and
        # still produce a low global mean. Track the changed-pixel ratio too;
        # cursor highlights remain much smaller than a piece-sized change.
        changed_ratio = float(np.mean(delta >= 18))
        self.previous = current
        self.last_difference = difference
        return difference <= self.threshold and changed_ratio <= 0.025

    def reset(self) -> None:
        self.previous = None
        self.last_difference = None


def primary_mouse_button_down() -> bool:
    """Best-effort Windows left-button state; False on unsupported platforms."""
    try:
        import ctypes
        state = ctypes.windll.user32.GetAsyncKeyState(0x01)
        return bool(state & 0x8000)
    except Exception:
        return False


class MouseDragGuard:
    """Poll mouse state frequently and suppress captures briefly after a drag.

    The board scanner may run every 180-250 ms, which can miss a short press.
    A lightweight 20 ms Qt timer polls this guard independently.
    """

    def __init__(self, release_guard_ms: int = 220):
        import time
        self._time = time
        self.release_guard = max(80, int(release_guard_ms)) / 1000.0
        self.pressed = False
        self.suppress_until = 0.0

    def poll(self) -> None:
        now = self._time.monotonic()
        down = primary_mouse_button_down()
        if down:
            self.pressed = True
            self.suppress_until = now + self.release_guard
        elif self.pressed:
            self.pressed = False
            self.suppress_until = now + self.release_guard

    def should_suppress(self) -> bool:
        return self.pressed or self._time.monotonic() < self.suppress_until

    def reset(self) -> None:
        self.pressed = False
        self.suppress_until = 0.0
