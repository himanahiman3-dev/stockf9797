"""Загрузка официального Stockfish 19 для Windows x64 с проверкой SHA-256."""
from __future__ import annotations

import hashlib
import os
import re
import struct
import subprocess
import sys
import platform
import urllib.request
import zipfile

from config_utils import load_config, save_config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
URL = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip"
EXPECTED_SHA256 = "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7"
ARCHIVE_NAME = "stockfish19-windows-x64.zip"
ENGINE_NAME = "stockfish19.exe"
MAX_DOWNLOAD_BYTES = 130 * 1024 * 1024


def print_progress(done: int, total: int | None) -> None:
    if total:
        percent = min(100, int(done * 100 / total))
        print(f"\rЗагрузка Stockfish 19: {done / 1024 / 1024:.1f} / {total / 1024 / 1024:.1f} МБ ({percent}%)", end="", flush=True)
    else:
        print(f"\rЗагружено: {done / 1024 / 1024:.1f} МБ", end="", flush=True)


def is_windows_x64_executable(archive: zipfile.ZipFile, member: str) -> bool:
    """Проверяет PE-заголовок в ZIP без распаковки всего исполняемого файла."""
    try:
        with archive.open(member, "r") as source:
            header = source.read(4096)
        if len(header) < 64 or header[:2] != b"MZ":
            return False
        pe_offset = struct.unpack_from("<I", header, 0x3C)[0]
        if pe_offset + 6 > len(header) or header[pe_offset:pe_offset + 4] != b"PE\0\0":
            return False
        machine = struct.unpack_from("<H", header, pe_offset + 4)[0]
        return machine == 0x8664  # IMAGE_FILE_MACHINE_AMD64
    except (OSError, KeyError, struct.error, zipfile.BadZipFile):
        return False


def probe_engine(path: str) -> str:
    """Проверяет, что EXE отвечает на UCI, и возвращает строку версии."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    process = subprocess.Popen(
        [path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        creationflags=flags,
    )
    try:
        output, _ = process.communicate("uci\nquit\n", timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise RuntimeError("Stockfish не ответил на UCI за 15 секунд.")
    match = re.search(r"^id name (.+)$", output, flags=re.MULTILINE)
    if not match:
        raise RuntimeError("Файл не ответил корректным UCI-заголовком Stockfish.")
    return match.group(1).strip()


def install() -> int:
    if os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        print("Этот установщик предназначен для Windows x64 (AMD64).")
        return 2

    archive_path = os.path.join(BASE_DIR, ARCHIVE_NAME + ".part")
    executable_path = os.path.join(BASE_DIR, ENGINE_NAME)
    temp_executable = executable_path + ".tmp"
    try:
        request = urllib.request.Request(URL, headers={"User-Agent": "ChessPositionAssistant/3.0"})
        digest = hashlib.sha256()
        downloaded = 0
        with urllib.request.urlopen(request, timeout=60) as response, open(archive_path, "wb") as output:
            total_header = response.headers.get("Content-Length")
            total = int(total_header) if total_header and total_header.isdigit() else None
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                downloaded += len(chunk)
                if downloaded > MAX_DOWNLOAD_BYTES:
                    raise RuntimeError("Архив превысил допустимый размер 130 МБ.")
                digest.update(chunk)
                output.write(chunk)
                print_progress(downloaded, total)
        print()

        actual = digest.hexdigest()
        if actual.lower() != EXPECTED_SHA256:
            raise RuntimeError(
                "SHA-256 не совпал. Архив удалён, Stockfish не установлен. "
                f"Получено: {actual}"
            )
        print("Контрольная сумма SHA-256 совпала с официальным релизом.")

        with zipfile.ZipFile(archive_path, "r") as archive:
            bad_member = archive.testzip()
            if bad_member:
                raise RuntimeError(f"Повреждён файл внутри ZIP: {bad_member}")
            exe_names = [
                name for name in archive.namelist()
                if name.lower().endswith(".exe") and not name.endswith("/")
            ]
            x64_names = [name for name in exe_names if is_windows_x64_executable(archive, name)]
            preferred = [
                name for name in x64_names
                if "universal" in os.path.basename(name).lower()
            ]
            if not preferred and len(x64_names) == 1:
                preferred = x64_names
            if not preferred and len(x64_names) > 1:
                # Prefer the generic Stockfish binary, not an architecture-specific fallback.
                generic = [name for name in x64_names if "stockfish" in os.path.basename(name).lower()]
                if len(generic) == 1:
                    preferred = generic
            if len(preferred) != 1:
                raise RuntimeError(
                    "В архиве не найден один однозначный Windows x64 EXE. "
                    f"Найдено EXE: {len(exe_names)}, x64: {len(x64_names)}."
                )
            member = preferred[0]
            with archive.open(member, "r") as source, open(temp_executable, "wb") as target:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    target.write(chunk)

        if os.path.getsize(temp_executable) < 70 * 1024 * 1024:
            raise RuntimeError("Размер Stockfish неожиданно мал — установка отменена.")
        with open(temp_executable, "rb") as executable:
            if executable.read(2) != b"MZ":
                raise RuntimeError("Скачанный файл не является Windows EXE.")

        version = probe_engine(temp_executable)
        if not re.search(r"Stockfish\s+19(?:\D|$)", version, flags=re.IGNORECASE):
            raise RuntimeError(f"Ожидался Stockfish 19, обнаружен: {version}")

        os.replace(temp_executable, executable_path)
        config = load_config(BASE_DIR)
        config["stockfish_path"] = ENGINE_NAME
        save_config(BASE_DIR, config)
        print(f"Установлено успешно: {version}")
        print("Конфигурация переключена на stockfish19.exe. Перезапустите программу.")
        return 0
    except Exception as exc:
        print(f"\nОШИБКА: {exc}")
        return 1
    finally:
        for path in (archive_path, temp_executable):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(install())
