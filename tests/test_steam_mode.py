# -*- coding: utf-8 -*-
"""Тесты режима «Steam/Dota без обхода»."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from freeconnect import config, paths, steam


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.lists = Path(self.tmp.name) / "lists"
        self.lists.mkdir(parents=True)
        (self.lists / "ipset-exclude-user.txt").write_text(
            "203.0.113.113/32\n146.75.0.0/16\n", encoding="utf-8")
        self._patches = [
            mock.patch.object(paths, "LISTS_DIR", self.lists),
            mock.patch.object(paths, "RUNTIME_DIR", Path(self.tmp.name) / "runtime"),
        ]
        for p in self._patches:
            p.start()
        self.store = dict(config.DEFAULTS)
        self._cfg = [
            mock.patch.object(config, "load", lambda: dict(self.store)),
            mock.patch.object(config, "save", lambda cfg: self.store.update(cfg)),
        ]
        for p in self._cfg:
            p.start()

    def tearDown(self) -> None:
        for p in self._cfg + self._patches:
            p.stop()
        self.tmp.cleanup()

    def _file(self) -> str:
        return (self.lists / "ipset-exclude-user.txt").read_text(encoding="utf-8")


class TestSteamMode(Base):
    def test_apply_adds_block_and_keeps_existing(self):
        n = steam.apply(True)
        text = self._file()
        self.assertGreater(n, 0)
        self.assertIn(steam.MARK_BEGIN, text)
        self.assertIn("146.75.0.0/16", text, "старые исключения должны остаться")
        self.assertIn("2.16.0.0/13", text)
        self.assertIn("155.133.224.0/19", text)

    def test_apply_is_idempotent(self):
        steam.apply(True)
        first = self._file()
        steam.apply(True)
        self.assertEqual(first, self._file(), "повторное включение не должно дублировать блок")

    def test_disable_removes_block_only(self):
        steam.apply(True)
        steam.apply(False)
        text = self._file()
        self.assertNotIn(steam.MARK_BEGIN, text)
        self.assertIn("146.75.0.0/16", text)
        self.assertIn("203.0.113.113/32", text)

    def test_is_enabled_reflects_file(self):
        steam.apply(False)
        self.assertFalse(steam.is_enabled())
        steam.apply(True)
        self.assertTrue(steam.is_enabled())

    def test_ensure_applies_when_missing(self):
        self.store[steam.SETTING] = True
        n = steam.ensure()
        self.assertGreater(n, 0)
        self.assertIn(steam.MARK_BEGIN, self._file())

    def test_ensure_removes_when_disabled(self):
        steam.apply(True)
        self.store[steam.SETTING] = False
        steam.ensure()
        self.assertNotIn(steam.MARK_BEGIN, self._file())

    def test_ensure_noop_when_already_correct(self):
        steam.apply(True)
        before = self._file()
        self.assertEqual(steam.ensure(), 0)
        self.assertEqual(before, self._file())

    def test_valve_ranges_cover_dota_servers(self):
        import ipaddress
        nets = [ipaddress.ip_network(c) for c in steam.VALVE_RANGES]
        # типичные адреса игровых серверов Valve
        for ip in ("155.133.225.10", "162.254.192.5", "185.25.180.1"):
            addr = ipaddress.ip_address(ip)
            self.assertTrue(any(addr in n for n in nets), f"{ip} не покрыт")


if __name__ == "__main__":
    unittest.main()
