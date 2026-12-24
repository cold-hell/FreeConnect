# -*- coding: utf-8 -*-
"""Тесты режимов IPSet-фильтра (loaded / none / any) — как service.bat → IPSet Filter."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from freeconnect import config, game, paths


def _nets(count: int) -> list[str]:
    return [f"10.{i // 256}.{i % 256}.0/24" for i in range(count)]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.lists = d / "lists"
        self.data = d / "data"
        self.lists.mkdir(parents=True)
        self.data.mkdir(parents=True)
        (self.data / "ipset-all.txt").write_text("\n".join(_nets(1500)), encoding="utf-8")
        self._p = mock.patch.object(paths, "LISTS_DIR", self.lists)
        self._p.start()
        self.mode = "loaded"
        self._c = mock.patch.object(config, "load", side_effect=lambda: {"ipset_mode": self.mode})
        self._c.start()

    def tearDown(self):
        self._c.stop()
        self._p.stop()
        self.tmp.cleanup()

    def _ipset(self) -> str:
        p = self.lists / "ipset-all.txt"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def _backup(self) -> str:
        p = self.lists / "ipset-all.txt.backup"
        return p.read_text(encoding="utf-8") if p.exists() else ""


class TestIpsetModes(Base):
    def test_default_loaded_fills_list_and_backup(self):
        self.assertEqual(game.ipset_mode(), "loaded")
        st = game.ensure_all(self.data)
        self.assertTrue(st["ipset_ready"])
        self.assertGreaterEqual(st["entries"], game.MIN_ENTRIES)
        self.assertEqual(st["ipset_mode"], "loaded")
        self.assertGreaterEqual(game._count_text(self._backup()), game.MIN_ENTRIES)

    def test_none_mode(self):
        game.ensure_all(self.data)                    # сначала полный список
        self.mode = "none"
        self.assertEqual(game.apply_ipset_mode("none"), "none")
        self.assertEqual(self._ipset().strip(), "203.0.113.113/32")
        self.assertEqual(game.count_entries(), 1)
        self.assertGreaterEqual(game._count_text(self._backup()), game.MIN_ENTRIES)

    def test_any_mode_empty_file(self):
        game.ensure_all(self.data)
        self.mode = "any"
        game.apply_ipset_mode("any")
        self.assertEqual(self._ipset().strip(), "")
        self.assertEqual(game.count_entries(), 0)

    def test_back_to_loaded_restores_full_list(self):
        game.ensure_all(self.data)
        full = game.count_entries()
        self.mode = "none"
        game.apply_ipset_mode("none")
        self.assertEqual(game.count_entries(), 1)
        self.mode = "loaded"
        game.apply_ipset_mode("loaded")
        self.assertEqual(game.count_entries(), full)

    def test_ensure_all_in_none_mode_does_not_refill(self):
        game.ensure_all(self.data)
        self.mode = "none"
        game.apply_ipset_mode("none")
        st = game.ensure_all(self.data)
        self.assertEqual(st["entries"], 1)
        self.assertEqual(self._ipset().strip(), "203.0.113.113/32")

    def test_update_ipset_skipped_outside_loaded(self):
        game.ensure_all(self.data)
        self.mode = "any"
        game.apply_ipset_mode("any")
        res = game.update_ipset(force=True)
        self.assertTrue(res["skipped"])
        self.assertEqual(game.count_entries(), 0)

    def test_unknown_mode_falls_back_to_loaded(self):
        self.mode = "abracadabra"
        self.assertEqual(game.ipset_mode(), "loaded")

    def test_status_has_mode(self):
        game.ensure_all(self.data)
        self.assertIn("ipset_mode", game.status())


if __name__ == "__main__":
    unittest.main()
