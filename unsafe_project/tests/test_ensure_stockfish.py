"""Тесты автоматической подготовки движка без реальной загрузки бинарника."""
import unittest
from unittest.mock import patch

import ensure_stockfish


class EnsureStockfishTests(unittest.TestCase):
    @patch.object(ensure_stockfish, "set_engine")
    @patch.object(ensure_stockfish, "check_engine", return_value="Stockfish 19 by the Stockfish developers")
    @patch.object(ensure_stockfish, "install")
    def test_existing_stockfish19_skips_download(self, install_mock, check_mock, set_engine_mock):
        self.assertEqual(ensure_stockfish.main(), 0)
        install_mock.assert_not_called()
        set_engine_mock.assert_called_once_with(ensure_stockfish.PREFERRED_ENGINE)

    @patch.object(ensure_stockfish, "set_engine")
    @patch.object(ensure_stockfish, "check_engine", side_effect=[None, "Stockfish 19 by the Stockfish developers"])
    @patch.object(ensure_stockfish, "install", return_value=0)
    def test_installs_then_uses_stockfish19(self, install_mock, check_mock, set_engine_mock):
        self.assertEqual(ensure_stockfish.main(), 0)
        install_mock.assert_called_once()
        set_engine_mock.assert_called_once_with(ensure_stockfish.PREFERRED_ENGINE)

    @patch.object(ensure_stockfish, "set_engine")
    @patch.object(ensure_stockfish, "check_engine", side_effect=[None, "Stockfish 17.1"])
    @patch.object(ensure_stockfish, "install", return_value=1)
    def test_offline_fallback_is_selected(self, install_mock, check_mock, set_engine_mock):
        self.assertEqual(ensure_stockfish.main(), 0)
        set_engine_mock.assert_called_once_with(ensure_stockfish.BUNDLED_ENGINE)


if __name__ == "__main__":
    unittest.main()
