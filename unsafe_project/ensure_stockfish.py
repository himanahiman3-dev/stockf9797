"""Автоматически подготавливает Stockfish 19 перед запуском Chess Sight.

Сначала проверяет уже установленный Stockfish 19. Если его нет, загружает
официальный Windows x64 universal ZIP, проверяет SHA-256 и UCI через
install_stockfish19.py. При отсутствии сети использует проверенный UCI
резервный движок, уже вложенный в архив.
"""
from __future__ import annotations

import os
from typing import Optional

from config_utils import load_config, save_config
from install_stockfish19 import ENGINE_NAME, install, probe_engine

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PREFERRED_ENGINE = os.path.join(BASE_DIR, ENGINE_NAME)
BUNDLED_ENGINE = os.path.join(BASE_DIR, "stockfish.exe")


def relative_path(path: str) -> str:
    try:
        return os.path.relpath(path, BASE_DIR)
    except ValueError:
        return path


def check_engine(path: str) -> Optional[str]:
    if not os.path.isfile(path) or os.path.getsize(path) < 10_000:
        return None
    try:
        return probe_engine(path)
    except Exception as exc:
        print(f"Проверка движка не пройдена ({os.path.basename(path)}): {exc}")
        return None


def set_engine(path: str) -> None:
    config = load_config(BASE_DIR)
    config["stockfish_path"] = relative_path(path)
    save_config(BASE_DIR, config)


def main() -> int:
    print("[ENGINE] Проверяю Stockfish 19...")

    # Приоритет — официальный Stockfish 19, если он уже подготовлен.
    version = check_engine(PREFERRED_ENGINE)
    if version and "stockfish 19" in version.lower():
        set_engine(PREFERRED_ENGINE)
        print(f"[ENGINE] Готов: {version}")
        return 0

    # Если бинарник присутствует, но повреждён/не той версии, установщик
    # скачает чистый файл во временный путь и заменит его только после проверок.
    print("[ENGINE] Stockfish 19 ещё не подготовлен. Выполняю автоматическую загрузку.")
    install_result = install()
    if install_result == 0:
        version = check_engine(PREFERRED_ENGINE)
        if version and "stockfish 19" in version.lower():
            set_engine(PREFERRED_ENGINE)
            print(f"[ENGINE] Готов: {version}")
            return 0
        print("[ENGINE] Не удалось подтвердить установленную версию Stockfish 19.")

    # Offline fallback, bundled with the project. Its version may be older,
    # but it must answer UCI before being selected.
    print("[ENGINE] Stockfish 19 недоступен. Проверяю резервный движок из архива...")
    fallback_version = check_engine(BUNDLED_ENGINE)
    if fallback_version and "stockfish" in fallback_version.lower():
        set_engine(BUNDLED_ENGINE)
        print(f"[ENGINE] Используется резервный движок: {fallback_version}")
        print("[ENGINE] При следующем запуске программа снова попробует подготовить Stockfish 19.")
        return 0

    print("[ENGINE] ОШИБКА: не найден рабочий Stockfish 19 и резервный UCI-движок.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
