import unittest

import chess

from time_control import classify_time_control, calculate_think_time_ms


class TimeControlTests(unittest.TestCase):
    def test_classifies_common_time_controls(self):
        self.assertEqual(classify_time_control(1, 0), "Bullet")
        self.assertEqual(classify_time_control(5, 0), "Blitz")
        self.assertEqual(classify_time_control(10, 0), "Rapid")
        self.assertEqual(classify_time_control(15, 10), "Rapid")
        self.assertEqual(classify_time_control(30, 0), "Rapid")
        self.assertEqual(classify_time_control(90, 30), "Classical")

    def test_faster_time_controls_get_less_analysis_time(self):
        board = chess.Board()
        bullet = calculate_think_time_ms(board, 1, 0)
        blitz = calculate_think_time_ms(board, 3, 0)
        rapid = calculate_think_time_ms(board, 10, 0)
        classical = calculate_think_time_ms(board, 90, 30)

        self.assertLess(bullet, blitz)
        self.assertLess(blitz, rapid)
        self.assertLessEqual(rapid, classical)
        self.assertLessEqual(classical, 6000)

    def test_tactical_check_position_gets_more_time_than_opening(self):
        opening = chess.Board()
        in_check = chess.Board("4k3/8/8/8/8/8/4r3/4K3 w - - 0 1")
        self.assertTrue(in_check.is_check())
        self.assertGreater(
            calculate_think_time_ms(in_check, 5, 0),
            calculate_think_time_ms(opening, 5, 0),
        )

    def test_forced_move_is_fast_and_game_over_needs_no_analysis(self):
        board = chess.Board()
        self.assertGreater(calculate_think_time_ms(board, 5, 0), 0)
        mate = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
        self.assertTrue(mate.is_checkmate())
        self.assertEqual(calculate_think_time_ms(mate, 5, 0), 0)

    def test_rejects_invalid_time_controls(self):
        with self.assertRaises(ValueError):
            calculate_think_time_ms(chess.Board(), 0, 0)
        with self.assertRaises(ValueError):
            classify_time_control(5, 121)


if __name__ == "__main__":
    unittest.main()
