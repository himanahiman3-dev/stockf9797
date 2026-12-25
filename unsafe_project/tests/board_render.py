"""Рисует доску в стиле Lichess (brown, cburnett) для тестов распознавания."""
import os

import chess
import cv2
import numpy as np

TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
LIGHT, DARK = (181, 217, 240), (99, 136, 181)      # BGR: #f0d9b5 / #b58863
LAST_MOVE = ((0, 199, 155), 0.41)                  # rgba(155,199,0,.41)
NAMES = {"P": "wp", "N": "wn", "B": "wb", "R": "wr", "Q": "wq", "K": "wk",
         "p": "bp", "n": "bn", "b": "bb", "r": "br", "q": "bq", "k": "bk"}
_cache = {}


def _piece_img(name, cell, templates=None):
    key = (name, cell, id(templates))
    if key not in _cache:
        if templates is not None:
            img = templates[name]
        else:
            img = cv2.imread(os.path.join(TEMPLATES, name + ".png"), cv2.IMREAD_UNCHANGED)
        _cache[key] = cv2.resize(img, (cell, cell), interpolation=cv2.INTER_AREA)
    return _cache[key]


def _blend(canvas, x, y, w, h, color, alpha):
    roi = canvas[y:y + h, x:x + w].astype(np.float32)
    canvas[y:y + h, x:x + w] = (roi * (1 - alpha) + np.array(color, np.float32) * alpha).astype(np.uint8)


def render_board(board, cell=56, orientation="white", last_move=None, coords=True,
                 margin=0, scale=1.0, bg=(40, 38, 36), light=LIGHT, dark=DARK,
                 templates=None, highlight=LAST_MOVE, glow=None, coords_style="lichess"):
    """templates — {имя: BGRA} (по умолчанию набор Lichess); glow — функция r -> (alpha, red)
    для свечения шаха (по умолчанию — градиент Lichess)."""
    size = cell * 8
    canvas = np.zeros((size + 2 * margin, size + 2 * margin, 3), np.uint8)
    canvas[:] = bg
    flip = orientation == "black"
    for rank in range(8):
        for file in range(8):
            sq = chess.square(file, rank)
            col = 7 - file if flip else file
            row = rank if flip else 7 - rank
            x, y = margin + col * cell, margin + row * cell
            canvas[y:y + cell, x:x + cell] = light if (file + rank) % 2 == 1 else dark
            if last_move and sq in (last_move.from_square, last_move.to_square):
                _blend(canvas, x, y, cell, cell, *highlight)
            piece = board.piece_at(sq)
            if piece is not None and piece.piece_type == chess.KING and board.is_check() \
                    and piece.color == board.turn:
                yy, xx = np.mgrid[0:cell, 0:cell].astype(np.float32)
                c = (cell - 1) / 2.0
                r = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / (cell * 0.70710678)
                if glow is None:
                    a = np.interp(r, [0, .25, .89, 1], [1, 1, 0, 0])[:, :, None]
                    red = np.interp(r, [0, .25, .89, 1], [255, 231, 169, 158])
                else:
                    a, red = glow(r)
                    a = a[:, :, None]
                roi = canvas[y:y + cell, x:x + cell].astype(np.float32)
                roi[:, :, 2] = roi[:, :, 2] * (1 - a[:, :, 0]) + red * a[:, :, 0]
                roi[:, :, :2] = roi[:, :, :2] * (1 - a)
                canvas[y:y + cell, x:x + cell] = roi.astype(np.uint8)
            if piece is not None:
                p = _piece_img(NAMES[piece.symbol()], cell, templates)
                a = p[:, :, 3:4].astype(np.float32) / 255.0
                roi = canvas[y:y + cell, x:x + cell].astype(np.float32)
                canvas[y:y + cell, x:x + cell] = (p[:, :, :3] * a + roi * (1 - a)).astype(np.uint8)
            if coords and coords_style == "chesscom":
                fs = cell / 56.0
                col_ = dark if (file + rank) % 2 == 1 else light
                if col == 0:
                    cv2.putText(canvas, str(rank + 1), (x + int(3 * fs), y + int(14 * fs)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45 * fs, col_, 1, cv2.LINE_AA)
                if row == 7:
                    cv2.putText(canvas, "abcdefgh"[file], (x + cell - int(11 * fs), y + cell - int(4 * fs)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45 * fs, col_, 1, cv2.LINE_AA)
            elif coords:
                fs = cell / 56.0
                if col == 7:
                    txt = str(rank + 1)
                    col_ = DARK if (file + rank) % 2 == 1 else LIGHT
                    cv2.putText(canvas, txt, (x + cell - int(11 * fs), y + int(13 * fs)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.4 * fs, col_, 1, cv2.LINE_AA)
                if row == 7:
                    txt = "abcdefgh"[file]
                    col_ = DARK if (file + rank) % 2 == 1 else LIGHT
                    cv2.putText(canvas, txt, (x + int(3 * fs), y + cell - int(4 * fs)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.4 * fs, col_, 1, cv2.LINE_AA)
    if scale != 1.0:
        canvas = cv2.resize(canvas, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return canvas
