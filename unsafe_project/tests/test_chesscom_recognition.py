"""Regression tests for the classic Chess.com board shown in the supplied screenshot."""
import os
import sys
import unittest

import chess
import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from board_recognize import (  # noqa: E402
    CHESSCOM_PIECES,
    _chesscom_templates,
    is_chesscom_board,
    load_templates,
    recognize_board_report,
    classify_cell,
    _white_queen_dark_fallback,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
LICHESS_TEMPLATES = load_templates(TEMPLATES_DIR)
LIGHT_BGR = np.array([250, 247, 241], dtype=np.uint8)
DARK_BGR = np.array([242, 150, 85], dtype=np.uint8)


def render_chesscom_board(board, cell=64):
    """Render a clean classic Chess.com board using the shipped RGBA templates."""
    image = np.zeros((cell * 8, cell * 8, 3), dtype=np.uint8)
    for row in range(8):
        for col in range(8):
            background = LIGHT_BGR if (row + col) % 2 == 0 else DARK_BGR
            tile = np.broadcast_to(background, (cell, cell, 3)).copy()
            square = chess.square(col, 7 - row)
            piece = board.piece_at(square)
            if piece is not None:
                name = ("w" if piece.color == chess.WHITE else "b") + piece.symbol().lower()
                template = cv2.resize(
                    _chesscom_templates[name], (cell, cell),
                    interpolation=cv2.INTER_AREA,
                )
                alpha = template[:, :, 3:4].astype(np.float32) / 255.0
                tile = (
                    template[:, :, :3].astype(np.float32) * alpha
                    + tile.astype(np.float32) * (1.0 - alpha)
                ).astype(np.uint8)
            image[row * cell:(row + 1) * cell, col * cell:(col + 1) * cell] = tile
    return image


class ChessComRecognitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if len(LICHESS_TEMPLATES) != 12:
            raise RuntimeError("The Lichess template set is incomplete.")
        if len(_chesscom_templates) != 12:
            raise RuntimeError("The Chess.com template sheet is missing or incomplete.")

    def test_twelve_chesscom_piece_templates_are_loaded(self):
        self.assertEqual(len(_chesscom_templates), 12)
        self.assertEqual(set(_chesscom_templates), set(CHESSCOM_PIECES))
        for image in _chesscom_templates.values():
            self.assertEqual(image.shape, (64, 64, 4))

    def test_classic_chesscom_palette_is_detected(self):
        image = render_chesscom_board(chess.Board())
        self.assertTrue(is_chesscom_board(image))

    def test_standard_start_position_is_recognized(self):
        expected = chess.Board()
        image = render_chesscom_board(expected)
        found, problems = recognize_board_report(image, LICHESS_TEMPLATES, "white")
        self.assertIsNotNone(found, problems)
        self.assertEqual(found.board_fen(), expected.board_fen())

    def test_midgame_position_is_recognized(self):
        expected = chess.Board()
        for move in ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"):
            expected.push_uci(move)
        image = render_chesscom_board(expected)
        found, problems = recognize_board_report(image, LICHESS_TEMPLATES, "white")
        self.assertIsNotNone(found, problems)
        self.assertEqual(found.board_fen(), expected.board_fen())


    def test_white_queen_on_light_chesscom_square_is_recognized(self):
        template = _chesscom_templates["wq"]
        alpha = template[:, :, 3:4].astype(np.float32) / 255.0
        background = np.broadcast_to(
            LIGHT_BGR, (64, 64, 3)
        ).astype(np.uint8)
        cell = (
            template[:, :, :3].astype(np.float32) * alpha
            + background.astype(np.float32) * (1.0 - alpha)
        ).astype(np.uint8)

        name, _, note = classify_cell(cell, _chesscom_templates)
        self.assertEqual((name, note), ("wq", "piece"))

    def test_empty_light_chesscom_square_is_not_a_white_queen(self):
        empty = np.broadcast_to(LIGHT_BGR, (64, 64, 3)).copy()
        name, _, note = classify_cell(empty, _chesscom_templates)
        self.assertIsNone(name)
        self.assertEqual(note, "empty")


    def test_white_queen_on_dark_chesscom_square_is_recognized(self):
        expected = chess.Board("4k3/8/8/8/3Q4/8/8/4K3 w - - 0 1")
        image = render_chesscom_board(expected)
        # d4 maps to image row 4, column 3 and uses the dark palette.
        queen_cell = image[4 * 64:5 * 64, 3 * 64:4 * 64]
        name, _, note = classify_cell(queen_cell, _chesscom_templates)
        self.assertEqual(name, "wq")
        self.assertIn("white-queen fallback", note)

        found, problems = recognize_board_report(image, LICHESS_TEMPLATES, "white")
        self.assertIsNotNone(found, problems)
        self.assertEqual(found.board_fen(), expected.board_fen())


    def test_white_queen_dark_fallback_accepts_reported_score_but_stays_narrow(self):
        self.assertTrue(
            _white_queen_dark_fallback("wq", 55.2, 3.4, DARK_BGR)
        )
        self.assertFalse(
            _white_queen_dark_fallback("wk", 55.2, 3.4, DARK_BGR)
        )
        self.assertFalse(
            _white_queen_dark_fallback("wq", 55.2, 3.4, LIGHT_BGR)
        )

    def test_all_chesscom_piece_templates_keep_their_identity_on_dark_squares(self):
        background = np.broadcast_to(DARK_BGR, (64, 64, 3)).astype(np.float32)
        for piece_name, template in _chesscom_templates.items():
            alpha = template[:, :, 3:4].astype(np.float32) / 255.0
            cell = (
                template[:, :, :3].astype(np.float32) * alpha
                + background * (1.0 - alpha)
            ).astype(np.uint8)
            found, _, _ = classify_cell(cell, _chesscom_templates)
            with self.subTest(piece=piece_name):
                self.assertEqual(found, piece_name)


if __name__ == "__main__":
    unittest.main()
