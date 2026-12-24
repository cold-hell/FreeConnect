# -*- coding: utf-8 -*-
"""Тесты замены активных фейков (zapret 2.0.0: копирование .bin на ACTIVE-файл)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from freeconnect import fakes, paths

STUN = bytes.fromhex("000100642112a442d38a71c52e94b60f") + b"\x00" * 80
QUIC = bytes([0xC8]) + bytes.fromhex("00000001") + b"\x00" * 90
RUTUBE = bytes([0xC8]) + bytes.fromhex("00000001") + b"\x01" * 90


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir(parents=True)
        (self.bin / "stun.bin").write_bytes(STUN)
        (self.bin / "quic_initial_rutube_ru.bin").write_bytes(RUTUBE)
        (self.bin / "quic_initial_www_google_com.bin").write_bytes(QUIC)
        (self.bin / "ACTIVE_DISCORD_UDP.bin").write_bytes(RUTUBE)
        (self.bin / "ACTIVE_GAME_UDP.bin").write_bytes(STUN)
        self._patch = mock.patch.object(paths, "BIN_DIR", self.bin)
        self._patch.start()

    def tearDown(self) -> None:
        self._patch.stop()
        self.tmp.cleanup()


class TestFakesModule(Base):
    def test_available_lists_bin_files(self):
        names = {i["name"] for i in fakes.available()}
        self.assertIn("stun.bin", names)
        self.assertNotIn("ACTIVE_DISCORD_UDP.bin", names, "ACTIVE-файлы не предлагаем")
        for item in fakes.available():
            self.assertTrue(item["label"])
            self.assertIn(item["kind"], {"quic", "tls", "stun", "bin", "?"})

    def test_state_detects_current_by_hash(self):
        st = fakes.state()
        self.assertEqual(st["discord"], "quic_initial_rutube_ru.bin")
        self.assertEqual(st["game"], "stun.bin")

    def test_save_replaces_active_file(self):
        st = fakes.save("quic_initial_www_google_com.bin", "stun.bin")
        self.assertEqual(st["discord"], "quic_initial_www_google_com.bin")
        self.assertEqual((self.bin / "ACTIVE_DISCORD_UDP.bin").read_bytes(), QUIC)
        self.assertEqual((self.bin / "ACTIVE_GAME_UDP.bin").read_bytes(), STUN)

    def test_save_empty_keeps_existing(self):
        fakes.save("stun.bin", "")
        self.assertEqual((self.bin / "ACTIVE_DISCORD_UDP.bin").read_bytes(), STUN)
        self.assertEqual((self.bin / "ACTIVE_GAME_UDP.bin").read_bytes(), STUN)

    def test_save_drops_invalid(self):
        st = fakes.save("C:/Windows/notepad.exe", "нет.bin")
        self.assertEqual(st["discord"], "quic_initial_rutube_ru.bin")
        self.assertEqual(st["game"], "stun.bin")

    def test_save_keeps_original_backup(self):
        fakes.save("quic_initial_www_google_com.bin", "")
        orig = self.bin / "ACTIVE_DISCORD_UDP.bin.orig"
        self.assertTrue(orig.is_file())
        self.assertEqual(orig.read_bytes(), RUTUBE)

    def test_valid_rejects_paths_and_active(self):
        self.assertEqual(fakes._valid("../config.json"), "")
        self.assertEqual(fakes._valid("нет-такого.bin"), "")
        self.assertEqual(fakes._valid(""), "")
        self.assertEqual(fakes._valid("ACTIVE_DISCORD_UDP.bin"), "")
        self.assertEqual(fakes._valid("stun.bin"), "stun.bin")


if __name__ == "__main__":
    unittest.main()
