"""Image-filter regressions for the translucent move arrow."""
import unittest

import cv2
import numpy as np

from image_filters import remove_green_arrow


class BoardImageTests(unittest.TestCase):
    def test_arrow_is_removed_from_green_board_tile(self):
        image = np.full((160, 160, 3), (105, 150, 100), dtype=np.uint8)
        arrow_bgr = (160, 220, 16)
        cv2.line(image, (25, 30), (135, 125), arrow_bgr, 12, cv2.LINE_AA)
        before = image.copy()
        cleaned = remove_green_arrow(image)
        self.assertEqual(cleaned.shape, before.shape)
        # The arrow corridor should be reconstructed rather than left bright green.
        self.assertFalse(np.array_equal(cleaned[80, 80], before[80, 80]))

    def test_olive_green_board_background_is_not_removed(self):
        image = np.full((160, 160, 3), (105, 150, 100), dtype=np.uint8)
        cleaned = remove_green_arrow(image)
        self.assertTrue(np.array_equal(cleaned, image))

    def test_empty_and_invalid_inputs_are_safe(self):
        self.assertIsNone(remove_green_arrow(None))
        empty = np.empty((0, 0, 3), dtype=np.uint8)
        self.assertIs(remove_green_arrow(empty), empty)


if __name__ == "__main__":
    unittest.main()
