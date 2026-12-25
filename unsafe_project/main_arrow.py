# main_arrow.py — Chess Sight

import sys, os, time, ctypes, importlib.util
from ctypes import wintypes

import chess
import mss
import numpy as np

# --- FIX: правильный путь к Qt plugins (только Windows) ---
if sys.platform == "win32":
    _pyqt_spec = importlib.util.find_spec("PyQt5")

    if _pyqt_spec is None or not _pyqt_spec.origin:
        raise ModuleNotFoundError("PyQt5 не найден")

    _pyqt_dir = os.path.dirname(_pyqt_spec.origin)
    _qt_root = os.path.join(_pyqt_dir, "Qt5")
    _qt_plugins = os.path.join(_qt_root, "plugins")
    _qt_platforms = os.path.join(_qt_plugins, "platforms")
    _qwindows = os.path.join(_qt_platforms, "qwindows.dll")

    if not os.path.isfile(_qwindows):
        raise FileNotFoundError(
            f"Не найден Qt Windows plugin: {_qwindows}"
        )

    os.environ["QT_PLUGIN_PATH"] = _qt_plugins
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = _qt_platforms

    _qt_bin = os.path.join(_qt_root, "bin")
    if os.path.isdir(_qt_bin) and hasattr(os, "add_dll_directory"):
        _qt_dll_directory = os.add_dll_directory(_qt_bin)

# --- Основные библиотеки ---
import cv2

from PyQt5.QtCore import Qt, QTimer, QPointF

from PyQt5.QtGui import QPainter, QPen, QColor, QPolygonF, QFont

from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QCheckBox, QComboBox,
)

from board_recognize import (load_templates, recognize_board_report, detect_grid,
                             verify_grid, crop_board)
from config_utils import load_config, save_config
from chess_state import GameTracker
from engine_worker import EngineWorker
from screen_stability import MouseDragGuard
from time_control import (ClockModel, PRESETS, CATEGORY_LIMITS, parse_clock,
                          parse_time_control, format_clock, think_budget_ms)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CFG = load_config(BASE_DIR)
ENGINE_PATH = os.path.join(BASE_DIR, CFG["stockfish_path"])
TEMPLATES_DIR = os.path.join(BASE_DIR, CFG["templates_dir"])


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def try_exclude_capture(widget):
    """Пытается исключить окно из скриншотов (Win10 2004+). Необязательно."""
    try:
        hwnd = int(widget.winId())
        user32 = ctypes.windll.user32
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        return bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))
    except Exception:
        return False


def square_to_pixel(sq, region, orientation):
    x0, y0, w, h = region
    cw, ch = w / 8.0, h / 8.0
    file_ = chess.square_file(sq)
    rank_ = chess.square_rank(sq)
    if orientation == "white":
        px = x0 + (file_ + 0.5) * cw
        py = y0 + (7 - rank_ + 0.5) * ch
    else:
        px = x0 + (7 - file_ + 0.5) * cw
        py = y0 + (rank_ + 0.5) * ch
    return px, py


class ArrowOverlay(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            | Qt.Tool | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        screen = QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("Не удалось определить основной экран.")
        self.setGeometry(screen.geometry())
        self.arrow_uci = None
        self.board_region = CFG["board_region"]
        self.orientation = CFG.get("orientation", "white")

    def set_arrow(self, uci, region, orientation):
        if (self.arrow_uci == uci and self.board_region == region
                and self.orientation == orientation):
            return
        self.arrow_uci = uci
        self.board_region = region
        self.orientation = orientation
        self.update()

    def paintEvent(self, e):
        if not self.arrow_uci or len(self.arrow_uci) < 4:
            return
        if not self.board_region or self.board_region[2] <= 0:
            return
        try:
            from_sq = chess.parse_square(self.arrow_uci[0:2])
            to_sq = chess.parse_square(self.arrow_uci[2:4])
        except Exception:
            return
        x1, y1 = square_to_pixel(from_sq, self.board_region, self.orientation)
        x2, y2 = square_to_pixel(to_sq, self.board_region, self.orientation)
        dx, dy = x2 - x1, y2 - y1
        length = (dx * dx + dy * dy) ** 0.5
        if length < 1:
            return
        cell = self.board_region[2] / 8.0
        head_len = min(cell * 0.38, length * 0.4)
        ux, uy = dx / length, dy / length
        ex, ey = x2 - ux * head_len, y2 - uy * head_len
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(0, 220, 80, 210)
        pen = QPen(color, max(6, int(cell * 0.11)),
                   Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(x1, y1), QPointF(ex, ey))
        px, py = -uy, ux
        head_w = head_len * 0.55
        tip = QPointF(x2, y2)
        left = QPointF(ex + px * head_w, ey + py * head_w)
        right = QPointF(ex - px * head_w, ey - py * head_w)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([tip, left, right]))


