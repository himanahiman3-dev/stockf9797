"""Регрессионные тесты легальности ходов и отслеживания состояний."""
import unittest
import chess

from chess_state import (
    checked_engine_move,
    infer_transition,
    position_status_text,
    valid_turn_candidates,
)


class ChessSafetyTests(unittest.TestCase):
    def test_pinned_knight_cannot_leave_king_ray(self):
        board = chess.Board("k3r3/8/8/8/8/8/4N3/4K3 w - - 0 1")
        self.assertTrue(board.is_valid())
        self.assertTrue(board.is_pinned(chess.WHITE, chess.E2))
        self.assertNotIn(chess.Move.from_uci("e2f4"), board.legal_moves)
        with self.assertRaisesRegex(ValueError, "связана с королём"):
            checked_engine_move(board, "e2f4")

    def test_pinned_rook_must_remain_on_pin_line(self):
        board = chess.Board("k3r3/8/8/8/8/8/4R3/4K3 w - - 0 1")
        self.assertTrue(board.is_valid())
        self.assertTrue(board.is_pinned(chess.WHITE, chess.E2))
        self.assertIn(chess.Move.from_uci("e2e3"), board.legal_moves)
        self.assertNotIn(chess.Move.from_uci("e2d2"), board.legal_moves)

    def test_king_cannot_move_into_attack(self):
        board = chess.Board("3r3k/8/8/8/8/8/8/4K3 w - - 0 1")
        self.assertFalse(board.is_check())
        self.assertNotIn(chess.Move.from_uci("e1d1"), board.legal_moves)
        with self.assertRaises(ValueError):
            checked_engine_move(board, "e1d1")

    def test_castling_through_attacked_square_is_illegal(self):
        board = chess.Board("r3k2r/8/8/8/2b5/8/8/R3K2R w KQkq - 0 1")
        self.assertNotIn(chess.Move.from_uci("e1g1"), board.legal_moves)

    def test_en_passant_that_exposes_king_is_illegal(self):
        # Белая пешка e5 закрывает шах ладьи e8 по вертикали к королю e1.
        board = chess.Board("4r1k1/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
        self.assertTrue(board.is_valid())
        self.assertNotIn(chess.Move.from_uci("e5d6"), board.legal_moves)

    def test_valid_en_passant_remains_legal(self):
        board = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
        self.assertTrue(board.is_valid())
        self.assertIn(chess.Move.from_uci("e5d6"), board.legal_moves)

    def test_promotion_has_all_four_choices(self):
        board = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
        moves = {move.uci() for move in board.legal_moves if move.from_square == chess.A7}
        self.assertTrue({"a7a8q", "a7a8r", "a7a8b", "a7a8n"}.issubset(moves))
        for uci in ("a7a8q", "a7a8r", "a7a8b", "a7a8n"):
            checked_engine_move(board, uci)

    def test_illegal_side_to_move_is_not_auto_selected(self):
        board = chess.Board("k3r3/8/8/8/8/8/8/4K3 b - - 0 1")
        self.assertEqual(valid_turn_candidates(board), [chess.WHITE])

    def test_bare_kings_endgame_is_valid(self):
        board = chess.Board("k7/8/8/8/8/8/8/4K3 w - - 0 1")
        self.assertTrue(board.is_valid())
        self.assertTrue(board.is_game_over(claim_draw=False))

    def test_status_diagnostic_does_not_depend_on_version_specific_flags(self):
        self.assertEqual(position_status_text(chess.Board()), "позиция корректна")

    def test_transition_preserves_state_and_en_passant_square(self):
        previous = chess.Board()
        detected = previous.copy()
        detected.push_uci("e2e4")
        result, plies = infer_transition(previous, detected, max_plies=2)
        self.assertIsNotNone(result)
        self.assertEqual(plies, 1)
        self.assertEqual(result.turn, chess.BLACK)
        self.assertEqual(result.ep_square, chess.E3)
        self.assertEqual(result.castling_rights, previous.castling_rights)
        self.assertIn(" e3 ", result.fen(en_passant="fen"))

    def test_two_ply_transition_is_detected(self):
        previous = chess.Board()
        detected = previous.copy()
        detected.push_uci("e2e4")
        detected.push_uci("e7e5")
        result, plies = infer_transition(previous, detected, max_plies=2)
        self.assertIsNotNone(result)
        self.assertEqual(plies, 2)
        self.assertEqual(result.turn, chess.WHITE)

    def test_three_ply_transition_is_detected(self):
        previous = chess.Board()
        detected = previous.copy()
        for uci in ("e2e4", "e7e5", "g1f3"):
            detected.push_uci(uci)
        result, plies = infer_transition(previous, detected, max_plies=3)
        self.assertIsNotNone(result)
        self.assertEqual(plies, 3)
        self.assertEqual(result.turn, chess.BLACK)

    def test_engine_move_must_be_legal(self):
        board = chess.Board()
        move, san = checked_engine_move(board, "e2e4")
        self.assertEqual(move.uci(), "e2e4")
        self.assertEqual(san, "e4")
        with self.assertRaises(ValueError):
            checked_engine_move(board, "e2e5")

    def test_castling_rights_are_preserved(self):
        previous = chess.Board()
        detected = previous.copy()
        for uci in ("g1f3", "g8f6"):
            detected.push_uci(uci)
        result, plies = infer_transition(previous, detected, max_plies=2)
        self.assertIsNotNone(result)
        self.assertEqual(plies, 2)
        self.assertTrue(result.has_kingside_castling_rights(chess.WHITE))
        self.assertTrue(result.has_kingside_castling_rights(chess.BLACK))


if __name__ == "__main__":
    unittest.main()
