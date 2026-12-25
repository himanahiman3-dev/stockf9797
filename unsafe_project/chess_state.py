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


def infer_castling_rights(board: chess.Board) -> int:
    """Правдоподобные права на рокировку по одной расстановке: король и ладья на стартовых полях.

    По картинке нельзя узнать, ходили ли король/ладья раньше и вернулись обратно, поэтому это
    предположение «в пользу рокировки». Без него трекер, запущенный с середины партии, считал бы
    рокировку нелегальным ходом и навсегда терял связь с партией при первой же рокировке.
    """
    rights = 0
    for color in (chess.WHITE, chess.BLACK):
        home = 0 if color == chess.WHITE else 7
        king = chess.square(4, home)
        piece = board.piece_at(king)
        if piece is None or piece.piece_type != chess.KING or piece.color != color:
            continue
        for file in (0, 7):
            square = chess.square(file, home)
            rook = board.piece_at(square)
            if rook is not None and rook.piece_type == chess.ROOK and rook.color == color:
                rights |= chess.BB_SQUARES[square]
    return rights


def make_resynced_board(detected: chess.Board, turn: bool) -> chess.Board:
    """Ручная синхронизация: расстановка с экрана + очередь хода от пользователя.

    Права на рокировку выводятся по расстановке (см. infer_castling_rights), взятие на проходе
    неизвестно и отключено. Если нужны точные права — введите полный FEN вручную.
    """
    board = detected.copy(stack=False)
    board.turn = turn
    board.castling_rights = infer_castling_rights(board)
    board.ep_square = None
    board.halfmove_clock = 0
    board.fullmove_number = 1
    if not board.is_valid():
        # запасной вариант: без прав на рокировку позиция может оказаться валидной
        board.castling_rights = 0
        if not board.is_valid():
            raise ValueError(position_status_text(board))
    return board


def recover_from_new_game(detected: chess.Board, max_plies: int = 3) -> chess.Board | None:
    """Если на экране позиция, достижимая из стартовой за 1–3 хода, — партия началась заново.

    Так бывает, когда бот ходит первым сразу после начала партии, и стартовая расстановка
    не успевает попасть в кадр. Возвращает доску с историей ходов или None.
    """
    path = find_move_path(chess.Board(), detected, max_plies=max_plies)
    if not path:
        return None
    board = chess.Board()
    for move in path:
        board.push(move)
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

    def recover_new_game(self, detected: chess.Board) -> bool:
        """Пробует понять, что началась новая партия (позиция в 1–3 ходах от стартовой)."""
        board = recover_from_new_game(detected)
        if board is None:
            return False
        self.board = board
        return True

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
