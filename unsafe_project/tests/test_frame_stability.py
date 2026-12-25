"""Regression tests for capture jitter and arrow stability."""
import unittest

from frame_stability import FrameStabilizer


class FrameStabilityTests(unittest.TestCase):
    def test_one_frame_is_not_confirmed(self):
        tracker = FrameStabilizer(confirm_frames=2, window_size=3)
        self.assertEqual(tracker.observe("position-A"), "pending")
        self.assertEqual(tracker.hits, 1)

    def test_two_matching_frames_confirm(self):
        tracker = FrameStabilizer(confirm_frames=2, window_size=3)
        tracker.observe("position-A")
        self.assertEqual(tracker.observe("position-A"), "confirmed")

    def test_changed_position_requires_two_of_three_frames(self):
        tracker = FrameStabilizer(confirm_frames=2, window_size=3)
        tracker.observe("position-A")
        tracker.observe("position-A")
        self.assertEqual(tracker.observe("position-B"), "pending")
        self.assertEqual(tracker.observe("position-B"), "confirmed")

    def test_single_bad_frame_does_not_break_consensus(self):
        tracker = FrameStabilizer(confirm_frames=2, window_size=3)
        tracker.observe("position-A")
        tracker.observe("position-A")
        self.assertEqual(tracker.observe("wrong-one-frame"), "pending")
        self.assertEqual(tracker.observe("position-A"), "confirmed")

    def test_single_failed_frame_does_not_reset_position_history(self):
        tracker = FrameStabilizer(confirm_frames=2, window_size=3)
        tracker.observe("position-A")
        tracker.observe("position-A")
        self.assertEqual(tracker.observe(None), "transient")
        self.assertEqual(tracker.observe("position-A"), "confirmed")

    def test_single_failed_frame_is_transient(self):
        tracker = FrameStabilizer(confirm_frames=2, tolerated_misses=2)
        self.assertEqual(tracker.observe(None), "transient")

    def test_two_failed_frames_are_transient(self):
        tracker = FrameStabilizer(confirm_frames=2, tolerated_misses=2)
        self.assertEqual(tracker.observe(None), "transient")
        self.assertEqual(tracker.observe(None), "transient")

    def test_third_failed_frame_marks_position_lost(self):
        tracker = FrameStabilizer(confirm_frames=2, tolerated_misses=2)
        tracker.observe(None)
        tracker.observe(None)
        self.assertEqual(tracker.observe(None), "lost")

    def test_new_good_frame_resets_miss_count(self):
        tracker = FrameStabilizer(confirm_frames=2, tolerated_misses=2)
        tracker.observe(None)
        self.assertEqual(tracker.observe("position-A"), "pending")
        self.assertEqual(tracker.misses, 0)

    def test_hit_counter_is_bounded(self):
        tracker = FrameStabilizer(confirm_frames=2)
        for _ in range(1000):
            tracker.observe("position-A")
        self.assertLessEqual(tracker.hits, tracker.window_size)

    def test_two_of_three_matching_frames_form_a_consensus(self):
        tracker = FrameStabilizer(confirm_frames=2, window_size=3)
        tracker.observe("position-A")
        tracker.observe("position-B")
        self.assertEqual(tracker.observe("position-B"), "confirmed")

    def test_reset_clears_all_state(self):
        tracker = FrameStabilizer()
        tracker.observe("position-A")
        tracker.observe(None)
        tracker.reset()
        self.assertIsNone(tracker.candidate_key)
        self.assertEqual(tracker.hits, 0)
        self.assertEqual(tracker.misses, 0)
        self.assertEqual(list(tracker.history), [])


if __name__ == "__main__":
    unittest.main()
