# -*- coding: utf-8 -*-
"""Парсер батников zapret 2.0.0 (winws2) для автообновления стратегий."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from freeconnect import paths, strategy_update as su

SAMPLE2 = (
    "@echo off\r\n"
    'set "BIN=%~dp0bin\\"\r\n'
    'set "LISTS=%~dp0lists\\"\r\n'
    'set "LUA=%~dp0lua\\"\r\n'
    'start "zapret: %~n0" /min "%BIN%winws2.exe" --wf-tcp-out=80,443,%GameFilterTCP% '
    '--wf-udp-out=443,%GameFilterUDP% %YoutubeWSOptions% ^\r\n'
    "\r\n"
    "--blob=zero4:0x00000000 ^\r\n"
    "\r\n"
    '--lua-init=@"%LUA%blobs.lua" ^\r\n'
    "--template=i --new ^\r\n"
    "\r\n"
    "%YoutubeWSProfile% ^\r\n"
    '--name="Domain TLS" ^\r\n'
    "--filter-tcp=80,443 ^\r\n"
    '--hostlist="%LISTS%list-general.txt" ^\r\n'
    "--lua-desync=fake:blob=zero4:repeats=11\r\n"
    "echo done\r\n"
)


class TestWinws2Parse(unittest.TestCase):
    def setUp(self):
        self.s = su.parse_bat_text(SAMPLE2, "general (FAKE TLS AUTO ALT4).bat")

    def test_core_detected(self):
        self.assertEqual(su.detect_core(SAMPLE2), "zapret2")
        self.assertEqual(su.detect_core("winws.exe"), "winws1")

    def test_id_and_name(self):
        self.assertEqual(self.s["id"], "fake_tls_auto_alt4")
        self.assertEqual(self.s["name"], "FAKE TLS AUTO ALT4")

    def test_continuation_and_placeholders(self):
        args = self.s["args"]
        self.assertIn("--wf-tcp-out=80,443,{GAME_TCP}", args)
        self.assertIn("--wf-udp-out=443,{GAME_UDP}", args)
        self.assertIn("{YT_WS_OPTIONS}", args)
        self.assertIn("{YT_WS_PROFILE}", args)
        self.assertIn("--lua-init=@{LUA}/blobs.lua", args)
        self.assertIn("--blob=zero4:0x00000000", args)
        self.assertIn("--name=Domain TLS", args)
        self.assertIn("--hostlist={LISTS}/list-general.txt", args)
        self.assertIn("--lua-desync=fake:blob=zero4:repeats=11", args)

    def test_no_percent_or_caret_left(self):
        for a in self.s["args"]:
            self.assertNotIn("%", a)
            self.assertNotIn("^", a)

    def test_command_tail_cut(self):
        self.assertFalse(any("echo" in a for a in self.s["args"]))

    def test_plain_winws_extract(self):
        line = 'start "z" /min "%~dp0bin\\winws.exe" --wf-tcp=80 --new'
        self.assertEqual(su.extract_winws_args(line), "--wf-tcp=80 --new")


class TestUpdateFromUpstream(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "strategies.json"
        self._p = mock.patch.object(paths, "STRATEGIES_JSON", self.path)
        self._p.start()
        self._e = mock.patch.object(paths, "ensure_dirs", lambda: None)
        self._e.start()

    def tearDown(self):
        self._e.stop()
        self._p.stop()
        self.tmp.cleanup()

    def _run(self, names, texts, min_ok=2):
        def fake_fetch(name, timeout=12.0, attempts=3):
            return texts[name]
        with mock.patch.object(su, "_fetch_bat_names", return_value=names), \
             mock.patch.object(su, "_fetch_bat", side_effect=fake_fetch):
            return su.update_from_upstream(min_ok=min_ok)

    def test_zapret2_format_written(self):
        names = ["general (A).bat", "general (B).bat"]
        texts = {n: SAMPLE2 for n in names}
        n, err = self._run(names, texts)
        self.assertEqual(err, "")
        self.assertEqual(n, 2)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["format"], "zapret2")
        self.assertEqual(len(data["strategies"]), 2)
        self.assertIn("source", data)
        # структура стратегии — как в рантайме
        for s in data["strategies"]:
            self.assertEqual(set(s), {"id", "name", "source_bat", "args"})

    def test_legacy_format_without_marker(self):
        legacy = ('start "z" /min "%~dp0bin\\winws.exe" ^\r\n'
                  "--wf-tcp=80,443 --dpi-desync=fake\r\n")
        names = ["general (A).bat", "general (B).bat"]
        texts = {n: legacy for n in names}
        n, err = self._run(names, texts)
        self.assertEqual(n, 2)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("format", data)

    def test_too_few_does_not_overwrite(self):
        self.path.write_text('{"strategies": []}', encoding="utf-8")
        names = ["general (A).bat"]
        n, err = self._run(names, {names[0]: SAMPLE2}, min_ok=2)
        self.assertEqual(n, 0)
        self.assertIn("мало", err)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"strategies": []})


if __name__ == "__main__":
    unittest.main()
