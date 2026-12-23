import os
import shutil
import sys
import unittest

import chess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine_worker import EngineSession, engine_options, format_score  # noqa: E402


def find_engine():
    """Ищет рабочий Stockfish: переменная SF_TEST_ENGINE, stockfish19.exe, stockfish в PATH."""
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [os.environ.get("SF_TEST_ENGINE"), os.path.join(base, "stockfish19.exe"),
                  shutil.which("stockfish")]
    for path in candidates:
        if not path or not os.path.isfile(path):
            continue
        try:
            session = EngineSession(path, {"engine_hash_mb": 16})
            session.start()
            session.close()
            return path
        except Exception:  # noqa: BLE001
            continue
    return None


ENGINE = find_engine()


class OptionsTest(unittest.TestCase):
    def test_full_strength_options(self):
        options = engine_options({"engine_threads": 0, "engine_hash_mb": 256})
        self.assertEqual(options["Skill Level"], 20)
        self.assertFalse(options["UCI_LimitStrength"])
        self.assertEqual(options["Hash"], 256)
        self.assertGreaterEqual(options["Threads"], 1)
        self.assertEqual(engine_options({"engine_threads": 3})["Threads"], 3)

    def test_format_score_is_none_safe(self):
        self.assertEqual(format_score(None, chess.WHITE), "")


@unittest.skipIf(ENGINE is None, "рабочий Stockfish не найден")
class EngineTest(unittest.TestCase):
    def setUp(self):
        self.session = EngineSession(ENGINE, {"engine_threads": 1, "engine_hash_mb": 32})
        self.session.start()

    def tearDown(self):
        self.session.close()

    def test_finds_mate_in_one(self):
        board = chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
        move, depth, _, score, _ = self.session.think(board, 500)
        self.assertEqual(move, chess.Move.from_uci("a1a8"))
        self.assertIn("мат", score)

    def test_does_not_hang_the_queen(self):
        board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
        move, *_ = self.session.think(board, 600)
        self.assertIn(move, board.legal_moves)
        board.push(move)
        self.assertFalse(board.is_game_over())

    def test_analysis_can_be_aborted_for_a_stale_position(self):
        move, _, ms, _, aborted = self.session.think(chess.Board(), 8000, lambda: True)
        self.assertTrue(aborted)
        self.assertLess(ms, 4000)

    def test_engine_restarts_after_crash(self):
        self.session.engine.close()          # имитируем падение процесса
        self.session.engine = None
        move, *_ = self.session.think(chess.Board(), 200)
        self.assertIn(move, chess.Board().legal_moves)


if __name__ == "__main__":
    unittest.main()
