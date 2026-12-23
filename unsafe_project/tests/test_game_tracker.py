"""Тесты GameTracker: состояние партии меняется только легальными ходами.

Запуск из папки проекта:  python -m unittest discover -s tests -v
(или: python -m pytest tests, если установлен pytest)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chess  # noqa: E402

from chess_state import GameTracker, find_move_path, checked_engine_move  # noqa: E402


def as_detected(board: chess.Board) -> chess.Board:
    """Имитация результата распознавания: только расстановка, без прав и очереди хода."""
    detected = chess.Board(None)
    detected.set_board_fen(board.board_fen())
    return detected


class GameTrackerTests(unittest.TestCase):
    def play(self, tracker, real, san_moves):
        """Ходим по одному ходу и кормим трекер «кадрами» после каждого хода."""
        for san in san_moves:
            real.push_san(san)
            self.assertEqual(tracker.update(as_detected(real)), "moved", san)

    def test_single_move(self):
        tracker, real = GameTracker(), chess.Board()
        tracker.reset_standard()
        self.play(tracker, real, ["e4"])
        self.assertEqual(tracker.board.fen(), real.fen())

    def test_two_plies_in_one_frame(self):
        tracker, real = GameTracker(), chess.Board()
        tracker.reset_standard()
        real.push_san("e4")
        real.push_san("e5")
        self.assertEqual(tracker.update(as_detected(real)), "moved")
        self.assertEqual(len(tracker.board.move_stack), 2)
        self.assertEqual(tracker.board.turn, chess.WHITE)

    def test_same_frame(self):
        tracker = GameTracker()
        tracker.reset_standard()
        self.assertEqual(tracker.update(as_detected(chess.Board())), "same")

    def test_castling_rights_are_tracked(self):
        tracker, real = GameTracker(), chess.Board()
        tracker.reset_standard()
        self.play(tracker, real, ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"])
        self.assertIn(chess.Move.from_uci("e1g1"), tracker.board.legal_moves)
        self.play(tracker, real, ["O-O"])
        self.assertFalse(tracker.board.has_castling_rights(chess.WHITE))
        self.assertTrue(tracker.board.has_castling_rights(chess.BLACK))

    def test_king_walk_loses_castling_right(self):
        tracker, real = GameTracker(), chess.Board()
        tracker.reset_standard()
        self.play(tracker, real, ["e4", "e5", "Ke2", "Ke7", "Ke1", "Ke8"])
        # Короли вернулись на места, но рокировка уже недоступна.
        self.assertNotIn(chess.Move.from_uci("e1g1"), tracker.board.legal_moves)
        self.assertFalse(tracker.board.has_castling_rights(chess.WHITE))

    def test_en_passant(self):
        tracker, real = GameTracker(), chess.Board()
        tracker.reset_standard()
        self.play(tracker, real, ["e4", "a6", "e5", "d5"])
        self.assertEqual(tracker.board.ep_square, chess.D6)
        self.assertIn(chess.Move.from_uci("e5d6"), tracker.board.legal_moves)
        self.play(tracker, real, ["exd6"])
        self.assertEqual(tracker.board.fen(), real.fen())

    def test_promotion(self):
        tracker = GameTracker()
        tracker.reset_from_fen("8/P6k/8/8/8/8/8/K7 w - - 0 1")
        real = chess.Board("8/P6k/8/8/8/8/8/K7 w - - 0 1")
        real.push_san("a8=Q")
        self.assertEqual(tracker.update(as_detected(real)), "moved")
        self.assertEqual(tracker.board.piece_at(chess.A8).piece_type, chess.QUEEN)

    def test_garbage_frame_is_rejected_and_state_kept(self):
        tracker = GameTracker()
        tracker.reset_standard()
        before = tracker.board.fen()
        garbage = chess.Board()
        garbage.remove_piece_at(chess.E1)          # король «исчез»
        garbage.set_piece_at(chess.E4, chess.Piece(chess.KING, chess.WHITE))
        self.assertEqual(tracker.update(as_detected(garbage)), "unknown")
        self.assertEqual(tracker.board.fen(), before)

    def test_too_many_plies_is_unknown(self):
        tracker, real = GameTracker(), chess.Board()
        tracker.reset_standard()
        for san in ["e4", "e5", "Nf3", "Nc6"]:
            real.push_san(san)
        self.assertEqual(tracker.update(as_detected(real), max_plies=2), "unknown")

    def test_history_is_kept_for_repetition(self):
        tracker, real = GameTracker(), chess.Board()
        tracker.reset_standard()
        self.play(tracker, real, ["Nf3", "Nf6", "Ng1", "Ng8", "Nf3", "Nf6", "Ng1", "Ng8"])
        self.assertEqual(len(tracker.board.move_stack), 8)
        self.assertTrue(tracker.board.can_claim_threefold_repetition())

    def test_find_move_path_returns_none_when_ambiguous_or_impossible(self):
        start = chess.Board()
        nonsense = chess.Board(None)
        nonsense.set_board_fen("8/8/8/8/8/8/8/K6k")
        self.assertIsNone(find_move_path(start, nonsense))

    def test_checked_engine_move(self):
        board = chess.Board()
        move, san = checked_engine_move(board, "e2e4")
        self.assertEqual(san, "e4")
        with self.assertRaises(ValueError):
            checked_engine_move(board, "e2e5")
        with self.assertRaises(ValueError):
            checked_engine_move(board, "zzzz")

    def test_resync_rejects_impossible_position(self):
        tracker = GameTracker()
        bad = chess.Board(None)
        bad.set_board_fen("4k3/8/8/8/8/8/4R3/4K3")   # чёрный король под шахом, ход белых — ок
        tracker.reset_from_detected(bad, chess.BLACK)
        with self.assertRaises(ValueError):
            tracker.reset_from_detected(bad, chess.WHITE)  # шах стороне, не имеющей хода


if __name__ == "__main__":
    unittest.main()
