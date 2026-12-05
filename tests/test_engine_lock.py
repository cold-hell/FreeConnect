# -*- coding: utf-8 -*-
"""Тесты куска 1: блокировки движка и обеззараживание конфига в логах."""
from __future__ import annotations

import threading
import unittest

from freeconnect import app as app_module
from freeconnect.engine import Engine


class FakeProc:
    """Минимальная заглушка Popen для проверки потокобезопасности."""

    def __init__(self) -> None:
        self.returncode = None
        self.terminated = 0
        self.killed = 0

    def poll(self):
        return self.returncode

    def terminate(self) -> None:
        self.terminated += 1
        self.returncode = 0

    def kill(self) -> None:
        self.killed += 1
        self.returncode = -9

    def wait(self, timeout=None):
        return self.returncode


class TestEngineLock(unittest.TestCase):
    def test_concurrent_stop_no_error(self):
        """stop() из нескольких потоков не должен падать и ронять is_running()."""
        engine = Engine()
        engine._proc = FakeProc()   # имитируем запущенный winws
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                for _ in range(50):
                    engine.is_running()
                    engine.stop()
            except BaseException as e:  # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertFalse(errors, f"ошибки в потоках: {errors[:2]}")
        self.assertFalse(engine.is_running())
        self.assertIsNone(engine._proc)

    def test_stop_is_idempotent(self):
        engine = Engine()
        engine.stop()
        engine.stop()
        self.assertFalse(engine.is_running())


class TestSanitizedConfig(unittest.TestCase):
    def test_secrets_masked(self):
        cfg = {
            "vpn_config": "ОГРОМНЫЙ_КЭШ_С_КЛЮЧАМИ",
            "vpn_sub_url": "https://sub.example/token",
            "tg_secret": "deadbeef",
            "vpn_hwid": "hwid-1234",
            "vpn_panel_announce": "текст панели",
            "strategy": "FAKE TLS AUTO",
            "game_filter": True,
        }
        out = app_module._sanitized_config(cfg)
        for secret in ("ОГРОМНЫЙ_КЭШ_С_КЛЮЧАМИ", "sub.example/token", "deadbeef",
                       "hwid-1234", "текст панели"):
            self.assertNotIn(secret, out, f"секрет утёк в архив: {secret}")
        self.assertIn("FAKE TLS AUTO", out)
        self.assertIn("game_filter", out)

    def test_empty_secrets_stay_empty(self):
        out = app_module._sanitized_config({"vpn_config": "", "strategy": "ALT"})
        self.assertIn('"vpn_config": ""', out)


if __name__ == "__main__":
    unittest.main()
