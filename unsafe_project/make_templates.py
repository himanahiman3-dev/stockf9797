# make_templates.py
import os, json
import mss
import numpy as np
import cv2
from board_recognize import extract_feature

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(BASE_DIR, "config.json"), encoding="utf-8"))

PIECES = {
    (0, 0): "br", (0, 1): "bn", (0, 2): "bb", (0, 3): "bq", (0, 4): "bk",
    (1, 0): "bp",
    (6, 0): "wp",
    (7, 0): "wr", (7, 1): "wn", (7, 2): "wb", (7, 3): "wq", (7, 4): "wk",
}


def main():
    region = CFG["board_region"]
    orientation = CFG.get("orientation", "white")
    tdir = os.path.join(BASE_DIR, CFG.get("templates_dir", "templates"))
    os.makedirs(tdir, exist_ok=True)

    with mss.MSS() as sct:
        img = np.array(sct.grab({
            "left": region[0], "top": region[1],
            "width": region[2], "height": region[3],
        }))[:, :, :3]

    if orientation == "black":
        img = cv2.rotate(img, cv2.ROTATE_180)

    h, w = img.shape[:2]
    cw, ch = w / 8.0, h / 8.0

    ok = 0
    for (row, col), name in PIECES.items():
        x0, y0 = int(col * cw), int(row * ch)
        x1, y1 = int((col + 1) * cw), int((row + 1) * ch)
        cell = img[y0:y1, x0:x1]

        feat, is_piece, color_hint, ratio = extract_feature(cell, inner=0.84)
        if not is_piece or feat is None:
            print(f"!! не извлеклось: {name} (ratio={ratio:.3f})")
            continue

        cv2.imwrite(os.path.join(tdir, name + ".png"), feat)
        print(f"→ {name}: color_hint={color_hint}, ratio={ratio:.3f}")
        ok += 1

    print(f"\nГотово. Шаблонов: {ok}/12")


if __name__ == "__main__":
    main()