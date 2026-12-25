# -*- coding: utf-8 -*-
"""Тесты hosts-обновления (как service.bat → Update Hosts File)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from freeconnect import hosts

BASE = "127.0.0.1 localhost\n# комментарий\n10.0.0.1 my.router\n"
SAMPLE = ("149.154.167.220 my.telegram.org\n"
          "149.154.167.220 t.me\n"
          "162.159.138.232 discord.com\n"
          "# служебный комментарий\n"
          "not-an-ip example.com\n"
          "149.154.167.220 my.telegram.org\n")


class TestParse(unittest.TestCase):
    def test_parse_filters_garbage_and_dupes(self):
        lines = hosts.parse(SAMPLE)
        self.assertEqual(len(lines), 3)
        self.assertIn("149.154.167.220 t.me", lines)
        self.assertIn("162.159.138.232 discord.com", lines)

    def test_parse_comment_tail(self):
        self.assertEqual(hosts.parse("1.2.3.4 example.com # note"), ["1.2.3.4 example.com"])

    def test_bundled_from_repo_data(self):
        data = Path(__file__).resolve().parents[1] / "data"
        lines = hosts.bundled(data)
        self.assertGreaterEqual(len(lines), 30)
        self.assertTrue(any("t.me" in l for l in lines))
        self.assertTrue(any("discord.com" in l for l in lines))


class TestApply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "hosts"
        self.path.write_text(BASE, encoding="utf-8", newline="\r\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_apply_adds_block_and_preserves_base(self):
        res = hosts.apply(SAMPLE, path=self.path)
        self.assertTrue(res["ok"])
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("127.0.0.1 localhost", text)
        self.assertIn("10.0.0.1 my.router", text)
        self.assertIn(hosts.MARK_BEGIN, text)
        self.assertIn(hosts.MARK_END, text)
        st = hosts.state(path=self.path)
        self.assertTrue(st["applied"])
        self.assertEqual(st["entries"], 3)

    def test_apply_is_idempotent(self):
        hosts.apply(SAMPLE, path=self.path)
        hosts.apply(SAMPLE, path=self.path)
        text = self.path.read_text(encoding="utf-8")
        self.assertEqual(text.count(hosts.MARK_BEGIN), 1)
        self.assertEqual(text.count("149.154.167.220 my.telegram.org"), 1)

    def test_apply_creates_backup(self):
        hosts.apply(SAMPLE, path=self.path)
        bak = self.path.with_name(self.path.name + ".fc-backup")
        self.assertTrue(bak.exists())
        self.assertIn("127.0.0.1 localhost", bak.read_text(encoding="utf-8"))

    def test_apply_updates_existing_block(self):
        hosts.apply(SAMPLE, path=self.path)
        hosts.apply(["1.1.1.1 example.org"], path=self.path)
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("t.me", text)
        self.assertIn("1.1.1.1 example.org", text)
        self.assertEqual(hosts.state(path=self.path)["entries"], 1)

    def test_remove(self):
        hosts.apply(SAMPLE, path=self.path)
        res = hosts.remove(path=self.path)
        self.assertTrue(res["ok"])
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn(hosts.MARK_BEGIN, text)
        self.assertIn("127.0.0.1 localhost", text)
        self.assertFalse(hosts.state(path=self.path)["applied"])

    def test_empty_entries_rejected(self):
        res = hosts.apply(["мусор"], path=self.path)
        self.assertFalse(res["ok"])
        self.assertNotIn(hosts.MARK_BEGIN, self.path.read_text(encoding="utf-8"))

    def test_state_without_file(self):
        st = hosts.state(path=Path(self.tmp.name) / "нет-файла")
        self.assertFalse(st["applied"])
        self.assertEqual(st["entries"], 0)


if __name__ == "__main__":
    unittest.main()
