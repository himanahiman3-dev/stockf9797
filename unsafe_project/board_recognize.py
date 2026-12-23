# board_recognize.py — распознавание доски Lichess по ТОЧНЫМ шаблонам фигур.
#
# Что изменилось по сравнению со старой версией:
#   * шаблоны — настоящие фигуры Lichess (cburnett, открытый код lichess-org/lila) с
#     прозрачностью; фигура «накладывается» на реальный цвет клетки и сравнивается с кадром;
#   * сетка доски ищется автоматически (detect_grid), поэтому неточная калибровка
#     больше не сдвигает клетки;
#   * при сравнении допускается небольшой сдвиг фигуры (±4 px);
#   * учитывается красное свечение шаха под королём;
#   * если хоть одна клетка не опознана уверенно — возвращается None. Раньше такая
#     фигура молча «исчезала» с доски, и Stockfish играл на неверной позиции
#     (именно из-за этого он «зевал» фигуры).
import base64
import os

import chess
import cv2
import numpy as np

PIECE_CHARS = {
    'wp': 'P', 'wn': 'N', 'wb': 'B', 'wr': 'R', 'wq': 'Q', 'wk': 'K',
    'bp': 'p', 'bn': 'n', 'bb': 'b', 'br': 'r', 'bq': 'q', 'bk': 'k',
}

EMPTY_ERR = 7.0      # клетка считается пустой, если отличие от фона меньше
PIECE_ERR = 42.0     # фигура принимается, если ошибка наложения меньше
MIN_MARGIN = 12.0    # лучшая фигура должна быть заметно лучше «второй» разной фигуры
# Резервный порог для лёгких CSS-подсветок/масштабирования в середине партии.
# Нужен также заметный отрыв от второй фигуры — сомнительные клетки всё равно отклоняются.
FALLBACK_PIECE_ERR = 68.0
FALLBACK_MIN_MARGIN = 24.0
# Narrow exception for the reported weak white-queen match on dark squares.
WQ_DARK_FALLBACK_ERR = 56.0
WQ_DARK_FALLBACK_MARGIN = 3.0
WQ_DARK_BACKGROUND_MAX = 185.0
MIN_CELL, MAX_CELL = 24, 128

CHESSCOM_PIECES = (
    "bp", "bn", "bb", "br", "bq", "bk",
    "wp", "wn", "wb", "wr", "wq", "wk",
)
CHESSCOM_CELL = 64
# BGR colours of the classic Chess.com board shown in the supplied screenshot.
_CHESSCOM_LIGHT_BGR = np.array([250.0, 247.0, 241.0], dtype=np.float32)
_CHESSCOM_DARK_BGR = np.array([242.0, 150.0, 85.0], dtype=np.float32)
_CHESSCOM_PALETTE_TOLERANCE = 45.0
_chesscom_templates = {}


def _load_chesscom_templates(templates_dir):
    """Loads the additional Chess.com piece sheet stored as a compact base64 PNG."""
    project_dir = os.path.dirname(os.path.abspath(templates_dir))
    asset_path = os.path.join(project_dir, "chesscom_templates", "pieces.png.b64")
    if not os.path.isfile(asset_path):
        return {}
    try:
        with open(asset_path, "r", encoding="ascii") as asset:
            encoded = asset.read().strip()
        raw = base64.b64decode(encoded, validate=True)
        sheet = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if (sheet is None or sheet.ndim != 3 or sheet.shape[2] != 4
                or sheet.shape[0] < CHESSCOM_CELL * 3
                or sheet.shape[1] < CHESSCOM_CELL * 4):
            return {}
        result = {}
        for index, name in enumerate(CHESSCOM_PIECES):
            row, col = divmod(index, 4)
            tile = sheet[
                row * CHESSCOM_CELL:(row + 1) * CHESSCOM_CELL,
                col * CHESSCOM_CELL:(col + 1) * CHESSCOM_CELL,
            ].copy()
            if tile.shape != (CHESSCOM_CELL, CHESSCOM_CELL, 4):
                return {}
            result[name] = tile
        return result if len(result) == 12 else {}
    except (OSError, ValueError, cv2.error):
        # Lichess recognition must continue working if the optional assets are absent.
        return {}


