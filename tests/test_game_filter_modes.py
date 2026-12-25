# -*- coding: utf-8 -*-
"""Тесты режимов Game Filter (all / tcp / udp + свои диапазоны портов)."""
from __future__ import annotations

import unittest
from unittest import mock

from freeconnect import config, strategies
from tests.test_youtube_ws import _strategy


class TestPortRange(unittest.TestCase):
    def test_valid_ranges(self):
        for s in ("1024-65535", "1024", "1", "65535", "1024-1934,1936-65535", " 1024 - 65535 "):
            self.assertTrue(strategies.valid_port_range(s), s)

    def test_invalid_ranges(self):
        for s in ("", "0", "65536", "1024-1000", "abc", "1024-", "-5", "01-100",
                  "1024;65535", "1024-65535,", "1-2-3"):
            self.assertEqual(strategies.valid_port_range(s), "", s)


class TestGameFilterPorts(unittest.TestCase):
    def test_off(self):
        self.assertEqual(strategies.game_filter_ports({"game_filter": False}), ("12", "12"))

    def test_all(self):
        cfg = {"game_filter": True, "game_filter_mode": "all"}
        self.assertEqual(strategies.game_filter_ports(cfg), ("1024-65535", "1024-65535"))

    def test_udp_only(self):
        cfg = {"game_filter": True, "game_filter_mode": "udp"}
        self.assertEqual(strategies.game_filter_ports(cfg), ("12", "1024-65535"))

    def test_tcp_only(self):
        cfg = {"game_filter": True, "game_filter_mode": "tcp"}
        self.assertEqual(strategies.game_filter_ports(cfg), ("1024-65535", "12"))

    def test_custom_ranges(self):
        cfg = {"game_filter": True, "game_filter_mode": "all",
               "game_filter_tcp_range": "27000-27100", "game_filter_udp_range": "27015-27050"}
        self.assertEqual(strategies.game_filter_ports(cfg), ("27000-27100", "27015-27050"))

    def test_invalid_range_falls_back(self):
        cfg = {"game_filter": True, "game_filter_mode": "udp",
               "game_filter_udp_range": "99999", "game_filter_tcp_range": "abc"}
        self.assertEqual(strategies.game_filter_ports(cfg), ("12", "1024-65535"))

    def test_force_on_overrides_config(self):
        cfg = {"game_filter": False, "game_filter_mode": "all"}
        self.assertEqual(strategies.game_filter_ports(cfg, force_on=True),
                         ("1024-65535", "1024-65535"))
        self.assertEqual(strategies.game_filter_ports({"game_filter": True}, force_on=False),
                         ("12", "12"))


class TestResolveGameFilter(unittest.TestCase):
    def _resolve(self, cfg, **kw):
        with mock.patch.object(config, "load", return_value=cfg):
            return _strategy().resolve_args(**kw)

    def test_udp_only_mode_in_winws2_args(self):
        args = self._resolve({"game_filter": True, "game_filter_mode": "udp"},
                             youtube_ws="disabled")
        self.assertIn("--wf-tcp-out=80,443,12", args)
        self.assertIn("--wf-udp-out=443,1024-65535", args)
        self.assertIn("--filter-udp=1024-65535", args)

    def test_tcp_only_mode_in_winws2_args(self):
        args = self._resolve({"game_filter": True, "game_filter_mode": "tcp"},
                             youtube_ws="disabled")
        self.assertIn("--wf-tcp-out=80,443,1024-65535", args)
        self.assertIn("--wf-udp-out=443,12", args)
        self.assertIn("--filter-udp=12", args)

    def test_custom_range_applied(self):
        args = self._resolve({"game_filter": True, "game_filter_mode": "all",
                              "game_filter_tcp_range": "27000-27100",
                              "game_filter_udp_range": "27015-27050"},
                             youtube_ws="disabled")
        self.assertIn("--wf-tcp-out=80,443,27000-27100", args)
        self.assertIn("--wf-udp-out=443,27015-27050", args)
        self.assertIn("--filter-udp=27015-27050", args)

    def test_off_via_config(self):
        args = self._resolve({"game_filter": False}, youtube_ws="disabled")
        self.assertIn("--wf-tcp-out=80,443,12", args)
        self.assertIn("--filter-udp=12", args)


if __name__ == "__main__":
    unittest.main()
