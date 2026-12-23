"""Работа со Stockfish: настройка, прерываемый анализ, перезапуск после падения.

Что исправлено относительно старого кода:
  * ход берётся из настоящего ``bestmove`` движка, а не из первой строки PV
    последнего info (при нескольких потоках они могут расходиться);
  * анализ можно прервать, когда на доске уже другая позиция (раньше программа ждала
    до max_think_ms, и стрелка запаздывала);
  * Stockfish 19 при невалидной позиции печатает «CRITICAL ERROR» и завершает процесс —
    теперь процесс автоматически перезапускается, а не остаётся мёртвым навсегда;
  * один и тот же код используется в main_arrow.py и unsafe_overlay.py (во втором
    движок работал на 1 потоке и 16 МБ хеша — то есть заметно слабее).
"""
from __future__ import annotations

import os
import queue
import threading
import time
from typing import Callable, Optional

import chess
import chess.engine

from chess_state import position_status_text


def format_score(score: Optional[chess.engine.PovScore], turn: bool) -> str:
    if score is None:
        return ""
    rel = score.pov(turn)
    mate = rel.mate()
    if mate is not None:
        return f"мат в {abs(mate)}" if mate > 0 else f"мат против нас в {abs(mate)}"
    cp = rel.score()
    return "" if cp is None else f"{cp / 100:+.2f}"


def engine_options(cfg: dict) -> dict:
    """Параметры UCI из config.json. Максимальная сила: без ограничений Elo, Skill Level 20."""
    threads = int(cfg.get("engine_threads", 0)) or max(1, (os.cpu_count() or 2) - 1)
    hash_mb = int(cfg.get("engine_hash_mb", 512))
    return {
        "Threads": threads,
        "Hash": hash_mb,
        "Skill Level": 20,
        "UCI_LimitStrength": False,
        "MultiPV": 1,
        "Move Overhead": 30,
    }


class EngineSession:
    """Один процесс Stockfish. Не зависит от Qt — удобно тестировать."""

    def __init__(self, path: str, cfg: dict):
        self.path = path
        self.cfg = cfg
        self.engine: Optional[chess.engine.SimpleEngine] = None
        self.game_token = 0
        self.warnings: list[str] = []

    def start(self) -> None:
        self.close()
        self.engine = chess.engine.SimpleEngine.popen_uci(self.path, timeout=20.0)
        wanted = engine_options(self.cfg)
        options = {}
        for name, value in wanted.items():
            opt = self.engine.options.get(name)
            if opt is None:
                continue
            if isinstance(value, int) and not isinstance(value, bool):
                if opt.min is not None:
                    value = max(int(opt.min), value)
                if opt.max is not None:
                    value = min(int(opt.max), value)
            options[name] = value
        try:
            self.engine.configure(options)
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"Не удалось задать настройки движка: {exc}")

    def new_game(self) -> None:
        self.game_token += 1

    def close(self) -> None:
        engine, self.engine = self.engine, None
        if engine is None:
            return
        try:
            engine.quit()
        except Exception:  # noqa: BLE001
            try:
                engine.close()
            except Exception:  # noqa: BLE001
                pass

    def think(self, board: chess.Board, think_ms: int,
              should_abort: Callable[[], bool] = lambda: False):
        """Возвращает (move | None, depth, elapsed_ms, score_text, aborted)."""
        if self.engine is None:
            self.start()
        started = time.monotonic()
        limit = chess.engine.Limit(time=max(0.05, think_ms / 1000.0))
        last_info: dict = {}
        aborted = False
        with self.engine.analysis(board, limit, game=self.game_token) as analysis:
            for info in analysis:
                last_info = {**last_info, **info}
                if should_abort():
                    aborted = True
                    analysis.stop()
                    break
            best = analysis.wait()
        move = best.move if best is not None else None
        if move is None:
            pv = last_info.get("pv") or []
            move = pv[0] if pv else None
        elapsed = int((time.monotonic() - started) * 1000)
        depth = int(last_info.get("depth") or 0)
        return move, depth, elapsed, format_score(last_info.get("score"), board.turn), aborted


try:  # Qt нужен только для окон; ядро выше работает и без него
    from PyQt5.QtCore import QThread, pyqtSignal
except Exception:  # pragma: no cover
    QThread = None


if QThread is not None:
    class EngineWorker(QThread):
        result = pyqtSignal(str, str, int, int, str)  # fen, uci, depth, think_ms, score
        error = pyqtSignal(str)

        def __init__(self, path: str, cfg: dict):
            super().__init__()
            self.path = path
            self.cfg = cfg
            self.q: "queue.Queue" = queue.Queue(maxsize=1)
            self._stop_event = threading.Event()
            self._latest = 0
            self._lock = threading.Lock()
            self._new_game = False

        def submit(self, board: chess.Board, think_ms: int) -> None:
            """board — chess.Board С ИСТОРИЕЙ ХОДОВ (повторы и правило 50 ходов работают)."""
            with self._lock:
                self._latest += 1
                ticket = self._latest
            try:
                while True:
                    self.q.get_nowait()
            except queue.Empty:
                pass
            try:
                self.q.put_nowait((board, int(think_ms), ticket))
            except queue.Full:
                pass

        def new_game(self) -> None:
            with self._lock:
                self._new_game = True

        def run(self) -> None:
            session = EngineSession(self.path, self.cfg)
            try:
                session.start()
                for warning in session.warnings:
                    self.error.emit(warning)
                while not self._stop_event.is_set():
                    try:
                        board, think_ms, ticket = self.q.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    if self._stop_event.is_set():
                        break
                    with self._lock:
                        start_new_game = self._new_game
                        self._new_game = False
                    if start_new_game:
                        session.new_game()
                    self._handle(session, board, think_ms, ticket)
            except Exception as exc:  # noqa: BLE001
                self.error.emit(f"Не удалось запустить Stockfish: {exc}")
            finally:
                session.close()

        def _is_stale(self, ticket: int) -> bool:
            return self._stop_event.is_set() or ticket != self._latest

        def _handle(self, session: EngineSession, board, think_ms, ticket) -> None:
            fen = board.fen()
            if not board.is_valid():
                self.error.emit("Некорректная позиция: " + position_status_text(board))
                return
            if board.is_game_over():
                self.result.emit(fen, "", 0, 0, "")
                return
            for attempt in (1, 2):
                try:
                    move, depth, ms, score, aborted = session.think(
                        board, think_ms, lambda: self._is_stale(ticket))
                    if aborted or self._is_stale(ticket):
                        return  # уже пришла более свежая позиция
                    if move is not None and move not in board.legal_moves:
                        self.error.emit(
                            f"Движок вернул нелегальный ход {move.uci()} — "
                            "позиция в программе не совпадает с реальной, синхронизируй.")
                        return
                    self.result.emit(fen, move.uci() if move else "", depth, ms, score)
                    return
                except (chess.engine.EngineTerminatedError, chess.engine.EngineError) as exc:
                    # Stockfish 19 завершает процесс на неверном вводе — поднимаем заново.
                    if attempt == 2:
                        self.error.emit(f"Stockfish завершился с ошибкой: {exc}")
                        return
                    try:
                        session.start()
                    except Exception as start_exc:  # noqa: BLE001
                        self.error.emit(f"Не удалось перезапустить Stockfish: {start_exc}")
                        return
                except Exception as exc:  # noqa: BLE001
                    self.error.emit(f"Ошибка анализа Stockfish: {exc}")
                    return

        def stop(self) -> None:
            self._stop_event.set()
            try:
                while True:
                    self.q.get_nowait()
            except queue.Empty:
                pass
