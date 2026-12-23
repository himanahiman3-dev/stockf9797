"""Проверка легальности ходов и безопасное восстановление шахматного состояния.

Главная идея: настоящее состояние партии хранится в GameTracker (chess.Board с историей
ходов). Картинка с экрана нужна только для того, чтобы определить, какой ЛЕГАЛЬНЫЙ ход
(или цепочка ходов) привёл к увиденной расстановке. Очередь хода, права на рокировку,
взятие на проходе, правило 50 ходов и повторы считаются самим python-chess.
"""
from __future__ import annotations

import chess


def position_status_text(board: chess.Board) -> str:
    """Расшифровывает причины невалидности на старых и новых версиях python-chess."""
    status = board.status()
    known_flags = (
        ("STATUS_NO_WHITE_KING", "нет белого короля"),
        ("STATUS_NO_BLACK_KING", "нет чёрного короля"),
        ("STATUS_MISSING_KING", "отсутствует король"),
        ("STATUS_TOO_MANY_KINGS", "слишком много королей"),
        ("STATUS_TOO_MANY_WHITE_PAWNS", "слишком много белых пешек"),
        ("STATUS_TOO_MANY_BLACK_PAWNS", "слишком много чёрных пешек"),
        ("STATUS_TOO_MANY_WHITE_PIECES", "слишком много белых фигур"),
        ("STATUS_TOO_MANY_BLACK_PIECES", "слишком много чёрных фигур"),
        ("STATUS_PAWNS_ON_BACKRANK", "пешка на первой или восьмой горизонтали"),
        ("STATUS_BAD_CASTLING_RIGHTS", "некорректные права рокировки"),
        ("STATUS_INVALID_CASTLING_RIGHTS", "некорректные права рокировки"),
        ("STATUS_INVALID_EP_SQUARE", "некорректное поле взятия на проходе"),
        ("STATUS_OPPOSITE_CHECK", "шах объявлен стороне, которая уже сходила: возможно, неверно определён чей ход"),
        ("STATUS_TOO_MANY_CHECKERS", "некорректное число шахующих фигур"),
        ("STATUS_IMPOSSIBLE_CHECK", "невозможная шахматная позиция"),
        ("STATUS_TOO_MUCH_MATERIAL", "невозможное количество материала"),
    )
    messages = []
    seen = set()
    for constant_name, message in known_flags:
        flag = getattr(chess, constant_name, None)
        if flag is not None and flag not in seen and status & flag:
            messages.append(message)
            seen.add(flag)
    valid_flag = getattr(chess, "STATUS_VALID", 0)
    if messages:
        return "; ".join(dict.fromkeys(messages))
    if status == valid_flag:
        return "позиция корректна"
    return f"код проверки позиции: {status}"


def valid_turn_candidates(detected: chess.Board) -> list[bool]:
    """Возвращает стороны, для которых расстановка допустима по базовым правилам."""
    candidates: list[bool] = []
    for turn in (chess.WHITE, chess.BLACK):
        candidate = detected.copy(stack=False)
        candidate.turn = turn
        # При распознавании картинки эти данные неизвестны. Нельзя выдумывать их.
        candidate.castling_rights = 0
        candidate.ep_square = None
        if candidate.is_valid():
            candidates.append(turn)
    return candidates


def make_resynced_board(detected: chess.Board, turn: bool) -> chess.Board:
    """Ручная синхронизация без выдумывания прав рокировки и en-passant.

    Права на рокировку обнуляются намеренно: лучше не увидеть легальную рокировку,
    чем предложить нелегальную. Если нужны точные права — введите полный FEN вручную.
    """
    board = detected.copy(stack=False)
    board.turn = turn
    board.castling_rights = 0
    board.ep_square = None
    board.halfmove_clock = 0
    board.fullmove_number = 1
    if not board.is_valid():
        raise ValueError(position_status_text(board))
    return board


def infer_transition(
    previous: chess.Board,
    detected: chess.Board,
    max_plies: int = 3,
    max_nodes: int = 20_000,
) -> tuple[chess.Board | None, int]:
    """(Старая функция, оставлена для совместимости.) Возвращает позицию без истории ходов.

    Для основной логики используйте find_move_path / GameTracker: они сохраняют историю.
    """
    path = find_move_path(previous, detected, max_plies=max_plies, max_nodes=max_nodes)
    if path is None:
        return None, 0
    result = previous.copy(stack=False)
    for move in path:
        result.push(move)
    return result, len(path)


