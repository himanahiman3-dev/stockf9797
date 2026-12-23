# unsafe_overlay.py — упрощённый оверлей для ручного анализа FEN.
# Используйте только для локального анализа и офлайн-игры.
import os
import sys
import chess

from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QLabel, QLineEdit,
    QPushButton, QHBoxLayout, QMessageBox,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from config_utils import load_config
from engine_worker import EngineWorker

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CFG = load_config(BASE_DIR)
ENGINE_PATH = os.path.join(BASE_DIR, CFG["stockfish_path"])

def download_stockfish():
    """Скачивает официальный Stockfish 19 (с проверкой SHA-256) через install_stockfish19.

    Раньше здесь скачивался Stockfish 17.1 и затирал stockfish19.exe более старым движком.
    """
    import install_stockfish19
    return install_stockfish19.install() == 0


class Overlay(QWidget):
    def __init__(self, worker):
        super().__init__()
        self.worker = worker
        self.worker.result.connect(self.on_result)
        self.worker.error.connect(self.on_error)
        self.pending_fen = None
        self.pending_board = None

        self.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowOpacity(CFG.get("opacity", 0.85))
        screen = QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("Не удалось определить основной экран.")
        available = screen.availableGeometry()
        overlay_width = max(240, min(520, int(CFG.get("overlay_w", 360))))
        overlay_height = max(160, min(700, int(CFG.get("overlay_h", 250))))
        overlay_x = int(CFG.get("overlay_x", available.x() + 30))
        overlay_y = int(CFG.get("overlay_y", available.y() + 30))
        overlay_x = min(max(available.left(), overlay_x), available.right() - overlay_width + 1)
        overlay_y = min(max(available.top(), overlay_y), available.bottom() - overlay_height + 1)
        self.setGeometry(overlay_x, overlay_y, overlay_width, overlay_height)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        title = QLabel("♞ Stockfish — ручной анализ")
        title.setStyleSheet("color:#00ff88; font-weight:bold;")
        layout.addWidget(title)

        self.move_lbl = QLabel("Ход: —")
        self.move_lbl.setFont(QFont("Consolas", 22, QFont.Bold))
        self.move_lbl.setStyleSheet("color:#ffffff;")
        layout.addWidget(self.move_lbl)

        self.info = QLabel("глубина — | время —")
        self.info.setStyleSheet("color:#bbbbbb;")
        layout.addWidget(self.info)

        row = QHBoxLayout()
        self.fen_edit = QLineEdit()
        self.fen_edit.setPlaceholderText("FEN…")
        self.fen_edit.setStyleSheet("background:#222;color:#fff;border:1px solid #555;padding:4px;")
        analyze_button = QPushButton("Анализ")
        analyze_button.clicked.connect(self.analyze)
        analyze_button.setStyleSheet("background:#007755;color:#fff;padding:5px;border-radius:4px;")
        row.addWidget(self.fen_edit)
        row.addWidget(analyze_button)
        layout.addLayout(row)

        paste_button = QPushButton("Вставить FEN из буфера")
        paste_button.clicked.connect(self.paste_fen)
        layout.addWidget(paste_button)

        download_button = QPushButton("Скачать Stockfish")
        download_button.clicked.connect(self.download_and_restart)
        layout.addWidget(download_button)
        self.setStyleSheet("background-color: rgba(20,20,20,200); border-radius:10px;")

    def paste_fen(self):
        fen = QApplication.clipboard().text().strip()
        if fen:
            self.fen_edit.setText(fen)
            self.analyze()

    def analyze(self):
        fen = self.fen_edit.text().strip()
        if not fen:
            return
        try:
            board = chess.Board(fen)
            if not board.is_valid():
                raise ValueError("позиция не прошла проверку корректности")
        except Exception as exc:
            self.move_lbl.setText("FEN err")
            self.info.setText(str(exc))
            return
        self.pending_fen = fen
        self.move_lbl.setText("… думаю …")
        think_ms = self.dynamic_time(board)
        self.pending_board = board
        self.worker.submit(board, think_ms)

    @staticmethod
    def dynamic_time(board):
        if board.legal_moves.count() == 1:
            return 300
        return int(CFG["max_think_ms"])   # в ручном анализе всегда думаем на полную

    def on_result(self, fen, uci, depth, think_ms, score=""):
        if self.pending_board is None or fen != self.pending_board.fen():
            return
        san = "—"
        if uci:
            try:
                san = self.pending_board.san(chess.Move.from_uci(uci))
            except Exception:  # noqa: BLE001
                san = uci
        self.move_lbl.setText(f"Ход: {san}")
        extra = f" | оценка {score}" if score else ""
        self.info.setText(f"{uci} | глубина {depth} | {think_ms} мс{extra}")

    def on_error(self, message):
        self.info.setText(message)

    def download_and_restart(self):
        self.setEnabled(False)
        try:
            success = download_stockfish()
        finally:
            self.setEnabled(True)
        if success:
            QMessageBox.information(self, "Stockfish", "Движок скачан. Перезапустите программу.")
        else:
            QMessageBox.warning(
                self, "Stockfish",
                "Не удалось скачать движок. Загрузите Windows x64-версию с stockfishchess.org/download.",
            )


def main():
    app = QApplication(sys.argv)
    engine_exists = os.path.isfile(ENGINE_PATH) and os.path.getsize(ENGINE_PATH) > 10_000
    worker = None
    if engine_exists:
        worker = EngineWorker(ENGINE_PATH, CFG)
    else:
        class DummySignal:
            def connect(self, *_args):
                return None

        class DummyWorker:
            result = DummySignal()
            error = DummySignal()

            def submit(self, *_args):
                return None

            def new_game(self):
                return None

        worker = DummyWorker()

    try:
        overlay = Overlay(worker)
    except RuntimeError as exc:
        print(exc)
        if hasattr(worker, "stop"):
            worker.stop()
            worker.wait(5_000)
        return 1
    overlay.show()
    if engine_exists:
        worker.start()
    if not engine_exists:
        QMessageBox.warning(
            overlay, "Stockfish",
            "Движок не найден. Нажмите «Скачать Stockfish» или положите stockfish.exe рядом со скриптом.",
        )
    exit_code = app.exec_()

    if hasattr(worker, "stop"):
        worker.stop()
        if not worker.wait(max(5_000, CFG["max_think_ms"] + 3_000)):
            worker.terminate()
            worker.wait(1_000)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
