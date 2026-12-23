"""Reliable PNG and text artifact saving for board-recognition diagnostics."""
from __future__ import annotations

import os
from typing import Iterable

import cv2
import numpy as np


def save_debug_artifacts(base_dir: str, image, report_lines: Iterable[str]) -> dict:
    """Save debug_capture.png when an image exists and always attempt debug_fen.txt.

    Returns the exact output paths and independent success flags. A failed PNG
    write does not prevent the text diagnostic from being saved.
    """
    base_dir = os.path.abspath(os.fspath(base_dir))
    image_path = os.path.join(base_dir, "debug_capture.png")
    text_path = os.path.join(base_dir, "debug_fen.txt")
    errors: list[str] = []
    image_saved = False
    text_saved = False
    os.makedirs(base_dir, exist_ok=True)

    if image is None:
        errors.append("Изображение доски не получено.")
    else:
        try:
            if not isinstance(image, np.ndarray) or image.size == 0:
                raise ValueError("Кадр пустой или имеет неподдерживаемый тип.")
            if image.ndim not in (2, 3):
                raise ValueError(f"Недопустимое число измерений кадра: {image.ndim}.")
            if image.ndim == 3 and image.shape[2] not in (1, 3, 4):
                raise ValueError(f"Недопустимое число каналов кадра: {image.shape[2]}.")
            frame = image
            if frame.dtype != np.uint8:
                frame = np.clip(frame, 0, 255).astype(np.uint8)
            ok, encoded = cv2.imencode(".png", np.ascontiguousarray(frame))
            if not ok:
                raise OSError("OpenCV не смог закодировать PNG.")
            temp_image_path = image_path + ".tmp"
            with open(temp_image_path, "wb") as output:
                output.write(encoded.tobytes())
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp_image_path, image_path)
            image_saved = True
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Не удалось сохранить PNG: {type(exc).__name__}: {exc}")

    lines = [str(line) for line in report_lines]
    lines.append(f"DEBUG_IMAGE_PATH: {image_path}")
    lines.append(f"DEBUG_TEXT_PATH: {text_path}")
    lines.append(f"DEBUG_IMAGE_SAVED: {image_saved}")
    if errors:
        lines.extend(f"DEBUG_SAVE_ERROR: {error}" for error in errors)

    try:
        temp_text_path = text_path + ".tmp"
        with open(temp_text_path, "w", encoding="utf-8", newline="\\n") as output:
            output.write("\\n".join(lines))
            output.write("\\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp_text_path, text_path)
        text_saved = True
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Не удалось сохранить TXT: {type(exc).__name__}: {exc}")

    return {
        "image_path": image_path,
        "text_path": text_path,
        "image_saved": image_saved,
        "text_saved": text_saved,
        "errors": errors,
    }
