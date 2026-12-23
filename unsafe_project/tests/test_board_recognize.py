import os
import sys
import unittest

import chess
import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from board_recognize import (crop_board, detect_grid, load_templates,  # noqa: E402
                             recognize_board_report, verify_grid,
                             classify_cell, _has_plausible_turn,
                             _white_queen_dark_fallback)
from board_render import TEMPLATES, render_board  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
TEMPLATE_SET = load_templates(TEMPLATES)


def recognize_frame(img, orientation, expected_cell):
    grid = detect_grid(img, expected_cell=expected_cell)
    assert grid is not None
    return recognize_board_report(crop_board(img, grid), TEMPLATE_SET, orientation)


class TemplatesTest(unittest.TestCase):
    def test_all_twelve_rgba_templates_load(self):
        self.assertEqual(len(TEMPLATE_SET), 12)


class SyntheticBoardTest(unittest.TestCase):
    POSITIONS = (
        chess.STARTING_FEN,
        "r1b1k1nr/pp1p1pp1/2pb3p/3Nq1N1/3p3P/3P4/PP2QPP1/R1B1K2R w kq - 0 1",
        "4k3/8/8/3q4/8/8/4K3/7R w - - 0 1",
        "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
        "r3k2r/pp3ppp/2n1b3/3pP3/2B5/2N2N2/PP3PPP/R3K2R b KQkq - 0 1",
    )

    def test_sizes_scales_and_both_orientations(self):
        for fen in self.POSITIONS:
            board = chess.Board(fen)
            for cell, scale in ((56, 1.0), (48, 1.0), (64, 1.0), (40, 1.0), (56, 0.93), (56, 1.17)):
                for orientation in ("white", "black"):
                    with self.subTest(fen=fen, cell=cell, scale=scale, orientation=orientation):
                        img = render_board(board, cell=cell, orientation=orientation, margin=20,
                                           scale=scale, last_move=chess.Move.from_uci("a1a2"))
                        found, problems = recognize_frame(img, orientation, cell * scale)
                        self.assertIsNotNone(found, problems)
                        self.assertEqual(found.board_fen(), board.board_fen())

    def test_king_in_check_glow_is_recognized(self):
        board = chess.Board("4k3/8/8/8/8/8/4q3/4K3 w - - 0 1")  # белый король под шахом
        self.assertTrue(board.is_check())
        img = render_board(board, cell=56, margin=20)
        found, problems = recognize_frame(img, "white", 56)
        self.assertIsNotNone(found, problems)
        self.assertEqual(found.board_fen(), board.board_fen())

    def test_unrecognized_square_rejects_whole_frame_instead_of_dropping_piece(self):
        board = chess.Board()
        img = render_board(board, cell=56, margin=0)
        img[56 * 7 + 8:56 * 7 + 48, 56 * 3 + 8:56 * 3 + 48] = (0, 0, 255)  # d1: красная клякса
        found, problems = recognize_board_report(img, TEMPLATE_SET, "white")
        self.assertIsNone(found)
        self.assertTrue(any(p.startswith("d1") for p in problems), problems)

    def test_black_orientation_does_not_rotate_pieces(self):
        board = chess.Board()
        img = render_board(board, cell=56, orientation="black", margin=0)
        found, _ = recognize_board_report(img, TEMPLATE_SET, "black")
        self.assertEqual(found.board_fen(), chess.STARTING_BOARD_FEN)


class GridDetectionTest(unittest.TestCase):
    def test_grid_is_found_and_cached_grid_is_verified(self):
        img = render_board(chess.Board(), cell=56, margin=27)
        x0, y0, size, conf = detect_grid(img)
        self.assertEqual((x0, y0, size), (27, 27, 448))
        self.assertGreater(conf, 0.8)
        self.assertGreaterEqual(verify_grid(img, (x0, y0, size)), 0.8)
        self.assertLess(verify_grid(img, (x0 + 9, y0, size)), 0.8)


class RealScreenshotTest(unittest.TestCase):
    """Реальный скриншот Lichess, на котором старый распознаватель терял двух коней и ферзя."""

    def test_knights_and_queen_are_no_longer_lost(self):
        img = cv2.imread(os.path.join(FIXTURES, "lichess_real_capture.png"))
        self.assertIsNotNone(img)
        padded = cv2.copyMakeBorder(img, 14, 14, 14, 14, cv2.BORDER_REPLICATE)
        found, problems = recognize_frame(padded, "white", 56)
        self.assertIsNotNone(found, problems)
        self.assertEqual(found.board_fen(), "r1b1k1nr/pp1p1pp1/2pb3p/3Nq1N1/3p3P/3P4/PP2QPP1/R1B1K2R")


