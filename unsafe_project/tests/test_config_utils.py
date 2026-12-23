"""Проверки загрузки и атомарного сохранения конфигурации."""
import json
import os
import tempfile
import unittest

from config_utils import load_config, save_config


class ConfigUtilsTests(unittest.TestCase):
    def test_round_trip_and_default_merge(self):
        with tempfile.TemporaryDirectory() as folder:
            config = {
                "stockfish_path": "stockfish.exe",
                "board_region": [10, 20, 447, 443],
                "orientation": "white",
                "my_color": "black",
                "templates_dir": "templates",
            }
            with open(os.path.join(folder, "config.json"), "w", encoding="utf-8") as file:
                json.dump(config, file)
            loaded = load_config(folder)
            self.assertEqual(loaded["board_region"], [10, 20, 447, 443])
            self.assertEqual(loaded["my_color"], "black")
            self.assertIn("engine_threads", loaded)
            self.assertEqual(loaded["time_control_minutes"], 5)
            self.assertEqual(loaded["time_control_increment_seconds"], 0)
            loaded["opacity"] = 0.9
            save_config(folder, loaded)
            reread = load_config(folder)
            self.assertEqual(reread["opacity"], 0.9)
            self.assertFalse(any(name.endswith(".tmp") for name in os.listdir(folder)))

    def test_rejects_non_square_capture_area(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "config.json"), "w", encoding="utf-8") as file:
                json.dump({"board_region": [0, 0, 300, 180]}, file)
            with self.assertRaises(RuntimeError):
                load_config(folder)

    def test_invalid_json_has_clear_error(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "config.json"), "w", encoding="utf-8") as file:
                file.write("{")
            with self.assertRaisesRegex(RuntimeError, "Некорректный JSON"):
                load_config(folder)

    def test_validates_custom_time_control(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "config.json"), "w", encoding="utf-8") as file:
                json.dump({
                    "time_control_minutes": 15,
                    "time_control_increment_seconds": 10,
                }, file)
            loaded = load_config(folder)
            self.assertEqual(loaded["time_control_minutes"], 15)
            self.assertEqual(loaded["time_control_increment_seconds"], 10)

    def test_rejects_out_of_range_time_control(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "config.json"), "w", encoding="utf-8") as file:
                json.dump({"time_control_minutes": 0}, file)
            with self.assertRaisesRegex(RuntimeError, "time_control_minutes"):
                load_config(folder)


if __name__ == "__main__":
    unittest.main()
