"""Regression tests for waiting until a dragged piece/screen animation settles."""
import unittest
import numpy as np

from screen_stability import ImageMotionGate, MouseDragGuard
from unittest.mock import patch
import time


class ImageMotionGateTests(unittest.TestCase):
    def test_first_frame_is_accepted(self):
        gate = ImageMotionGate(threshold=1.5)
        frame = np.zeros((160, 160, 3), dtype=np.uint8)
        self.assertTrue(gate.observe(frame))

    def test_large_piece_motion_is_deferred_then_stable_frame_accepted(self):
        gate = ImageMotionGate(threshold=1.5)
        frame_a = np.zeros((160, 160, 3), dtype=np.uint8)
        frame_b = frame_a.copy()
        frame_b[35:125, 45:115] = 220
        self.assertTrue(gate.observe(frame_a))
        self.assertFalse(gate.observe(frame_b))
        self.assertTrue(gate.observe(frame_b))
        self.assertIsNotNone(gate.last_difference)

    def test_invalid_frame_resets_gate(self):
        gate = ImageMotionGate()
        frame = np.zeros((80, 80, 3), dtype=np.uint8)
        gate.observe(frame)
        self.assertFalse(gate.observe(None))
        self.assertIsNone(gate.previous)
        self.assertTrue(gate.observe(frame))

    def test_small_cursor_highlight_does_not_trigger_large_motion(self):
        gate = ImageMotionGate(threshold=1.5)
        frame_a = np.zeros((160, 160, 3), dtype=np.uint8)
        frame_b = frame_a.copy()
        frame_b[10:13, 10:13] = 255
        gate.observe(frame_a)
        self.assertTrue(gate.observe(frame_b))

    def test_localized_piece_motion_is_detected_even_if_mean_is_low(self):
        gate = ImageMotionGate(threshold=1.5)
        frame_a = np.zeros((160, 160, 3), dtype=np.uint8)
        frame_b = frame_a.copy()
        frame_b[55:105, 55:105] = 255
        gate.observe(frame_a)
        self.assertFalse(gate.observe(frame_b))

    def test_mouse_drag_guard_waits_after_button_release(self):
        guard = MouseDragGuard(release_guard_ms=100)
        with patch("screen_stability.primary_mouse_button_down", side_effect=[True, False]):
            guard.poll()
            self.assertTrue(guard.should_suppress())
            guard.poll()
            self.assertTrue(guard.should_suppress())
        time.sleep(0.12)
        self.assertFalse(guard.should_suppress())


if __name__ == "__main__":
    unittest.main()