class PositionPlausibilityTest(unittest.TestCase):
    def test_detected_position_must_be_valid_for_at_least_one_side_to_move(self):
        self.assertTrue(_has_plausible_turn(chess.Board()))

        impossible = chess.Board(None)
        impossible.set_piece_at(chess.A1, chess.Piece(chess.KING, chess.WHITE))
        impossible.set_piece_at(chess.H8, chess.Piece(chess.KING, chess.BLACK))
        impossible.set_piece_at(chess.H1, chess.Piece(chess.ROOK, chess.WHITE))
        impossible.set_piece_at(chess.A8, chess.Piece(chess.ROOK, chess.BLACK))
        self.assertFalse(_has_plausible_turn(impossible))


class LowContrastPieceTests(unittest.TestCase):
    def test_white_queen_on_very_light_square_is_not_mistaken_for_empty(self):
        template = cv2.imread(
            os.path.join(TEMPLATES, "wq.png"), cv2.IMREAD_UNCHANGED
        )
        self.assertIsNotNone(template)
        template = cv2.resize(template, (64, 64), interpolation=cv2.INTER_AREA)

        background = np.full((64, 64, 3), 248, dtype=np.uint8)
        alpha = template[:, :, 3:4].astype(np.float32) / 255.0
        queen_cell = (
            template[:, :, :3].astype(np.float32) * alpha
            + background.astype(np.float32) * (1.0 - alpha)
        ).astype(np.uint8)

        name, _, note = classify_cell(queen_cell, TEMPLATE_SET)
        self.assertEqual((name, note), ("wq", "piece"))

    def test_truly_empty_light_square_stays_empty(self):
        empty_cell = np.full((64, 64, 3), 248, dtype=np.uint8)
        name, _, note = classify_cell(empty_cell, TEMPLATE_SET)
        self.assertIsNone(name)
        self.assertEqual(note, "empty")


    def test_white_queen_on_dark_square_is_recognized(self):
        board = chess.Board("4k3/8/8/8/3Q4/8/8/4K3 w - - 0 1")
        image = render_board(board, cell=56, margin=0, coords=False)
        # d4 is a dark square from the white-side board orientation.
        queen_cell = image[4 * 56:5 * 56, 3 * 56:4 * 56]
        name, _, note = classify_cell(queen_cell, TEMPLATE_SET)
        self.assertEqual(name, "wq")
        self.assertIn("white-queen fallback", note)

        found, problems = recognize_board_report(image, TEMPLATE_SET, "white")
        self.assertIsNotNone(found, problems)
        self.assertEqual(found.board_fen(), board.board_fen())


class WhiteQueenDarkFallbackTests(unittest.TestCase):
    def test_accepts_the_observed_white_queen_score_on_a_dark_square(self):
        # The user's real capture reported wq=55.2, second=58.6.
        self.assertTrue(
            _white_queen_dark_fallback("wq", 55.2, 3.4, (99, 136, 181))
        )

    def test_fallback_is_limited_to_white_queen_and_dark_background(self):
        dark = (99, 136, 181)
        light = (181, 217, 240)
        self.assertFalse(_white_queen_dark_fallback("wk", 55.2, 3.4, dark))
        self.assertFalse(_white_queen_dark_fallback("wq", 56.1, 3.4, dark))
        self.assertFalse(_white_queen_dark_fallback("wq", 55.2, 2.9, dark))
        self.assertFalse(_white_queen_dark_fallback("wq", 55.2, 3.4, light))

    def test_other_templates_are_not_misclassified_as_white_queen_on_dark_squares(self):
        dark = np.array([99, 136, 181], dtype=np.uint8)
        for piece_name, template in TEMPLATE_SET.items():
            rgba = cv2.resize(template, (64, 64), interpolation=cv2.INTER_AREA)
            alpha = rgba[:, :, 3:4].astype(np.float32) / 255.0
            background = np.broadcast_to(dark, (64, 64, 3)).astype(np.float32)
            cell = (
                rgba[:, :, :3].astype(np.float32) * alpha
                + background * (1.0 - alpha)
            ).astype(np.uint8)
            found, _, _ = classify_cell(cell, TEMPLATE_SET)
            with self.subTest(piece=piece_name):
                self.assertEqual(found, piece_name)


if __name__ == "__main__":
    unittest.main()