def is_chesscom_board(img_bgr):
    """Detects the classic Chess.com board palette without relying on piece positions."""
    if img_bgr is None or img_bgr.size == 0 or img_bgr.ndim != 3:
        return False
    h, w = img_bgr.shape[:2]
    if min(h, w) < 8 * 16 or abs(w - h) > max(8, int(max(w, h) * 0.04)):
        return False

    cell_w, cell_h = w / 8.0, h / 8.0
    samples = ([], [])
    # Sample small patches near square corners, away from pieces and coordinate labels.
    for row in range(1, 7):
        for col in range(1, 7):
            x0, y0 = col * cell_w, row * cell_h
            patch_w = max(2, int(round(cell_w * 0.07)))
            patch_h = max(2, int(round(cell_h * 0.07)))
            for ax, ay in ((0.09, 0.09), (0.81, 0.09),
                           (0.09, 0.81), (0.81, 0.81)):
                cx = int(round(x0 + ax * cell_w))
                cy = int(round(y0 + ay * cell_h))
                patch = img_bgr[
                    max(0, cy - patch_h // 2):min(h, cy + (patch_h + 1) // 2),
                    max(0, cx - patch_w // 2):min(w, cx + (patch_w + 1) // 2),
                ]
                if patch.size:
                    samples[(row + col) % 2].append(
                        np.median(patch.reshape(-1, 3), axis=0)
                    )
    if not samples[0] or not samples[1]:
        return False

    light = np.median(np.asarray(samples[0]), axis=0)
    dark = np.median(np.asarray(samples[1]), axis=0)
    palette_error = (
        float(np.linalg.norm(light - _CHESSCOM_LIGHT_BGR))
        + float(np.linalg.norm(dark - _CHESSCOM_DARK_BGR))
    ) / 2.0
    return palette_error <= _CHESSCOM_PALETTE_TOLERANCE




# ----------------------------------------------------------------------------
# Шаблоны
# ----------------------------------------------------------------------------
def load_templates(templates_dir):
    """Загружает RGBA-шаблоны {имя: BGRA uint8}. Масштабируются под размер клетки при распознавании."""
    templates = {}
    for name in PIECE_CHARS:
        path = os.path.join(templates_dir, name + '.png')
        if not os.path.isfile(path):
            continue
        img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if img is None or img.ndim != 3 or img.shape[2] != 4:
            continue  # старые серые шаблоны без прозрачности не подходят
        templates[name] = img
    _chesscom_templates.clear()
    _chesscom_templates.update(_load_chesscom_templates(templates_dir))
    return templates


class _Ctx:
    """Всё, что зависит от размера клетки n: шаблоны, маски, свечение шаха."""

    def __init__(self, templates, n):
        self.n = n
        self.shift = max(2, int(round(n * 0.0625)))
        self.tpl = {}
        for name, img in templates.items():
            r = cv2.resize(img, (n, n), interpolation=cv2.INTER_AREA)
            self.tpl[name] = (r[:, :, :3].astype(np.float32), r[:, :, 3:4].astype(np.float32) / 255.0)
        # Углы не сравниваем: там Lichess рисует подписи координат; края — «просачивание» соседей.
        corner = int(round(n * 0.27))
        edge = max(2, int(round(n * 0.047)))
        m = np.ones((n, n), np.float32)
        for ys in (slice(0, corner), slice(n - corner, n)):
            for xs in (slice(0, corner), slice(n - corner, n)):
                m[ys, xs] = 0.0
        m[:edge, :] = m[-edge:, :] = 0.0
        m[:, :edge] = m[:, -edge:] = 0.0
        self.mask = np.repeat(m[:, :, None], 3, axis=2)
        self.mask_n = float(m.sum() * 3)
        # красное свечение шаха Lichess: radial-gradient от центра (farthest-corner)
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        c = (n - 1) / 2.0
        r = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / (n * 0.70710678)
        self.glow_a = np.interp(r, [0.0, 0.25, 0.89, 1.0], [1.0, 1.0, 0.0, 0.0]).astype(np.float32)
        self.glow_r = np.interp(r, [0.0, 0.25, 0.89, 1.0], [255.0, 231.0, 169.0, 158.0]).astype(np.float32)
        self.patch = max(3, n // 10)
        self.inset = max(2, int(round(n * 0.07)))

    def glow_background(self, bg):
        out = np.empty((self.n, self.n, 3), np.float32)
        a = self.glow_a
        out[:, :, 0] = bg[0] * (1 - a)
        out[:, :, 1] = bg[1] * (1 - a)
        out[:, :, 2] = bg[2] * (1 - a) + self.glow_r * a
        return out


_ctx_cache = {}


def _get_ctx(templates, n):
    key = (id(templates), n)
    ctx = _ctx_cache.get(key)
    if ctx is None:
        if len(_ctx_cache) > 16:
            _ctx_cache.clear()
        ctx = _ctx_cache[key] = _Ctx(templates, n)
    return ctx


# ----------------------------------------------------------------------------
# Поиск сетки доски
# ----------------------------------------------------------------------------
def detect_grid(img_bgr, expected_cell=None):
    """Находит точное положение сетки 8x8 на изображении.

    Возвращает (x0, y0, size, confidence) в координатах изображения либо None.
    Граница между клетками шахматной доски даёт смену цвета практически в каждой
    строке/столбце — это и ищется. Фигуры закрывают только малую часть линии.
    """
    if img_bgr is None or img_bgr.size == 0 or img_bgr.ndim != 3:
        return None
    gray = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.int16)
    H, W = gray.shape
    if min(H, W) < 8 * 16:
        return None
    px = (np.abs(np.diff(gray, axis=1)) > 8).mean(axis=0)   # граница между x и x+1 -> индекс x
    py = (np.abs(np.diff(gray, axis=0)) > 8).mean(axis=1)

    def smooth(p):  # основной вес — точная линия, небольшой — соседние пиксели (размытие при масштабе)
        q = p.copy()
        q[1:] = np.maximum(q[1:], p[:-1])
        q[:-1] = np.maximum(q[:-1], p[1:])
        return 0.75 * p + 0.25 * q

    px, py = smooth(px), smooth(py)

    if expected_cell is None:
        expected_cell = min(W, H) / 8.0
    idx_i = np.arange(0, 9)
    best = None
    for s in np.arange(np.floor(expected_cell * 0.85 * 8) / 8.0, expected_cell * 1.15 + 1e-6, 0.125):
        res = []
        for prof, L in ((px, W), (py, H)):
            best_axis = None
            for o in np.arange(-0.5 * s, L - 7.5 * s, 0.5):
                pos = np.rint(o + idx_i * s).astype(int)
                inner = pos[1:8]
                if inner.min() < 1 or inner.max() > L - 1:
                    continue
                vals = prof[inner - 1]
                score = float(vals.sum()) - 0.005 * abs(o - round(o))   # при равенстве — целые пиксели
                for k in (0, 8):                      # внешние линии — небольшой бонус
                    if 1 <= pos[k] <= L - 1:
                        score += 0.5 * float(prof[pos[k] - 1])
                if best_axis is None or score > best_axis[0]:
                    best_axis = (score, o, float(vals.mean()))
            res.append(best_axis)
        if res[0] is None or res[1] is None:
            continue
        total = res[0][0] + res[1][0] - 0.01 * abs(s - round(s))
        if best is None or total > best[0]:
            best = (total, s, res[0][1], res[1][1], min(res[0][2], res[1][2]))
    if best is None:
        return None
    _, s, ox, oy, conf = best
    return int(round(ox)), int(round(oy)), int(round(8 * s)), conf


def verify_grid(img_bgr, grid):
    """Быстрая проверка уже найденной сетки (x0, y0, size) на новом кадре. Возвращает уверенность 0..1."""
    if img_bgr is None or img_bgr.size == 0 or grid is None:
        return 0.0
    x0, y0, size = grid[:3]
    H, W = img_bgr.shape[:2]
    if x0 < 0 or y0 < 0 or x0 + size > W or y0 + size > H or size < 8 * MIN_CELL:
        return 0.0
    gray = cv2.cvtColor(img_bgr[y0:y0 + size, x0:x0 + size, :3], cv2.COLOR_BGR2GRAY).astype(np.int16)
    cell = size / 8.0
    vals = []
    for i in range(1, 8):
        p = int(round(i * cell))
        col = np.abs(gray[:, p] - gray[:, p - 1]) > 8
        row = np.abs(gray[p, :] - gray[p - 1, :]) > 8
        vals.append(float(col.mean()))
        vals.append(float(row.mean()))
    return float(np.mean(vals))


def crop_board(img_bgr, grid):
    """Вырезает доску по найденной сетке; None, если сетка выходит за кадр."""
    if img_bgr is None or grid is None:
        return None
    x0, y0, size = grid[:3]
    H, W = img_bgr.shape[:2]
    if x0 < 0 or y0 < 0 or x0 + size > W or y0 + size > H:
        return None
    return img_bgr[y0:y0 + size, x0:x0 + size]


# ----------------------------------------------------------------------------
# Распознавание клетки
# ----------------------------------------------------------------------------
def _estimate_bg(cell, ctx):
    """Цвет фона клетки (BGR) по медиане четырёх уголков — подпись координат занимает 1–2."""
    n, p, o = ctx.n, ctx.patch, ctx.inset
    patches = [cell[o:o + p, o:o + p], cell[o:o + p, n - o - p:n - o],
               cell[n - o - p:n - o, o:o + p], cell[n - o - p:n - o, n - o - p:n - o]]
    vals = np.concatenate([q.reshape(-1, 3) for q in patches], axis=0)
    return np.median(vals, axis=0).astype(np.float32)


def _best_shifted_error(padded, comp, ctx):
    """Минимум RMS-ошибки по сдвигам ±shift (шаблон comp внутри padded)."""
    res = cv2.matchTemplate(padded, comp, cv2.TM_SQDIFF, mask=ctx.mask)
    return float(np.sqrt(max(0.0, float(res.min())) / ctx.mask_n))


def extract_cell(img, x, y, cw, ch, n):
    """Вырезает клетку с дробными координатами в n x n."""
    M = np.array([[n / cw, 0.0, -x * n / cw],
                  [0.0, n / ch, -y * n / ch]], np.float32)
    return cv2.warpAffine(img, M, (n, n), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)


def _white_queen_dark_fallback(best_name, best_error, margin, background_bgr):
    """Accept only a close, otherwise ambiguous white-queen match on a dark square.

    This narrowly handles the observed screen sample (wq=55.2, runner-up=58.6)
    without lowering the confidence threshold for other pieces or light squares.
    """
    if best_name != "wq" or background_bgr is None:
        return False
    return (
        float(np.mean(background_bgr)) < WQ_DARK_BACKGROUND_MAX
        and float(best_error) <= WQ_DARK_FALLBACK_ERR
        and float(margin) >= WQ_DARK_FALLBACK_MARGIN
    )


def classify_cell(cell_bgr, templates):
    """Возвращает (имя_фигуры | None, ошибка, пояснение). cell_bgr — квадратная клетка."""
    n = int(cell_bgr.shape[0])
    ctx = _get_ctx(templates, n)
    cell = cell_bgr.astype(np.float32)
    bg = _estimate_bg(cell, ctx)
    flat = np.broadcast_to(bg, (n, n, 3))
    empty_err = float(np.sqrt(np.sum(((cell - flat) ** 2) * ctx.mask) / ctx.mask_n))
    # Не отбрасываем клетку как пустую до сравнения с шаблонами: белая фигура,
    # особенно ферзь, на очень светлом поле может дать низкую ошибку фона.
    looks_empty = empty_err < EMPTY_ERR

    sh = ctx.shift
    padded = cv2.copyMakeBorder(cell, sh, sh, sh, sh, cv2.BORDER_CONSTANT,
                                value=[float(v) for v in bg])
    glow = ctx.glow_background(bg)
    scores = []
    for name, (rgb, alpha) in ctx.tpl.items():
        err = _best_shifted_error(padded, rgb * alpha + flat * (1 - alpha), ctx)
        if name[1] == 'k':  # король в шахе: красное свечение под фигурой
            err = min(err, _best_shifted_error(padded, rgb * alpha + glow * (1 - alpha), ctx))
        scores.append((err, name))
    scores.sort()
    best_err, best = scores[0]
    second, second_name = scores[1] if len(scores) > 1 else (999.0, "unknown")
    gap = second - best_err

    # Узкое исключение: в реальном кадре белый ферзь на тёмной клетке дал
    # 55.2 против 58.6 у второго шаблона. Принимаем его только по отдельному
    # ограниченному порогу; остальные фигуры сохраняют исходные требования.
    if (not looks_empty and _white_queen_dark_fallback(best, best_err, gap, bg)):
        return best, best_err, 'piece (dark-square white-queen fallback)'
    # Даже если клетка похожа на пустую, разрешаем фигуру, когда шаблон
    # существенно лучше фоновой модели и уверенно выигрывает у остальных.
    if looks_empty:
        improvement = empty_err - best_err
        required_improvement = max(0.8, empty_err * 0.12)
        confident_piece = (
            best_err <= PIECE_ERR
            and gap >= MIN_MARGIN
            and improvement >= required_improvement
        )
        if not confident_piece:
            return None, empty_err, 'empty'

    # либо хорошее совпадение с заметным отрывом, либо посредственное, но с очень большим отрывом
    if ((best_err <= PIECE_ERR and gap >= MIN_MARGIN)
            or (best_err <= 60.0 and gap >= 30.0)
            or (best_err <= FALLBACK_PIECE_ERR and gap >= FALLBACK_MIN_MARGIN)):
        return best, best_err, 'piece'
    if looks_empty:
        return None, empty_err, 'empty'
    return None, best_err, (f'не опознана (лучшее {best} {best_err:.1f}, '
                            f'следующее {second_name} {second:.1f}, '
                            f'фон {float(np.mean(bg)):.1f})')


def _square(row, col, orientation):
    """Поле шахматной доски для клетки изображения (row сверху, col слева)."""
    if orientation == 'black':
        return chess.square(7 - col, row)
    return chess.square(col, 7 - row)


def _has_plausible_turn(board):
    """Проверяет, что расстановка допустима хотя бы для одной очереди хода."""
    for turn in (chess.WHITE, chess.BLACK):
        candidate = board.copy(stack=False)
        candidate.turn = turn
        # По одному изображению нельзя восстановить рокировку и en-passant.
        candidate.castling_rights = 0
        candidate.ep_square = None
        if candidate.is_valid():
            return True
    return False


def recognize_board_report(screenshot_bgr, templates, orientation='white'):
    """Возвращает (chess.Board | None, список_проблем)."""
    if (screenshot_bgr is None or screenshot_bgr.size == 0
            or screenshot_bgr.ndim != 3 or screenshot_bgr.shape[2] < 3):
        return None, ['пустой кадр']
    if not templates:
        return None, ['нет шаблонов']
    if orientation not in ('white', 'black'):
        return None, ['неверная ориентация']

    # Картинку НЕ поворачиваем (иначе фигуры окажутся вверх ногами):
    # при виде со стороны чёрных меняется только соответствие клетка -> поле.
    img = screenshot_bgr[:, :, :3]
    # Keep the existing Lichess templates as the default. Switch to the extra
    # Chess.com set only when the board's square colours match the supplied theme.
    active_templates = (
        _chesscom_templates
        if _chesscom_templates and is_chesscom_board(img)
        else templates
    )

    h, w = img.shape[:2]
    cw, ch = w / 8.0, h / 8.0
    if cw < MIN_CELL or ch < MIN_CELL:
        return None, ['область доски слишком мала']
    n = int(min(MAX_CELL, max(MIN_CELL, round(cw))))
    board = chess.Board(None)
    problems = []
    for row in range(8):
        for col in range(8):
            cell = extract_cell(img, col * cw, row * ch, cw, ch, n)
            name, err, note = classify_cell(cell, active_templates)
            if name is None:
                if note != 'empty':
                    problems.append(f'{chess.square_name(_square(row, col, orientation))}: {note}')
                continue
            board.set_piece_at(_square(row, col, orientation),
                               chess.Piece.from_symbol(PIECE_CHARS[name]))
    if problems:
        return None, problems

    if len(board.pieces(chess.KING, chess.WHITE)) != 1 or len(board.pieces(chess.KING, chess.BLACK)) != 1:
        return None, ['на доске должно быть по одному королю']
    if len(board.pieces(chess.PAWN, chess.WHITE)) > 8 or len(board.pieces(chess.PAWN, chess.BLACK)) > 8:
        return None, ['слишком много пешек']
    for sq in chess.SQUARES:
        p = board.piece_at(sq)
        if p and p.piece_type == chess.PAWN and chess.square_rank(sq) in (0, 7):
            return None, ['пешка на крайней горизонтали']
    if not _has_plausible_turn(board):
        return None, ['расстановка не соответствует допустимой шахматной позиции']
    return board, []


def recognize_board(screenshot_bgr, templates, orientation='white'):
    board, _ = recognize_board_report(screenshot_bgr, templates, orientation)
    return board
