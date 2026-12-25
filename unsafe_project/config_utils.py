"""Загрузка и проверка общей конфигурации проекта."""
from __future__ import annotations

import json
import os
from typing import Any

from time_control import parse_time_control

DEFAULT_CONFIG: dict[str, Any] = {
    "stockfish_path": "stockfish.exe",
    "board_region": [0, 0, 640, 640],
    "orientation": "white",
    "my_color": "white",
    "templates_dir": "templates",
    "min_think_ms": 1500,
    "max_think_ms": 6000,
    "auto_interval_ms": 500,
    "opacity": 0.85,
    "engine_threads": 0,       # 0 = автоматически (число ядер минус одно)
    "engine_hash_mb": 512,
    "time_control": "none",    # "5+3", "10", "90+30" или "none" (без часов — бот / анализ)
    "human_delay_ms": 700,     # сколько уходит на то, чтобы сделать ход рукой
}


def load_config(base_dir: str) -> dict[str, Any]:
    """Загружает config.json рядом с программой и валидирует его значения."""
    config_path = os.path.join(base_dir, "config.json")
    try:
        with open(config_path, "r", encoding="utf-8") as file:
            raw = json.load(file)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Не найден файл конфигурации: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Некорректный JSON в {config_path}: строка {exc.lineno}, "
            f"столбец {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(raw, dict):
        raise RuntimeError("Корень config.json должен быть JSON-объектом.")

    cfg = {**DEFAULT_CONFIG, **raw}
    # старые названия параметров (были в предыдущих версиях main_arrow.py)
    if "engine_threads" not in raw and "threads" in raw:
        cfg["engine_threads"] = raw["threads"]
    if "engine_hash_mb" not in raw and "hash_mb" in raw:
        cfg["engine_hash_mb"] = raw["hash_mb"]

    for key in ("stockfish_path", "templates_dir"):
        if not isinstance(cfg[key], str) or not cfg[key].strip():
            raise RuntimeError(f"Параметр {key!r} должен быть непустой строкой.")

    region = cfg["board_region"]
    if (not isinstance(region, list) or len(region) != 4
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in region)):
        raise RuntimeError("board_region должен иметь формат [x, y, width, height].")
    x, y, width, height = (int(value) for value in region)
    if width < 64 or height < 64:
        raise RuntimeError("Ширина и высота board_region должны быть не менее 64 пикселей.")
    if abs(width - height) > max(12, int(max(width, height) * 0.03)):
        raise RuntimeError("Область шахматной доски должна быть практически квадратной.")
    cfg["board_region"] = [x, y, width, height]

    if cfg["orientation"] not in ("white", "black"):
        raise RuntimeError("orientation должен быть 'white' или 'black'.")
    if cfg["my_color"] not in ("white", "black"):
        raise RuntimeError("my_color должен быть 'white' или 'black'.")

    for key in ("min_think_ms", "max_think_ms", "auto_interval_ms"):
        value = cfg[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RuntimeError(f"{key} должен быть числом.")
        cfg[key] = int(value)
        if cfg[key] <= 0:
            raise RuntimeError(f"{key} должен быть положительным числом.")
    if cfg["max_think_ms"] < cfg["min_think_ms"]:
        raise RuntimeError("max_think_ms не может быть меньше min_think_ms.")
    if cfg["max_think_ms"] > 30_000:
        raise RuntimeError("max_think_ms не должен превышать 30000 мс.")
    if cfg["auto_interval_ms"] < 100:
        raise RuntimeError("auto_interval_ms не должен быть меньше 100 мс.")

    for key, low, high in (("engine_threads", 0, 1024), ("engine_hash_mb", 16, 32768)):
        value = cfg[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RuntimeError(f"{key} должен быть числом.")
        cfg[key] = int(value)
        if not low <= cfg[key] <= high:
            raise RuntimeError(f"{key} должен быть в диапазоне {low}..{high}.")

    try:
        parse_time_control(cfg["time_control"])
    except (ValueError, TypeError) as exc:
        raise RuntimeError(f"time_control: {exc}") from exc
    delay = cfg["human_delay_ms"]
    if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not 0 <= delay <= 5000:
        raise RuntimeError("human_delay_ms должен быть числом от 0 до 5000.")
    cfg["human_delay_ms"] = int(delay)

    opacity = cfg.get("opacity", 0.85)
    if isinstance(opacity, bool) or not isinstance(opacity, (int, float)) or not 0.1 <= opacity <= 1:
        raise RuntimeError("opacity должна находиться в диапазоне от 0.1 до 1.0.")
    cfg["opacity"] = float(opacity)
    return cfg


def save_config(base_dir: str, cfg: dict[str, Any]) -> None:
    """Атомарно сохраняет конфигурацию рядом с программой."""
    config_path = os.path.join(base_dir, "config.json")
    temp_path = config_path + ".tmp"
    with open(temp_path, "w", encoding="utf-8", newline="\n") as file:
        json.dump(cfg, file, indent=2, ensure_ascii=False)
        file.write("\n")
    os.replace(temp_path, config_path)
