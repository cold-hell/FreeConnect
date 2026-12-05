# -*- coding: utf-8 -*-
"""Тесты надёжности DoH: снимок DNS, откат, восстановление после аварии, SERVFAIL."""
from __future__ import annotations

import json
import socket
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from freeconnect import doh, paths


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = Path(self.tmp.name) / "runtime"
        self.runtime.mkdir(parents=True)
        self._patch = mock.patch.object(paths, "RUNTIME_DIR", self.runtime)
        self._patch.start()
        doh.clear_state()

    def tearDown(self) -> None:
        doh.clear_state()
        self._patch.stop()
        self.tmp.cleanup()


class TestSnapshot(Base):
    def test_save_load_clear(self):
        doh.save_state("Ethernet", ["1.1.1.1", "8.8.8.8"])
        st = doh.load_state()
        self.assertEqual(st["adapter"], "Ethernet")
        self.assertEqual(st["servers"], ["1.1.1.1", "8.8.8.8"])
        doh.clear_state()
        self.assertIsNone(doh.load_state())

    def test_state_is_json_file(self):
        doh.save_state("Ethernet", ["9.9.9.9"])
        raw = (self.runtime / "doh_state.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw)["servers"], ["9.9.9.9"])


class TestRecoverStale(Base):
    def test_restores_previous_dns(self):
        doh.save_state("Ethernet", ["1.1.1.1"])
        calls = {}

        def fake_get_dns(alias):
            return ["127.0.0.1", "8.8.8.8"]

        def fake_set_dns(alias, servers):
            calls["alias"], calls["servers"] = alias, servers
            return True

        with mock.patch.object(doh, "get_dns", fake_get_dns), \
             mock.patch.object(doh, "set_dns", fake_set_dns), \
             mock.patch.object(doh, "reset_dns", lambda a: True):
            ok = doh.DoHManager(log=lambda *_: None).recover_stale()
        self.assertTrue(ok)
        self.assertEqual(calls["servers"], ["1.1.1.1"])
        self.assertIsNone(doh.load_state(), "маркер должен быть удалён")

    def test_noop_when_dns_is_not_ours(self):
        doh.save_state("Ethernet", ["1.1.1.1"])
        with mock.patch.object(doh, "get_dns", lambda a: ["1.1.1.1"]):
            self.assertFalse(doh.DoHManager(log=lambda *_: None).recover_stale())

    def test_noop_without_state(self):
        with mock.patch.object(doh, "get_dns", lambda a: ["127.0.0.1"]):
            self.assertFalse(doh.DoHManager(log=lambda *_: None).recover_stale())


class TestStartStop(Base):
    def _manager(self, prev=None):
        prev = prev if prev is not None else ["1.1.1.1"]

        class FakeProxy:
            def __init__(self, log=None):
                pass

            def start(self):
                return True

            def self_test(self):
                return True

            def alive(self):
                return True

            def stop(self):
                pass

        return (
            mock.patch.object(doh, "DoHProxy", FakeProxy),
            mock.patch.object(doh, "get_active_adapter", lambda: "Ethernet"),
            mock.patch.object(doh, "get_dns", lambda a: list(prev)),
            mock.patch.object(doh, "set_dns", lambda a, s: True),
            mock.patch.object(doh, "restore_dns", lambda a, s: True),
        )

    def test_start_saves_snapshot_and_stop_restores_it(self):
        restored = {}
        with mock.patch.object(doh, "DoHProxy", mock.MagicMock(
                return_value=mock.MagicMock(start=lambda: True, self_test=lambda: True,
                                            alive=lambda: True, stop=lambda: None))), \
             mock.patch.object(doh, "get_active_adapter", lambda: "Ethernet"), \
             mock.patch.object(doh, "get_dns", lambda a: ["1.1.1.1", "8.8.8.8"]), \
             mock.patch.object(doh, "set_dns", lambda a, s: True), \
             mock.patch.object(doh, "restore_dns",
                               lambda a, s: restored.update(alias=a, servers=s) or True):
            mgr = doh.DoHManager(log=lambda *_: None)
            self.assertTrue(mgr.start())
            self.assertTrue(mgr.active)
            st = doh.load_state()
            self.assertEqual(st["servers"], ["1.1.1.1", "8.8.8.8"], "снимок должен быть сохранён")
            mgr.stop()
            self.assertFalse(mgr.active)
        self.assertEqual(restored["servers"], ["1.1.1.1", "8.8.8.8"],
                         "откат должен вернуть ИМЕННО прежние серверы, а не DHCP")
        self.assertIsNone(doh.load_state())

    def test_failed_set_dns_rolls_back(self):
        with mock.patch.object(doh, "DoHProxy", mock.MagicMock(
                return_value=mock.MagicMock(start=lambda: True, self_test=lambda: True,
                                            alive=lambda: True, stop=lambda: None))), \
             mock.patch.object(doh, "get_active_adapter", lambda: "Ethernet"), \
             mock.patch.object(doh, "get_dns", lambda a: ["1.1.1.1"]), \
             mock.patch.object(doh, "set_dns", lambda a, s: False), \
             mock.patch.object(doh, "restore_dns", lambda a, s: True):
            mgr = doh.DoHManager(log=lambda *_: None)
            self.assertFalse(mgr.start())
            self.assertFalse(mgr.active)
        self.assertIsNone(doh.load_state(), "при неудаче маркер не должен оставаться")


class TestServfailAndServe(Base):
    def test_servfail_keeps_id_and_question(self):
        query = doh._build_query("example.com")
        resp = doh._servfail(query)
        self.assertEqual(resp[:2], query[:2], "ID должен сохраниться")
        flags = struct.unpack("!H", resp[2:4])[0]
        self.assertTrue(flags & 0x8000, "QR=1")
        self.assertEqual(flags & 0x0F, 2, "RCODE=SERVFAIL")
        self.assertIn(b"\x07example\x03com\x00", resp, "вопрос должен вернуться клиенту")

    def test_serve_survives_socket_errors(self):
        """OSError на recvfrom (ICMP от Windows) не должен убивать прокси."""
        proxy = doh.DoHProxy(port=0, log=lambda *_: None)
        state = {"calls": 0}

        class FakeSock:
            def recvfrom(self, n):
                state["calls"] += 1
                if state["calls"] <= 3:
                    raise OSError(10054, "WSAECONNRESET")
                raise socket.timeout()

            def close(self):
                pass

        proxy._sock = FakeSock()
        proxy._thread = None
        proxy._stop.clear()
        import threading
        th = threading.Thread(target=proxy._serve, daemon=True)
        proxy._thread = th
        th.start()
        time.sleep(0.4)
        self.assertTrue(th.is_alive(), "поток не должен завершаться на OSError")
        self.assertGreaterEqual(proxy._errors, 3)
        proxy._stop.set()
        th.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
