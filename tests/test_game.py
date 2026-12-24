# -*- coding: utf-8 -*-
"""Тесты игрового фильтра (STUN-фейк + ipset).

Ключевые факты, которые защищаем тестами (проверены на живой машине):
  * игровой фейк обязан быть STUN — с QUIC-инициализацией EU-серверы не открываются;
  * ipset обязан быть непустым — иначе игровая секция стратегий не срабатывает вовсе;
  * без сети ничего не ломается: остаётся встроенный список.
"""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from freeconnect import game, paths

STUN = bytes.fromhex("000100642112a442d38a71c52e94b60f") + b"\x00" * 80
QUIC = bytes([0xC8]) + bytes.fromhex("00000001") + b"\x00" * 90


def _nets(count: int) -> list[str]:
    return [f"10.{i // 256}.{i % 256}.0/24" for i in range(count)]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.bin_dir = d / "bin"
        self.lists_dir = d / "lists"
        self.data_dir = d / "data"
        for x in (self.bin_dir, self.lists_dir, self.data_dir):
            x.mkdir(parents=True)
        self._p = [
            mock.patch.object(paths, "BIN_DIR", self.bin_dir),
            mock.patch.object(paths, "LISTS_DIR", self.lists_dir),
        ]
        for x in self._p:
            x.start()

    def tearDown(self):
        for x in self._p:
            x.stop()
        self.tmp.cleanup()


class TestStunFake(Base):
    def test_is_stun(self):
        self.assertTrue(game.is_stun(STUN))
        self.assertFalse(game.is_stun(QUIC))
        self.assertFalse(game.is_stun(b""))

    def test_replaces_quic_with_stun(self):
        (self.bin_dir / "stun2.bin").write_bytes(STUN)
        (self.bin_dir / "ACTIVE_GAME_UDP.bin").write_bytes(QUIC)
        changed = game.ensure_game_fake()
        self.assertTrue(changed)
        self.assertEqual((self.bin_dir / "ACTIVE_GAME_UDP.bin").read_bytes(), STUN)

    def test_keeps_stun_untouched(self):
        (self.bin_dir / "stun2.bin").write_bytes(STUN)
        (self.bin_dir / "ACTIVE_GAME_UDP.bin").write_bytes(STUN)
        self.assertFalse(game.ensure_game_fake())
        self.assertEqual((self.bin_dir / "ACTIVE_GAME_UDP.bin").read_bytes(), STUN)

    def test_no_stun_source_does_nothing(self):
        (self.bin_dir / "ACTIVE_GAME_UDP.bin").write_bytes(QUIC)
        self.assertFalse(game.ensure_game_fake())
        self.assertEqual((self.bin_dir / "ACTIVE_GAME_UDP.bin").read_bytes(), QUIC)


class TestIpset(Base):
    def test_parse(self):
        text = "1.0.0.0/24\n\n# c\nмусор\n1.0.0.0/24\n2.0.0.0/16\n"
        self.assertEqual(game.parse_networks(text), ["1.0.0.0/24", "2.0.0.0/16"])

    def test_ensure_from_bundle(self):
        (self.data_dir / "ipset-all.txt").write_text("\n".join(_nets(1500)), encoding="utf-8")
        n = game.ensure_ipset(self.data_dir)
        self.assertGreaterEqual(n, game.MIN_ENTRIES)
        self.assertTrue(game.status()["ipset_ready"])

    def test_ensure_keeps_existing(self):
        (self.data_dir / "ipset-all.txt").write_text("\n".join(_nets(1500)), encoding="utf-8")
        game.ensure_ipset(self.data_dir)
        first = (self.lists_dir / "ipset-all.txt").read_bytes()
        (self.data_dir / "ipset-all.txt").write_text("\n".join(_nets(2000)), encoding="utf-8")
        game.ensure_ipset(self.data_dir)
        self.assertEqual((self.lists_dir / "ipset-all.txt").read_bytes(), first)

    def test_update_offline_keeps(self):
        (self.data_dir / "ipset-all.txt").write_text("\n".join(_nets(1500)), encoding="utf-8")
        game.ensure_ipset(self.data_dir)
        before = game.count_entries()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("нет сети")):
            res = game.update_ipset(force=True)
        self.assertFalse(res["changed"])
        self.assertIn("недоступен", res["error"])
        self.assertEqual(game.count_entries(), before)

    def test_update_writes_fresh(self):
        payload = "\n".join(_nets(1200)).encode()
        cm = mock.MagicMock()
        cm.__enter__.return_value.read.return_value = payload
        cm.__exit__.return_value = False
        with mock.patch("urllib.request.urlopen", return_value=cm):
            res = game.update_ipset(force=True)
        self.assertTrue(res["changed"])
        self.assertGreaterEqual(res["entries"], game.MIN_ENTRIES)

    def test_rejects_short_list(self):
        (self.data_dir / "ipset-all.txt").write_text("\n".join(_nets(1500)), encoding="utf-8")
        game.ensure_ipset(self.data_dir)
        cm = mock.MagicMock()
        cm.__enter__.return_value.read.return_value = b"1.2.3.0/24\n"
        cm.__exit__.return_value = False
        with mock.patch("urllib.request.urlopen", return_value=cm):
            res = game.update_ipset(force=True)
        self.assertFalse(res["changed"])
        self.assertIn("мало", res["error"])

    def test_skips_within_interval(self):
        (self.lists_dir / game.META_NAME).write_text(str(int(time.time())), encoding="utf-8")
        with mock.patch("urllib.request.urlopen") as up:
            res = game.update_ipset()
        self.assertTrue(res["skipped"])
        up.assert_not_called()


class TestStatus(Base):
    def test_status_fields(self):
        # В zapret 2.0.0 игровой фейк выбирается в настройках (ACTIVE_GAME_UDP.bin),
        # ensure_all его не трогает — проверяем ipset и статус.
        (self.data_dir / "ipset-all.txt").write_text("\n".join(_nets(1500)), encoding="utf-8")
        st = game.ensure_all(self.data_dir)
        self.assertTrue(st["ipset_ready"])
        self.assertGreaterEqual(st["entries"], game.MIN_ENTRIES)


if __name__ == "__main__":
    unittest.main()
