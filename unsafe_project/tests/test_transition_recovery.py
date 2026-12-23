import unittest

import chess

from chess_state import GameTracker


class MissedFrameRecoveryTests(unittest.TestCase):
    def test_tracker_recovers_three_ply_transition_after_a_missed_scan(self):
        tracker = GameTracker()
        tracker.reset_standard()

        detected = chess.Board()
        for san in ("e4", "d5", "exd5"):
            detected.push_san(san)

        self.assertEqual(tracker.update(detected, max_plies=3), "moved")
        self.assertEqual(tracker.board.board_fen(), detected.board_fen())
        self.assertEqual(
            [move.uci() for move in tracker.board.move_stack],
            ["e2e4", "d7d5", "e4d5"],
        )


if __name__ == "__main__":
    unittest.main()
