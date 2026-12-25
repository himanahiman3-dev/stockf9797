"""Контроль времени: сколько думать над ходом в зависимости от типа партии и остатка на часах.

Без Qt и без движка — чистая логика, которую легко тестировать.

Как это работает
----------------
* Пользователь задаёт контроль времени ("5+3" = 5 минут + 3 секунды за ход, "10", "90+30"
  или "none" — без часов, например бот / анализ).
* Оценка длительности = основное время + 40 * инкремент. Категории как на Chess.com:
  пуля (< 3 мин), блиц (< 10), рапид (< 60), классика (от часа и дольше).
* ClockModel сама ведёт МОИ часы: вычитает время, которое прошло от появления позиции
  на экране до моего хода, и прибавляет инкремент. Часы можно поправить вручную.
* think_budget_ms() считает, сколько миллисекунд отдать движку на ход: «остаток / ожидаемое
  число оставшихся ходов + инкремент − время на то, чтобы сделать ход рукой», умножает на
  сложность позиции и ограничивает потолком категории и 40 % остатка часов.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Optional

import chess

BULLET, BLITZ, RAPID, CLASSICAL = "bullet", "blitz", "rapid", "classical"

CATEGORY_NAMES = {
    BULLET: "Пуля", BLITZ: "Блиц", RAPID: "Рапид", CLASSICAL: "Классика",
}

# потолок и минимум времени на ход (мс) для каждой категории
CATEGORY_LIMITS = {
    BULLET: {"cap_ms": 1500, "floor_ms": 80},
    BLITZ: {"cap_ms": 6000, "floor_ms": 250},
    RAPID: {"cap_ms": 15000, "floor_ms": 800},
    CLASSICAL: {"cap_ms": 60000, "floor_ms": 2000},
}

PRESETS = (
    ("Без часов (бот / анализ)", "none"),
    ("Пуля 1+0", "1+0"),
    ("Пуля 2+1", "2+1"),
    ("Блиц 3+0", "3+0"),
    ("Блиц 3+2", "3+2"),
    ("Блиц 5+0", "5+0"),
    ("Блиц 5+3", "5+3"),
    ("Рапид 10+0", "10+0"),
    ("Рапид 10+5", "10+5"),
    ("Рапид 15+10", "15+10"),
    ("Рапид 30+0", "30+0"),
    ("Классика 60+0", "60+0"),
    ("Классика 90+30", "90+30"),
)

MAX_BASE_MIN = 360.0
MAX_INC_SEC = 180.0


@dataclass(frozen=True)
class TimeControl:
    base_s: float
    inc_s: float

    @property
    def category(self) -> str:
        estimate = self.base_s + 40.0 * self.inc_s
        if estimate < 180:
            return BULLET
        if estimate < 600:
            return BLITZ
        if estimate < 3600:
            return RAPID
        return CLASSICAL

    @property
    def spec(self) -> str:
        base = self.base_s / 60.0
        base_text = f"{base:g}"
        return f"{base_text}+{self.inc_s:g}"

    def describe(self, cap_ms: Optional[int] = None) -> str:
        cap = CATEGORY_LIMITS[self.category]["cap_ms"] if cap_ms is None else cap_ms
        return f"{CATEGORY_NAMES[self.category]} {self.spec} · до {cap / 1000:g} с на ход"


_NONE_WORDS = ("none", "no", "off", "без", "нет", "бот", "анализ", "-", "")
_PAIR = re.compile(r"(\d+(?:[.,]\d+)?)\s*[+|/]\s*(\d+(?:[.,]\d+)?)")
_SINGLE = re.compile(r"(\d+(?:[.,]\d+)?)")


def parse_time_control(text: Optional[str]) -> Optional[TimeControl]:
    """'5+3' -> TimeControl(300, 3); 'none' / 'без часов' / '' -> None (без часов).

    Принимает и подписи из списка («Блиц 5+3»). Бросает ValueError при неверном формате.
    """
    raw = (text or "").strip().lower()
    if raw.startswith(_NONE_WORDS[1:-1]) or raw in _NONE_WORDS:
        return None
    match = _PAIR.search(raw)
    if match:
        base_min = float(match.group(1).replace(",", "."))
        inc = float(match.group(2).replace(",", "."))
    else:
        single = _SINGLE.search(raw)
        if not single:
            raise ValueError("формат контроля времени: 5+3 (минуты+секунды), 10 или «без часов»")
        base_min, inc = float(single.group(1).replace(",", ".")), 0.0
    if not 0.25 <= base_min <= MAX_BASE_MIN:
        raise ValueError(f"основное время должно быть от 0.25 до {MAX_BASE_MIN:g} минут")
    if not 0.0 <= inc <= MAX_INC_SEC:
        raise ValueError(f"инкремент должен быть от 0 до {MAX_INC_SEC:g} секунд")
    return TimeControl(base_s=base_min * 60.0, inc_s=inc)


def parse_clock(text: str) -> float:
    """'2:30' -> 150.0, '90' -> 90.0 (секунды), '1:02:03' -> 3723.0. ValueError при ошибке."""
    parts = (text or "").strip().replace(",", ".").split(":")
    if not 1 <= len(parts) <= 3 or any(not p.strip() for p in parts):
        raise ValueError("время часов: мм:сс, например 2:30")
    try:
        numbers = [float(p) for p in parts]
    except ValueError as exc:
        raise ValueError("время часов: мм:сс, например 2:30") from exc
    if any(n < 0 for n in numbers):
        raise ValueError("время не может быть отрицательным")
    seconds = 0.0
    for n in numbers:
        seconds = seconds * 60.0 + n
    return seconds


def format_clock(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class ClockModel:
    """Модель МОИХ часов. Часы соперника движку не нужны.

    Первый ход каждой стороны в онлайн-партиях часы не расходуют, поэтому мой первый ход
    в партии «бесплатный»: время не вычитается и инкремент не добавляется.
    """

    def __init__(self, tc: Optional[TimeControl], now: Callable[[], float] = time.monotonic):
        self.tc = tc
        self._now = now
        self.remaining_s = tc.base_s if tc else 0.0
        self.turn_started: Optional[float] = None
        self.moves_made = 0

    def set_time_control(self, tc: Optional[TimeControl]) -> None:
        self.tc = tc
        self.new_game()

    def new_game(self) -> None:
        self.remaining_s = self.tc.base_s if self.tc else 0.0
        self.turn_started = None
        self.moves_made = 0

    def set_remaining(self, seconds: float) -> None:
        """Ручная поправка часов: с этого момента партия считается идущей (ход не «бесплатный»)."""
        self.remaining_s = max(0.0, float(seconds))
        if self.turn_started is not None:
            self.turn_started = self._now()
        self.moves_made = max(self.moves_made, 2)

    def mark_midgame(self) -> None:
        """Подключились в середине партии: первый ход уже не бесплатный."""
        self.moves_made = max(self.moves_made, 2)

    @property
    def _free_move(self) -> bool:
        return self.moves_made == 0

    def turn_begin(self, at: Optional[float] = None) -> None:
        if self.turn_started is None:
            self.turn_started = self._now() if at is None else at

    def turn_end(self, at: Optional[float] = None) -> None:
        """Я сходил: списываем время хода и добавляем инкремент."""
        if self.turn_started is None:
            return
        end = self._now() if at is None else at
        if self.tc and not self._free_move:
            self.remaining_s = max(0.0, self.remaining_s - max(0.0, end - self.turn_started)
                                   + self.tc.inc_s)
        self.turn_started = None
        self.moves_made += 1

    def current_remaining(self, at: Optional[float] = None) -> float:
        """Остаток с учётом уже идущего хода."""
        if not self.tc:
            return 0.0
        if self.turn_started is None or self._free_move:
            return self.remaining_s
        now = self._now() if at is None else at
        return max(0.0, self.remaining_s - max(0.0, now - self.turn_started))


def _complexity(board: chess.Board) -> float:
    """Во сколько раз больше/меньше «среднего» стоит думать над этой позицией."""
    pieces = len(board.piece_map())
    legal = board.legal_moves.count()
    factor = 1.0
    if board.fullmove_number <= 6 and pieces >= 28 and not board.is_check():
        factor *= 0.5            # дебют: ходы известны, тратить время нет смысла
    if pieces <= 6:
        factor *= 0.6            # простой эндшпиль
    if board.is_check():
        factor *= 1.3
    if legal >= 38:
        factor *= 1.25           # много вариантов — выше шанс ошибиться
    elif legal <= 10:
        factor *= 0.8
    return min(1.6, max(0.4, factor))


def think_budget_ms(
    tc: Optional[TimeControl],
    remaining_s: float,
    board: chess.Board,
    human_delay_ms: int = 700,
    untimed_range: tuple[int, int] = (1500, 6000),
    caps: Optional[dict] = None,
) -> int:
    """Сколько миллисекунд дать движку на этот ход."""
    legal = board.legal_moves.count()
    if legal == 1:
        return 120 if tc else 300       # единственный ход

    if tc is None:                       # без часов — по настройкам config.json
        low, high = untimed_range
        if board.fullmove_number <= 6 and len(board.piece_map()) >= 28 and not board.is_check():
            return int(low)
        return int(high)

    limits = dict(CATEGORY_LIMITS[tc.category])
    if caps and tc.category in caps:
        limits["cap_ms"] = int(caps[tc.category])
    inc_ms = tc.inc_s * 1000.0
    remaining_ms = max(0.0, remaining_s * 1000.0)

    moves_to_go = max(14, 42 - (board.fullmove_number - 1))
    available = remaining_ms - 3 * human_delay_ms          # запас на «ручное» исполнение ходов
    per_move = max(0.0, available) / moves_to_go + 0.75 * inc_ms - human_delay_ms
    budget = per_move * _complexity(board)

    floor = min(limits["floor_ms"], limits["cap_ms"])      # потолок важнее минимума
    budget = max(floor, min(limits["cap_ms"], budget))
    hard_cap = max(50.0, remaining_ms * 0.4 - human_delay_ms)   # не тратим больше 40 % часов
    return int(max(50.0, min(budget, hard_cap)))