def _state_key(board: chess.Board) -> tuple:
    """Ключ позиции для поиска цепочек ходов: расстановка, очередь, рокировка и ЛЕГАЛЬНОЕ
    взятие на проходе. Счётчики ходов не учитываются — иначе перестановка ходов
    (e4 e5 Nf3 против Nf3 e5 e4) выглядит «неоднозначной», хотя позиции для игры одинаковы."""
    return (board.board_fen(), board.turn, board.castling_rights,
            board.ep_square if board.has_legal_en_passant() else None)


def find_move_path(
    previous: chess.Board,
    detected: chess.Board,
    max_plies: int = 2,
    max_nodes: int = 20_000,
) -> list[chess.Move] | None:
    """Находит ЕДИНСТВЕННУЮ кратчайшую цепочку легальных ходов previous -> detected.

    * [] — расстановка не изменилась;
    * список ходов — цепочка найдена и однозначна;
    * None — связать кадр с легальными ходами нельзя (ошибка распознавания,
      слишком много ходов подряд, неоднозначность или превышен лимит узлов).
      В этом случае ничего угадывать нельзя.
    """
    target = detected.board_fen()
    if previous.board_fen() == target:
        return []

    max_plies = max(1, min(int(max_plies), 3))
    node_limit = max(100, int(max_nodes))
    frontier: dict[tuple, tuple[chess.Board, list[chess.Move]]] = {
        _state_key(previous): (previous.copy(stack=False), [])
    }
    examined = 0

    for depth in range(1, max_plies + 1):
        next_frontier: dict[tuple, tuple[chess.Board, list[chess.Move]]] = {}
        found: dict[tuple, list[chess.Move]] = {}
        for state, path in frontier.values():
            for move in state.legal_moves:
                examined += 1
                if examined > node_limit:
                    # Неполный слой не доказывает единственность — не гадаем.
                    return None
                candidate = state.copy(stack=False)
                candidate.push(move)
                key = _state_key(candidate)
                if candidate.board_fen() == target:
                    found.setdefault(key, path + [move])
                elif depth < max_plies:
                    next_frontier.setdefault(key, (candidate, path + [move]))
        if found:
            if len(found) == 1:
                return next(iter(found.values()))
            return None  # несколько разных итоговых состояний — неоднозначно
        frontier = next_frontier
        if not frontier:
            break
    return None


class GameTracker:
    """Настоящее состояние партии. Меняется ТОЛЬКО легальными ходами.

    Благодаря этому Stockfish получает полную позицию: права на рокировку,
    взятие на проходе, счётчик 50 ходов и историю (повторы позиций).
    """

    def __init__(self) -> None:
        self.board: chess.Board | None = None

    def reset_standard(self) -> None:
        self.board = chess.Board()

    def reset_from_fen(self, fen: str) -> None:
        board = chess.Board(fen)
        if not board.is_valid():
            raise ValueError(position_status_text(board))
        self.board = board

    def reset_from_detected(self, detected: chess.Board, turn: bool) -> None:
        self.board = make_resynced_board(detected, turn)

    def update(self, detected: chess.Board, max_plies: int = 2) -> str:
        """Возвращает: 'no_state' | 'same' | 'moved' | 'unknown'."""
        if self.board is None:
            return "no_state"
        path = find_move_path(self.board, detected, max_plies=max_plies)
        if path is None:
            return "unknown"
        for move in path:
            self.board.push(move)
        return "moved" if path else "same"


def checked_engine_move(board: chess.Board, uci: str) -> tuple[chess.Move, str]:
    """Пропускает ход только если он есть в python-chess legal_moves."""
    try:
        move = chess.Move.from_uci(uci)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Движок вернул некорректную запись хода: {uci!r}") from exc

    if move not in board.legal_moves:
        piece = board.piece_at(move.from_square)
        source = chess.square_name(move.from_square)
        target = chess.square_name(move.to_square)
        if piece and board.is_pinned(board.turn, move.from_square):
            reason = f"фигура на {source} связана с королём — ход {source}{target} запрещён"
        elif board.is_check():
            reason = f"ход {source}{target} не устраняет шах или не является легальным ответом"
        else:
            reason = f"ход {source}{target} отсутствует в списке легальных ходов"
        raise ValueError(reason)
    return move, board.san(move)
