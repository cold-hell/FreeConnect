# -*- coding: utf-8 -*-
"""Тест сторожа winws: замечает смерть процесса и поднимает обход обратно.

Проверяем логику цикла без реального winws: подменяем движок, Event и время.
"""
from __future__ import annotations

import unittest

from freeconnect import app as app_module


class FakeEngine:
    def __init__(self) -> None:
        self.running = False
        self.starts = 0

    def is_running(self) -> bool:
        return self.running

    def stop(self) -> None:
        self.running = False


class FakeTray:
    def __init__(self) -> None:
        self.active = None

    def set_active(self, value) -> None:
        self.active = value


class FakeStop:
    """Event-заглушка: даёт циклу сделать N итераций, потом просит выйти."""

    def __init__(self, iterations: int) -> None:
        self.left = iterations

    def wait(self, timeout: float | None = None) -> bool:
        if self.left <= 0:
            return True
        self.left -= 1
        return False

    def set(self) -> None:
        self.left = 0


class Stub:
    """Минимальный объект с тем, что использует Api._start_engine_watch."""

    def __init__(self, engine: FakeEngine, fixable: bool) -> None:
        self.engine = engine
        self.enabled = True
        self._searching = False
        self.fixable = fixable
        self.tray = FakeTray()
        self.pushes: list[tuple[str, object]] = []
        self.enable_calls = 0

    def enable(self):
        self.enable_calls += 1
        if self.fixable:
            self.engine.running = True
        return {}

    def _push(self, name, payload) -> None:
        self.pushes.append((name, payload))

    def _state(self) -> dict:
        return {"enabled": self.enabled}

    def _stop_engine_watch(self) -> None:
        pass


class TestEngineWatch(unittest.TestCase):
    def test_restarts_dead_engine(self):
        eng = FakeEngine()
        stub = Stub(eng, fixable=True)
        stub._engine_watch_stop = FakeStop(iterations=2)   # две итерации цикла
        app_module.Api._start_engine_watch(stub)
        thread = stub._engine_watch_thread
        thread.join(timeout=15)
        self.assertFalse(thread.is_alive(), "сторож не завершился")
        self.assertGreaterEqual(stub.enable_calls, 1, "сторож не попытался поднять обход")
        self.assertTrue(eng.running, "движок должен быть запущен")
        self.assertTrue(stub.enabled, "обход остаётся включённым после успеха")

    def test_marks_disabled_after_failures(self):
        eng = FakeEngine()
        stub = Stub(eng, fixable=False)
        # 4 итерации: 3 неудачных перезапуска с интервалом 20с -> подменяем время
        stub._engine_watch_stop = FakeStop(iterations=4)
        orig_time = app_module.time.time
        ticks = [1000.0]

        def fake_time():
            ticks[0] += 25.0     # каждая проверка «через 25 секунд»
            return ticks[0]

        app_module.time.time = fake_time
        try:
            app_module.Api._start_engine_watch(stub)
            stub._engine_watch_thread.join(timeout=20)
        finally:
            app_module.time.time = orig_time
        self.assertFalse(stub.enabled, "после 3 неудач обход должен быть помечен выключенным")
        self.assertEqual(stub.tray.active, False, "трей должен показать «выключено»")
        self.assertTrue(any(name == "onError" for name, _ in stub.pushes),
                        "пользователю должно уйти сообщение об ошибке")


if __name__ == "__main__":
    unittest.main()
