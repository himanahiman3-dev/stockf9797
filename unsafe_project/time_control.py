"""Адаптивный лимит анализа Stockfish для выбранного контроля времени."""
from __future__ import annotations


TIME_CONTROL_PRESETS = (
    ("Bullet 1+0", 1, 0),
    ("Bullet 2+1", 2, 1),
    ("Blitz 3+0", 3, 0),
    ("Blitz 3+2", 3, 2),
    ("Blitz 5+0", 5, 0),
    ("Rapid 10+0", 10, 0),
    ("Rapid 10+5", 10, 5),
    ("Rapid 15+10", 15, 10),
    ("Rapid 30+0", 30, 0),
    ("Classical 60+30", 60, 30),
    ("Classical 90+30", 90, 30),
)


def _validate_control(initial_minutes: int, increment_seconds: int) -> None:
    if isinstance(initial_minutes, bool) or not isinstance(initial_minutes, int):
        raise ValueError("Начальное время должно быть целым числом минут.")
    if not 1 <= initial_minutes <= 180:
        raise ValueError("Начальное время должно быть в диапазоне 1..180 минут.")
    if isinstance(increment_seconds, bool) or not isinstance(increment_seconds, int):
        raise ValueError("Добавление должно быть целым числом секунд.")
    if not 0 <= increment_seconds <= 120:
        raise ValueError("Добавление должно быть в диапазоне 0..120 секунд.")


def classify_time_control(initial_minutes: int, increment_seconds: int) -> str:
    """Возвращает понятное название темпа по стартовому времени."""
    _validate_control(initial_minutes, increment_seconds)
    if initial_minutes <= 2:
        return "Bullet"
    if initial_minutes <= 10:
        return "Blitz"
    if initial_minutes <= 60:
        return "Rapid"
    return "Classical"


def calculate_think_time_ms(
    board,
    initial_minutes: int,
    increment_seconds: int,
    *,
    min_think_ms: int = 150,
    max_think_ms: int = 6000,
) -> int:
    """Рассчитывает бюджет анализа одного хода.

    Средний бюджет оценивается по 40 ходам партии с учётом добавления.
    В сложных позициях движок получает больше времени, в дебюте и при
    большом числе простых вариантов — меньше. Это стартовый контроль,
    а не чтение текущих секунд на часах в реальном времени.
    """
    _validate_control(initial_minutes, increment_seconds)

    if isinstance(min_think_ms, bool) or not isinstance(min_think_ms, int) or min_think_ms < 1:
        raise ValueError("min_think_ms должен быть положительным целым числом.")
    if isinstance(max_think_ms, bool) or not isinstance(max_think_ms, int) or max_think_ms < min_think_ms:
        raise ValueError("max_think_ms должен быть целым числом не меньше min_think_ms.")

    legal_count = board.legal_moves.count()
    if legal_count == 0:
        return 0
    if legal_count == 1:
        return min(300, max_think_ms)

    estimated_seconds_per_move = (
        initial_minutes * 60 + increment_seconds * 30
    ) / 40.0
    soft_budget_ms = estimated_seconds_per_move * 220.0
    hard_cap_ms = min(max_think_ms, max(min_think_ms, estimated_seconds_per_move * 320.0))

    piece_count = len(board.piece_map())
    if board.is_check():
        soft_budget_ms *= 1.35
    elif legal_count <= 3:
        soft_budget_ms *= 1.20
    elif piece_count <= 10:
        soft_budget_ms *= 1.15
    elif board.fullmove_number <= 6 and piece_count >= 28:
        soft_budget_ms *= 0.75
    elif legal_count >= 35:
        soft_budget_ms *= 0.90

    return int(round(max(min_think_ms, min(hard_cap_ms, soft_budget_ms))))
