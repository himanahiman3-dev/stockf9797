"""Lightweight image cleanup helpers independent from chess state handling."""
from __future__ import annotations

import cv2
import numpy as np


def remove_green_arrow(img_bgr: np.ndarray) -> np.ndarray:
    """Remove the app's bright green arrow without erasing olive board squares."""
    if img_bgr is None or not isinstance(img_bgr, np.ndarray):
        return img_bgr
    if img_bgr.size == 0 or img_bgr.ndim != 3 or img_bgr.shape[2] < 3:
        return img_bgr

    hsv = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2HSV)
    # Match the overlay's bright emerald arrow, not ordinary olive/green board
    # squares. The previous broad hue/saturation range also selected many board
    # pixels and sometimes skipped arrow removal when the mask exceeded 30%.
    mask = cv2.inRange(
        hsv,
        np.array([65, 140, 105], dtype=np.uint8),
        np.array([95, 255, 255], dtype=np.uint8),
    )
    count = int(cv2.countNonZero(mask))
    if count < 8 or count > mask.size * 0.30:
        return img_bgr
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=1)
    return cv2.inpaint(img_bgr[:, :, :3], mask, 4, cv2.INPAINT_TELEA)
