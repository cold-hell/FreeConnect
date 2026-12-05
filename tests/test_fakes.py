# -*- coding: utf-8 -*-
"""Тесты замены активных фейков (аналог «Replace active fakes» в zapret)."""
from __future__ import annotations

import unittest
from unittest import mock

from freeconnect import config, fakes, paths, strategies


class TestFakesModule(unittest.TestCase):
    def test_available_lists_bin_files(self):
        items = fakes.available()
        self.assertTrue(items, "список фейков пуст")
        names = {i["name"] for i in items}
        self.assertIn("stun.bin", names)
        for item in items:
            self.assertTrue(item["label"], f"нет подписи у {item['name']}")
            self.assertIn(item["kind"], {"quic", "tls", "stun", "bin", "?"})

    def test_valid_rejects_paths_and_missing(self):
        self.assertEqual(fakes._valid("../config.json"), "")
        self.assertEqual(fakes._valid("нет-такого.bin"), "")
        self.assertEqual(fakes._valid(""), "")
        self.assertEqual(fakes._valid("stun.bin"), "stun.bin")

    def test_save_and_state(self):
        store = dict(config.DEFAULTS)
        with mock.patch.object(config, "load", lambda: dict(store)), \
             mock.patch.object(config, "save", lambda cfg: store.update(cfg)):
            fakes.save("stun.bin", "quic_initial_rutube_ru.bin")
            st = fakes.state()
        self.assertEqual(st["discord"], "stun.bin")
        self.assertEqual(st["game"], "quic_initial_rutube_ru.bin")

    def test_save_drops_invalid(self):
        store = dict(config.DEFAULTS)
        with mock.patch.object(config, "load", lambda: dict(store)), \
             mock.patch.object(config, "save", lambda cfg: store.update(cfg)):
            fakes.save("C:/Windows/notepad.exe", "нет.bin")
            st = fakes.state()
        self.assertEqual(st["discord"], "")
        self.assertEqual(st["game"], "")


class TestFakeOverride(unittest.TestCase):
    def _strategy(self) -> strategies.Strategy:
        return strategies.Strategy(
            id="t", name="T", source_bat="t.bat",
            args=[
                "--filter-udp=19294-19344", "--filter-l7=discord,stun",
                "--dpi-desync=fake",
                "--dpi-desync-fake-discord={BIN}/ACTIVE_DISCORD_UDP.bin",
                "--dpi-desync-fake-stun={BIN}/ACTIVE_DISCORD_UDP.bin",
                "--new",
                "--filter-udp={GAME_UDP}", "--ipset={LISTS}/ipset-all.txt",
                "--dpi-desync=fake", "--dpi-desync-any-protocol=1",
                "--dpi-desync-fake-unknown-udp={BIN}/ACTIVE_GAME_UDP.bin",
            ],
        )

    def test_overrides_applied(self):
        with mock.patch.object(fakes, "overrides",
                               lambda: ("stun.bin", "quic_initial_rutube_ru.bin")):
            args = self._strategy().resolve_args(game_filter=True)
        joined = "\n".join(args)
        self.assertIn("stun.bin", joined)
        self.assertIn("quic_initial_rutube_ru.bin", joined)
        self.assertNotIn("ACTIVE_DISCORD_UDP.bin", joined)
        self.assertNotIn("ACTIVE_GAME_UDP.bin", joined)

    def test_no_choice_keeps_strategy(self):
        with mock.patch.object(fakes, "overrides", lambda: ("", "")):
            args = self._strategy().resolve_args(game_filter=True)
        joined = "\n".join(args)
        self.assertIn("ACTIVE_DISCORD_UDP.bin", joined)
        self.assertIn("ACTIVE_GAME_UDP.bin", joined)

    def test_game_fake_not_touched_when_filter_off(self):
        with mock.patch.object(fakes, "overrides",
                               lambda: ("", "quic_initial_rutube_ru.bin")):
            args = self._strategy().resolve_args(game_filter=False)
        joined = "\n".join(args)
        # порты игры = 12 -> секция не игровая, фейк не подменяется
        self.assertIn("ACTIVE_GAME_UDP.bin", joined)


if __name__ == "__main__":
    unittest.main()
