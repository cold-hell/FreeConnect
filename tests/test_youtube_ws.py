# -*- coding: utf-8 -*-
"""Тесты резолвера zapret 2.0.0: YouTube WS и плейсхолдеры winws2."""
from __future__ import annotations

import unittest
from pathlib import Path

from freeconnect import paths, strategies


def _strategy() -> strategies.Strategy:
    return strategies.Strategy(
        id="t", name="T", source_bat="t.bat",
        args=[
            "--wf-tcp-out=80,443,{GAME_TCP}", "--wf-udp-out=443,{GAME_UDP}",
            "{YT_WS_OPTIONS}",
            "--lua-init=@{LUA}/blobs.lua",
            "--template=i", "--new",
            "{YT_WS_PROFILE}",
            "--name=Domain Quic", "--filter-udp=443",
            "--hostlist={LISTS}/list-general.txt", "--new",
            "--name=GameFilter UDP", "--filter-udp={GAME_UDP}",
            "--ipset={LISTS}/ipset-all.txt",
            "--lua-desync=fake:blob=ACTIVE_GAME:repeats=10:payload=all",
        ],
    )


class TestYouTubeWS(unittest.TestCase):
    def test_default_disorder_profile_present(self):
        args = _strategy().resolve_args(game_filter=True, youtube_ws="ws-disorder")
        joined = "\n".join(args)
        self.assertIn("--name=GooglevideoWS", joined)
        self.assertIn("--lua-desync=wssize_fixer:wsize=1:scale=1", joined)
        self.assertTrue(any("wssize-retry.lua" in a for a in args))
        self.assertIn("--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero", args)
        self.assertFalse(any("{" in a or "}" in a for a in args), "остались плейсхолдеры")

    def test_disabled_removes_profile(self):
        args = _strategy().resolve_args(game_filter=True, youtube_ws="disabled")
        joined = "\n".join(args)
        self.assertNotIn("GooglevideoWS", joined)
        self.assertFalse(any("{" in a for a in args))

    def test_ws_fake_variant(self):
        args = _strategy().resolve_args(game_filter=True, youtube_ws="ws-fake")
        joined = "\n".join(args)
        self.assertIn("--blob=gz:0x00000000", args)
        self.assertIn("--lua-desync=fake:blob=gz:", joined)
        self.assertIn("--lua-desync=multidisorder:pos=1,midsld:ip_id=zero", args)

    def test_ws_disorder2_variant(self):
        args = _strategy().resolve_args(game_filter=True, youtube_ws="ws-disorder2")
        self.assertIn("--lua-desync=multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero", args)

    def test_unknown_mode_falls_back_to_default(self):
        args = _strategy().resolve_args(game_filter=True, youtube_ws="что-то")
        self.assertIn("--name=GooglevideoWS", args)

    def test_game_filter_ports(self):
        on = _strategy().resolve_args(game_filter=True, youtube_ws="disabled")
        off = _strategy().resolve_args(game_filter=False, youtube_ws="disabled")
        self.assertIn("--wf-tcp-out=80,443,1024-65535", on)
        self.assertIn("--wf-udp-out=443,1024-65535", on)
        self.assertIn("--filter-udp=1024-65535", on)
        self.assertIn("--wf-tcp-out=80,443,12", off)
        self.assertIn("--wf-udp-out=443,12", off)
        self.assertIn("--filter-udp=12", off)

    def test_lua_path_resolved(self):
        args = _strategy().resolve_args(game_filter=True, youtube_ws="ws-disorder")
        lua = str(paths.RUNTIME_DIR / "lua").replace("\\", "/")
        self.assertIn(f"--lua-init=@{lua}/blobs.lua", args)

    def test_modes_tuple(self):
        self.assertIn("ws-disorder", strategies.YOUTUBE_WS_MODES)
        self.assertEqual(strategies.DEFAULT_YOUTUBE_WS, "ws-disorder")


class TestRealtStrategies(unittest.TestCase):
    """Проверка на реальном strategies.json (формат zapret2).

    Локально берём runtime-файл C:\\FreeConnect\\runtime\\strategies.json,
    а в CI его нет — используем тот же список из data/strategies.json (он в репозитории).
    """

    def _strategies_file(self) -> Path:
        if paths.STRATEGIES_JSON.is_file():
            return paths.STRATEGIES_JSON
        fallback = Path(__file__).resolve().parent.parent / "data" / "strategies.json"
        if fallback.is_file():
            return fallback
        self.skipTest("нет strategies.json ни в runtime, ни в data/")

    def test_loaded_strategies_have_yt_ws(self):
        sts = strategies.load_strategies(path=self._strategies_file(), include_custom=False)
        self.assertGreaterEqual(len(sts), 24)
        names = {s.name for s in sts}
        self.assertIn("ALT14", names)
        self.assertIn("FAKE TLS AUTO ALT4", names)
        for s in sts:
            if s.name == "Default":
                continue
            args = s.resolve_args(game_filter=True, youtube_ws="ws-disorder")
            self.assertTrue(any("GooglevideoWS" in a for a in args), s.name)
            self.assertFalse(any("{" in a for a in args), s.name)


if __name__ == "__main__":
    unittest.main()
