import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_DIR)

from debug_utils import save_debug_artifacts  # noqa: E402


class DebugArtifactTests(unittest.TestCase):
    def test_saves_png_and_text_to_the_project_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            frame = np.full((32, 32, 3), 127, dtype=np.uint8)
            result = save_debug_artifacts(folder, frame, ["TEST: board frame"])

            self.assertTrue(result["image_saved"], result["errors"])
            self.assertTrue(result["text_saved"], result["errors"])
            self.assertTrue(os.path.isfile(result["image_path"]))
            self.assertTrue(os.path.isfile(result["text_path"]))
            self.assertIsNotNone(cv2.imread(result["image_path"]))
            with open(result["text_path"], encoding="utf-8") as source:
                self.assertIn("TEST: board frame", source.read())

    def test_text_is_saved_even_when_no_image_was_captured(self):
        with tempfile.TemporaryDirectory() as folder:
            result = save_debug_artifacts(folder, None, ["NO CAPTURE"])

            self.assertFalse(result["image_saved"])
            self.assertTrue(result["text_saved"], result["errors"])
            self.assertTrue(os.path.isfile(result["text_path"]))
            with open(result["text_path"], encoding="utf-8") as source:
                content = source.read()
            self.assertIn("NO CAPTURE", content)
            self.assertIn("Изображение доски не получено.", content)


if __name__ == "__main__":
    unittest.main()
