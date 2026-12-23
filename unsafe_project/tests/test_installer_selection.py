"""Проверка безопасного выбора Windows x64 Stockfish из ZIP."""
import os
import struct
import tempfile
import unittest
import zipfile

from install_stockfish19 import is_windows_x64_executable


def pe_header(machine: int) -> bytes:
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 128)
    data[128:132] = b"PE\0\0"
    struct.pack_into("<H", data, 132, machine)
    return bytes(data)


class InstallerSelectionTests(unittest.TestCase):
    def test_selects_amd64_executable(self):
        # Use a closed path instead of NamedTemporaryFile: Windows does not
        # allow ZipFile to reopen a still-open NamedTemporaryFile by default.
        with tempfile.TemporaryDirectory() as folder:
            archive_path = os.path.join(folder, "engine-test.zip")
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("stockfish-x64.exe", pe_header(0x8664))
                archive.writestr("stockfish-arm64.exe", pe_header(0xAA64))
            with zipfile.ZipFile(archive_path) as archive:
                self.assertTrue(is_windows_x64_executable(archive, "stockfish-x64.exe"))
                self.assertFalse(is_windows_x64_executable(archive, "stockfish-arm64.exe"))

    def test_rejects_non_pe_file(self):
        with tempfile.TemporaryDirectory() as folder:
            archive_path = os.path.join(folder, "invalid-engine-test.zip")
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("not-an-engine.exe", b"just text")
            with zipfile.ZipFile(archive_path) as archive:
                self.assertFalse(is_windows_x64_executable(archive, "not-an-engine.exe"))


if __name__ == "__main__":
    unittest.main()
