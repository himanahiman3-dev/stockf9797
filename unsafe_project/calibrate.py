# calibrate.py — выделение области доски с сохранением настроек рядом со скриптом
import os
import sys
import time
import ctypes

import numpy as np

from PyQt5.QtWidgets import QApplication, QWidget
from PyQt5.QtCore import Qt, QRect
from PyQt5.QtGui import QColor, QPainter

from config_utils import load_config, save_config
from board_recognize import detect_grid

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class RegionSelector(QWidget):
    def __init__(self):
        super().__init__()
        screen = QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("Не удалось определить основной экран.")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self.start = None
        self.end = None
        self.region = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 110))
        if self.start is not None and self.end is not None:
            rect = QRect(self.start, self.end).normalized()
            painter.fillRect(rect, QColor(0, 200, 80, 60))
            painter.setPen(QColor(0, 255, 100))
            painter.drawRect(rect)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start = event.pos()
            self.end = event.pos()
            self.update()

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.end = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.start is None or event.button() != Qt.LeftButton:
            return
        rect = QRect(self.start, event.pos()).normalized()
        if rect.width() < 100 or rect.height() < 100:
            self.start = None
            self.end = None
            self.update()
            return

        # Не принудительно делаем область квадратной. На некоторых экранах
        # доска может иметь, например, размер 447x443 пикселя. Сохранение
        # исходной ширины и высоты необходимо для точного деления на 8 клеток.
        self.region = [rect.x(), rect.y(), rect.width(), rect.height()]
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.region = None
            self.close()
        else:
            super().keyPressEvent(event)


def snap_to_board(region):
    """Уточняет выбранную рамку по реальным линиям клеток. Возвращает (рамка, уточнена_ли)."""
    try:
        import mss
        x, y, w, h = region
        pad = int(max(w, h) / 8 * 0.5)
        with mss.mss() as sct:
            mon = sct.monitors[0]
            left, top = max(mon["left"], x - pad), max(mon["top"], y - pad)
            right = min(mon["left"] + mon["width"], x + w + pad)
            bottom = min(mon["top"] + mon["height"], y + h + pad)
            frame = np.asarray(sct.grab({"left": left, "top": top,
                                         "width": right - left, "height": bottom - top}))[:, :, :3].copy()
        found = detect_grid(frame, expected_cell=min(w, h) / 8.0)
        if found is None or found[3] < 0.75:
            return region, False
        gx, gy, size, _ = found
        return [left + gx, top + gy, size, size], True
    except Exception as exc:  # noqa: BLE001
        print(f"Автоподгонка рамки не удалась: {exc}")
        return region, False


def main():
    enable_dpi_awareness()
    app = QApplication(sys.argv)
    try:
        selector = RegionSelector()
    except RuntimeError as exc:
        print(exc)
        return 1
    selector.show()
    app.exec_()

    if not selector.region:
        print("Отменено")
        return 0

    # затемнение должно исчезнуть до снимка
    app.processEvents()
    time.sleep(0.25)
    region, snapped = snap_to_board(selector.region)
    if snapped:
        print("Рамка подогнана точно под клетки доски:", region)
    else:
        print("Не удалось подогнать рамку автоматически — сохраняю как выбрано.")
    selector.region = region

    try:
        config = load_config(BASE_DIR)
        config["board_region"] = selector.region
        save_config(BASE_DIR, config)
    except (RuntimeError, OSError) as exc:
        print(f"Не удалось сохранить настройки: {exc}")
        return 1

    print("Сохранено board_region:", selector.region)
    return 0


if __name__ == "__main__":
    sys.exit(main())