class Control(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setWindowTitle("Stockfish Auto Arrow")

        # контроль времени и модель моих часов (нужны уже при построении интерфейса)
        self.tc = parse_time_control(CFG.get("time_control", "none"))
        self.clock = ClockModel(self.tc)
        self.last_plies = 0                 # сколько полуходов принёс последний кадр

        # Ставим окно СБОКУ от доски, чтобы не перекрывать её
        rx, ry, rw, rh = CFG["board_region"]
        screen = QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("Не удалось определить основной экран.")
        scr = screen.availableGeometry()
        w, h = 360, 520
        x = rx + rw + 20
        if x + w > scr.right() + 1:
            x = max(scr.left() + 10, rx - w - 20)
        y = max(scr.top() + 20, ry)
        if y + h > scr.bottom() + 1:
            y = max(scr.top() + 10, scr.bottom() - h - 10)
        self.setGeometry(x, y, w, h)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        self.status = QLabel("Готов")
        self.status.setStyleSheet("color:#0a7a0a; font-weight:bold;")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.move_lbl = QLabel("Ход: —")
        self.move_lbl.setFont(QFont("Consolas", 20, QFont.Bold))
        lay.addWidget(self.move_lbl)
        self.info_lbl = QLabel("глубина — | время —")
        self.info_lbl.setWordWrap(True)
        lay.addWidget(self.info_lbl)

        row = QHBoxLayout()
        self.fen_edit = QLineEdit()
        self.fen_edit.setPlaceholderText("Полный FEN (с рокировками) — для старта с середины партии")
        btn_fen = QPushButton("→")
        btn_fen.setFixedWidth(30)
        btn_fen.clicked.connect(self.analyze_manual)
        row.addWidget(self.fen_edit)
        row.addWidget(btn_fen)
        lay.addLayout(row)

        # --- контроль времени: от типа партии зависит, сколько думать над ходом ---
        lay.addWidget(QLabel("Контроль времени (тип партии):"))
        self.tc_combo = QComboBox()
        self.tc_combo.setEditable(True)
        self.tc_combo.setToolTip("Выберите из списка или впишите свой формат: 7+2, 20, 45+15")
        for label, _spec in PRESETS:
            self.tc_combo.addItem(label)
        self.tc_combo.setCurrentText(self._tc_label(self.tc))
        self.tc_combo.activated.connect(lambda _i: self.on_tc_entered())
        self.tc_combo.lineEdit().editingFinished.connect(self.on_tc_entered)
        lay.addWidget(self.tc_combo)
        self.clock_lbl = QLabel("")
        self.clock_lbl.setWordWrap(True)
        lay.addWidget(self.clock_lbl)
        clock_row = QHBoxLayout()
        self.clock_edit = QLineEdit()
        self.clock_edit.setPlaceholderText("мои часы сейчас, мм:сс")
        btn_clock = QPushButton("Задать часы")
        btn_clock.clicked.connect(self.set_clock_clicked)
        self.clock_edit.returnPressed.connect(self.set_clock_clicked)
        clock_row.addWidget(self.clock_edit)
        clock_row.addWidget(btn_clock)
        lay.addLayout(clock_row)

        self.auto_cb = QCheckBox("Авто-сканирование")
        self.auto_cb.stateChanged.connect(self.toggle_auto)
        lay.addWidget(self.auto_cb)

        row2 = QHBoxLayout()
        btn_scan = QPushButton("Сканировать сейчас")
        btn_scan.clicked.connect(self.scan_once)
        btn_clear = QPushButton("Убрать стрелку")
        btn_clear.clicked.connect(self.clear_arrow)
        row2.addWidget(btn_scan)
        row2.addWidget(btn_clear)
        lay.addLayout(row2)

        btn_my = QPushButton("Сейчас МОЙ ход")
        btn_my.clicked.connect(self.resync_my_turn)
        lay.addWidget(btn_my)
        btn_opp = QPushButton("Сейчас ход СОПЕРНИКА")
        btn_opp.clicked.connect(self.resync_opp_turn)
        lay.addWidget(btn_opp)
        btn_dbg = QPushButton("Сохранить скрин + FEN (отладка)")
        btn_dbg.clicked.connect(lambda: self.save_debug(False))
        lay.addWidget(btn_dbg)

        self.overlay = None
        self.worker = None
        self.templates = {}
        self.tracker = GameTracker()       # настоящее состояние партии
        self.unknown_count = 0             # подряд кадров, не связанных с легальным ходом
        self.fail_count = 0                # подряд кадров, где доска не распознана
        self.turn = chess.WHITE
        self.my_color = chess.WHITE if CFG.get("my_color", "white") == "white" \
            else chess.BLACK
        self.orientation = CFG.get("orientation", "white")
        self.pending_fen = None
        self.pending_board = None
        self.manual_pending = False
        self.shown_uci = None
        self.result_cache = {}             # полный FEN -> (uci, depth, ms, score, san)
        self.sct = (mss.MSS if hasattr(mss, "MSS") else mss.mss)()
        self.last_shot = None
        self.last_problems = []
        self.capture_excluded = False      # окна не попадают в скриншот (Win10 2004+)
        self.region = list(CFG["board_region"])   # точная область доски (уточняется сама)
        self.saved_region = list(CFG["board_region"])
        self.drag_guard = MouseDragGuard()

        self.cand_time = time.monotonic()   # когда впервые увидели текущую позицию-кандидата
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.refresh_clock_label)
        self.clock_timer.setInterval(500)
        self.clock_timer.start()

        # дебаунс позиции: принимаем только если 2 скана подряд совпали
        self.cand_fen = None
        self.cand_board = None
        self.cand_hits = 0

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.scan_once)
        self.timer.setInterval(CFG.get("auto_interval_ms", 500))
        # быстрый опрос мыши: пока тащим фигуру, доску не сканируем
        self.mouse_timer = QTimer(self)
        self.mouse_timer.timeout.connect(self.drag_guard.poll)
        self.mouse_timer.setInterval(20)
        self.mouse_timer.start()

    def setup(self, overlay, worker, templates, capture_excluded=False):
        self.overlay = overlay
        self.worker = worker
        self.templates = templates
        self.capture_excluded = capture_excluded
        self.worker.result.connect(self.on_result)
        self.worker.error.connect(self.on_engine_error)
        self.worker.start()
        self.refresh_clock_label()
        if len(self.templates) == 12:
            self.auto_cb.setChecked(True)
            self.timer.start()
        else:
            self.status.setText(
                f"Шаблонов фигур: {len(self.templates)}/12 — папка templates повреждена.")

    def toggle_auto(self, state):
        if state == Qt.Checked:
            if len(self.templates) == 12:
                self.timer.start()
            else:
                self.auto_cb.setChecked(False)
                self.status.setText("Нужны все 12 шаблонов в папке templates.")
        else:
            self.timer.stop()

    def on_engine_error(self, message):
        self.status.setText(message)

    # ------------------------------------------------------------------
    # Захват и распознавание
    # ------------------------------------------------------------------
    def _grab(self, left, top, width, height):
        if not self.capture_excluded and self.overlay is not None and self.overlay.isVisible():
            # Окно со стрелкой попало бы в кадр — на миг прячем его
            self.overlay.hide()
            QApplication.processEvents()
            time.sleep(0.03)
            try:
                shot = self.sct.grab({"left": left, "top": top, "width": width, "height": height})
            finally:
                self.overlay.show()
        else:
            shot = self.sct.grab({"left": left, "top": top, "width": width, "height": height})
        return np.asarray(shot)[:, :, :3].copy()

    def capture_board(self):
        """Возвращает chess.Board или None. Причина неудачи — в self.last_problems."""
        self.last_problems = []
        region = self.region
        if not region or region[2] <= 0 or region[3] <= 0:
            self.last_problems = ["board_region не задан"]
            return None
        if len(self.templates) != 12:
            self.last_problems = [f"нужны все 12 шаблонов (сейчас {len(self.templates)})"]
            return None

        if not self.capture_excluded and self.isVisible():
            g = self.frameGeometry()
            if (g.x() < region[0] + region[2] and g.x() + g.width() > region[0]
                    and g.y() < region[1] + region[3] and g.y() + g.height() > region[1]):
                self.last_problems = ["Окно программы перекрывает доску — отодвиньте его в сторону"]
                return None

        mon = self.sct.monitors[0]
        pad = int(max(region[2], region[3]) / 8 * 0.5)
        left = max(mon["left"], region[0] - pad)
        top = max(mon["top"], region[1] - pad)
        right = min(mon["left"] + mon["width"], region[0] + region[2] + pad)
        bottom = min(mon["top"] + mon["height"], region[1] + region[3] + pad)
        if right - left < 64 or bottom - top < 64:
            self.last_problems = ["область доски вне экрана"]
            return None
        try:
            frame = self._grab(left, top, right - left, bottom - top)
        except Exception as e:  # noqa: BLE001
            self.last_problems = [f"захват: {e}"]
            return None
        if frame.size == 0:
            self.last_problems = ["захват вернул пустое изображение"]
            return None

        # Точная сетка доски: сначала быстрая проверка прежней, иначе поиск заново
        hint = (region[0] - left, region[1] - top, int(region[2]))
        grid = None
        if verify_grid(frame, hint) >= 0.8:
            grid = hint
        else:
            found = detect_grid(frame, expected_cell=region[2] / 8.0)
            if found is not None and found[3] >= 0.75:
                grid = found[:3]
        if grid is None:
            self.last_problems = ["не вижу доску в выбранной области (перекалибруйте: calibrate.py)"]
            return None
        crop = crop_board(frame, grid)
        if crop is None:
            self.last_problems = ["доска выходит за пределы области — перекалибруйте"]
            return None
        new_region = [left + grid[0], top + grid[1], grid[2], grid[2]]
        if new_region != self.region:
            self.region = new_region
            self._persist_region()
        self.last_shot = crop

        board, problems = recognize_board_report(crop, self.templates, self.orientation)
        self.last_problems = problems
        return board

    def _persist_region(self):
        """Сохраняем уточнённую область доски, чтобы не искать её при каждом запуске."""
        CFG["board_region"] = list(self.region)
        if any(abs(a - b) > 1 for a, b in zip(self.region, self.saved_region)):
            try:
                disk = load_config(BASE_DIR)      # на диск пишем только область доски
                disk["board_region"] = list(self.region)
                save_config(BASE_DIR, disk)
                self.saved_region = list(self.region)
            except (OSError, RuntimeError):
                pass

    def _maybe_flip_orientation(self, board):
        """Если на экране «перевёрнутая» стартовая позиция — мы играем чёрными (и наоборот)."""
        rotated = board.transform(chess.flip_vertical).transform(chess.flip_horizontal)
        if rotated.board_fen() != chess.STARTING_BOARD_FEN:
            return None
        self._apply_orientation_flip()
        return rotated

    def _apply_orientation_flip(self):
        self.orientation = "black" if self.orientation == "white" else "white"
        self.my_color = chess.BLACK if self.orientation == "black" else chess.WHITE
        CFG["orientation"] = self.orientation
        CFG["my_color"] = "black" if self.my_color == chess.BLACK else "white"

    # ------------------------------------------------------------------
    # Контроль времени
    # ------------------------------------------------------------------
    @staticmethod
    def _tc_label(tc):
        if tc is None:
            return PRESETS[0][0]
        for label, spec in PRESETS:
            if spec != "none" and parse_time_control(spec) == tc:
                return label
        return tc.spec

    def _persist_setting(self, key, value):
        """Сохраняет одну настройку в config.json (остальное берётся с диска как есть)."""
        CFG[key] = value
        try:
            disk = load_config(BASE_DIR)
            disk[key] = value
            save_config(BASE_DIR, disk)
        except (OSError, RuntimeError):
            pass

    def on_tc_entered(self):
        text = self.tc_combo.currentText()
        try:
            tc = parse_time_control(text)
        except ValueError as exc:
            self.status.setText(f"Контроль времени: {exc}")
            self.tc_combo.setCurrentText(self._tc_label(self.tc))
            return
        if tc == self.tc:
            return
        self.tc = tc
        self.clock.set_time_control(tc)
        if self.tracker.board is not None and len(self.tracker.board.move_stack) >= 2:
            self.clock.mark_midgame()      # переключили на ходу партии — первый ход уже не «бесплатный»
        self.tc_combo.setCurrentText(self._tc_label(tc))
        self._persist_setting("time_control", tc.spec if tc else "none")
        self.result_cache.clear()
        self.status.setText("Контроль времени: " + (self.tc.describe() if self.tc else "без часов"))
        self.refresh_clock_label()

    def set_clock_clicked(self):
        if self.tc is None:
            self.status.setText("Сначала выберите контроль времени (сейчас: без часов).")
            return
        try:
            seconds = parse_clock(self.clock_edit.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.clock.set_remaining(seconds)
        self.clock_edit.clear()
        self.result_cache.clear()
        self.refresh_clock_label()
        self.status.setText(f"Мои часы: {format_clock(seconds)}")

    def refresh_clock_label(self):
        if self.tc is None:
            lo, hi = CFG.get("min_think_ms", 1500), CFG.get("max_think_ms", 6000)
            self.clock_lbl.setText(f"Без часов: думаю {lo / 1000:g}–{hi / 1000:g} с на ход")
            return
        caps = CFG.get("think_caps_ms")
        cap = (caps or {}).get(self.tc.category, CATEGORY_LIMITS[self.tc.category]["cap_ms"])
        left = format_clock(self.clock.current_remaining())
        self.clock_lbl.setText(f"{self.tc.describe(cap)}\nМои часы (по расчёту): {left}")

    # ------------------------------------------------------------------
    # Состояние партии
    # ------------------------------------------------------------------
    def on_state_changed(self):
        """Вызывается, когда tracker.board обновился (ход сделан или выполнена синхронизация)."""
        board = self.tracker.board
        self.turn = board.turn
        if board.is_game_over():
            self.clock.turn_end(self.cand_time)
            self.clear_arrow_text("Партия окончена")
            return
        if self.turn == self.my_color:
            if self.last_plies >= 2:
                # между кадрами прошли мой ход И ответ соперника (быстрый бот): закрываем мой ход
                self.clock.turn_end(self.cand_time)
            self.last_plies = 0
            self.clock.turn_begin(self.cand_time)     # мои часы пошли с момента появления позиции
            self.analyze_board(board.copy())
        else:
            self.clock.turn_end(self.cand_time)       # я сходил — списываем время, +инкремент
            self.clear_arrow_text("Ход соперника")

    def scan_once(self):
        if self.drag_guard.should_suppress():
            return  # фигуру тащат мышью — картинка недостоверна
        board = self.capture_board()
        if board is None:
            self.fail_count += 1
            msg = self.last_problems[0] if self.last_problems else "не распознал"
            if len(self.last_problems) > 1:
                msg += f" (+ещё {len(self.last_problems) - 1})"
            self.status.setText(msg)
            # Короткие сбои (анимация, подсказки ходов) не трогаем стрелку; затяжной сбой — прячем
            if self.fail_count >= 6 and self.shown_uci:
                self.clear_arrow_text("Не вижу доску…")
            return
        self.fail_count = 0

        # если мы играем за чёрных, а в настройках стоит white (или наоборот) — определяем сами
        start_fen = chess.STARTING_BOARD_FEN
        if board.board_fen() != start_fen:
            rotated = self._maybe_flip_orientation(board)
            if rotated is not None:
                board = rotated
                self.cand_fen = None
                self.cand_hits = 0
                self.status.setText(f"Вижу доску со стороны {self.orientation} — переключился")

        fen = board.board_fen()
        # дебаунс: ждём второго совпадения, чтобы не ловить анимации/блики
        if fen == self.cand_fen:
            self.cand_hits += 1
        else:
            self.cand_fen = fen
            self.cand_board = board.copy()
            self.cand_hits = 1
            self.cand_time = time.monotonic()    # момент, когда позиция впервые появилась на экране
        if self.cand_hits < 2:
            return
        board = self.cand_board.copy()

        # Новая партия: на экране стартовая расстановка, а в памяти — другая (или ничего).
        if board.board_fen() == start_fen:
            if self.tracker.board is None:
                self._new_game()
                return
            if self.tracker.board.board_fen() != start_fen:
                # Может быть и легальным возвратом в исходную расстановку — сначала проверим ходы
                if self.tracker.update(board, max_plies=2) == "moved":
                    self.unknown_count = 0
                    self.on_state_changed()
                else:
                    self._new_game()
                return

        if self.tracker.board is None:
            # Пришли сразу после первого хода бота — стартовую позицию мы не видели
            if self._try_recover_new_game(board):
                return
            self.status.setText(
                "Не стартовая позиция — нажми «Сейчас МОЙ/СОПЕРНИКА» или вставь полный FEN")
            return

        plies_before = len(self.tracker.board.move_stack)
        result = self.tracker.update(board, max_plies=2)
        self.last_plies = len(self.tracker.board.move_stack) - plies_before

        if result == "same":
            self.unknown_count = 0
            # Стрелка могла пропасть (сбой кадра) — вернём её, если сейчас наш ход
            if (self.turn == self.my_color and self.pending_fen is None
                    and not self.shown_uci and not self.tracker.board.is_game_over()):
                self.on_state_changed()
            return

        if result == "unknown":
            # Кадр нельзя объяснить легальными ходами: либо ошибка распознавания,
            # либо пропущено больше 2 ходов. Состояние НЕ портим и ничего не угадываем.
            # Самая частая причина — началась НОВАЯ партия, а стартовую расстановку мы не успели
            # увидеть (бот сходил первым). Позиция в 1–3 ходах от старта => начинаем заново.
            if self._try_recover_new_game(board):
                return
            self.unknown_count += 1
            if self.unknown_count >= 3 and self.shown_uci:
                self.clear_arrow_text("Жду корректный кадр…")
            if self.unknown_count >= 5:
                self.status.setText(
                    "Нет связи с партией — нажми «Сейчас МОЙ/СОПЕРНИКА» (скрин сохранён)")
                if self.unknown_count == 5:
                    self.save_debug(True)
            else:
                self.status.setText("Жду корректный кадр…")
            return

        self.unknown_count = 0
        self.on_state_changed()

    def _new_game(self):
        self.tracker.reset_standard()
        self._after_new_game()

    def _after_new_game(self):
        self.last_plies = 0
        self.result_cache.clear()
        self.unknown_count = 0
        self.clock.new_game()
        if self.worker:
            self.worker.new_game()
        self.on_state_changed()

    def _try_recover_new_game(self, board):
        """Позиция в 1–3 ходах от стартовой => партия началась заново. Заодно ловит игру чёрными."""
        rotated = board.transform(chess.flip_vertical).transform(chess.flip_horizontal)
        for candidate, flipped in ((board, False), (rotated, True)):
            if self.tracker.recover_new_game(candidate):
                if flipped:
                    self._apply_orientation_flip()
                self.cand_fen = candidate.board_fen()
                self.cand_board = candidate.copy()
                self.cand_hits = 2
                self._after_new_game()
                self.status.setText("Новая партия — начал заново")
                return True
        return False

    def analyze_board(self, board):
        fen = board.fen()
        cached = self.result_cache.get(fen)
        self.pending_fen = fen
        self.pending_board = board
        self.manual_pending = False
        if cached:
            self.on_result(fen, *cached[:4])
            return
        self.move_lbl.setText("… думаю …")
        self.info_lbl.setText("…")
        self.status.setText("думаю…")
        self.worker.submit(board, self.dynamic_time(board))

    def _resync(self, turn):
        board = self.capture_board()
        if board is None:
            self.status.setText(self.last_problems[0] if self.last_problems else "не распознал")
            return
        try:
            self.tracker.reset_from_detected(board, turn)
        except ValueError as exc:
            self.status.setText(f"Позиция невалидна для этой очереди хода: {exc}")
            return
        self.cand_fen = board.board_fen()
        self.cand_board = board.copy()
        self.cand_hits = 2
        self.cand_time = time.monotonic()
        self.unknown_count = 0
        self.result_cache.clear()
        self.clock.mark_midgame()           # подключились в середине партии
        self.clock.turn_started = None
        self.last_plies = 0
        self.on_state_changed()

    def resync_my_turn(self):
        self._resync(self.my_color)

    def resync_opp_turn(self):
        self._resync(not self.my_color)

    def dynamic_time(self, board):
        """Время на ход. Без часов — по config.json; с часами — по типу партии и остатку времени."""
        return think_budget_ms(
            self.tc,
            self.clock.current_remaining(),
            board,
            human_delay_ms=CFG.get("human_delay_ms", 700),
            untimed_range=(CFG.get("min_think_ms", 1500), CFG.get("max_think_ms", 6000)),
            caps=CFG.get("think_caps_ms"),
        )

    def analyze_manual(self):
        fen = self.fen_edit.text().strip()
        if not fen:
            return
        try:
            self.tracker.reset_from_fen(fen)   # проверяет is_valid() и бросает ValueError
        except Exception as e:
            self.status.setText(f"FEN: {e}")
            return
        b = self.tracker.board.copy()
        self.turn = b.turn
        self.unknown_count = 0
        self.pending_fen = b.fen()
        self.pending_board = b
        self.manual_pending = True
        self.result_cache.clear()
        self.status.setText("думаю (вручную)…")
        self.worker.submit(b, self.dynamic_time(b))

    def clear_arrow(self):
        self.clear_arrow_text("—")

    def clear_arrow_text(self, msg):
        self.pending_fen = None
        self.pending_board = None
        self.manual_pending = False
        self.shown_uci = None
        if self.overlay:
            self.overlay.set_arrow(None, self.region, self.orientation)
        self.move_lbl.setText("Ход: —")
        self.info_lbl.setText(msg)
        self.status.setText(msg)

    def save_debug(self, silent=False):
        arr = self.last_shot
        if arr is None:
            self.capture_board()
            arr = self.last_shot
        lines = []
        if arr is not None:
            debug_image_path = os.path.join(BASE_DIR, "debug_capture.png")
            if not cv2.imwrite(debug_image_path, arr):
                self.status.setText("не удалось сохранить debug_capture.png")
            b, problems = recognize_board_report(arr, self.templates, self.orientation)
            if b is not None:
                lines.append(b.fen())
                lines.append(str(b))
            else:
                lines.append("BOARD NOT RECOGNIZED")
                lines.extend(problems)
            if self.tracker.board is not None:
                lines.append("TRACKED: " + self.tracker.board.fen())
                lines.append("MOVES: " + " ".join(
                    m.uci() for m in self.tracker.board.move_stack))
        else:
            lines.append("NO CAPTURE")
        with open(os.path.join(BASE_DIR, "debug_fen.txt"), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(lines))
        print("DEBUG:\n" + "\n".join(lines))
        if not silent:
            self.status.setText("debug_capture.png / debug_fen.txt сохранены")

    def on_result(self, fen, uci, depth, ms, score=""):
        if fen != self.pending_fen:
            return
        if not self.manual_pending and self.turn != self.my_color:
            self.clear_arrow_text("Ход соперника")
            return
        self.manual_pending = False
        if not uci:
            self.status.setText("нет хода / конец")
            return
        san = uci
        board = self.pending_board
        if board is not None:
            try:
                san = board.san(chess.Move.from_uci(uci))
            except Exception:  # noqa: BLE001
                pass
        self.result_cache[fen] = (uci, depth, ms, score)
        self.move_lbl.setText(f"Ход: {san}")
        extra = f" | оценка {score}" if score else ""
        self.info_lbl.setText(f"{uci} | глубина {depth} | {ms} мс{extra}")
        self.status.setText("готово")
        self.shown_uci = uci
        if self.overlay:
            self.overlay.set_arrow(uci, self.region, self.orientation)


def main():
    enable_dpi_awareness()
    app = QApplication(sys.argv)
    if not os.path.isfile(ENGINE_PATH) or os.path.getsize(ENGINE_PATH) < 10_000:
        print("Stockfish не найден или файл движка повреждён:", ENGINE_PATH)
        sys.exit(1)

    templates = load_templates(TEMPLATES_DIR)
    if len(templates) != 12:
        print(f"ВНИМАНИЕ: найдено шаблонов {len(templates)}/12 в {TEMPLATES_DIR}")

    worker = EngineWorker(ENGINE_PATH, CFG)
    overlay = ArrowOverlay()
    overlay.show()
    control = Control()
    QApplication.processEvents()

    # Исключаем окна из захвата экрана. Если система это не поддерживает, программа
    # на мгновение прячет стрелку на время снимка (см. Control._grab).
    excluded = try_exclude_capture(overlay)
    try_exclude_capture(control)
    control.setup(overlay, worker, templates, capture_excluded=excluded)
    control.show()
    QApplication.processEvents()
    try_exclude_capture(control)

    code = app.exec_()
    worker.stop()
    shutdown_timeout = max(5_000, CFG["max_think_ms"] + 3_000)
    if not worker.wait(shutdown_timeout):
        print("Предупреждение: движок не завершился штатно за отведённое время.")
        worker.terminate()
        worker.wait(1_000)
    sys.exit(code)


if __name__ == "__main__":
    main()
