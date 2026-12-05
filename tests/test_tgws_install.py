# -*- coding: utf-8 -*-
"""Тесты обновления ядра Telegram: загрузчик из runtime, установка, авто-обновление."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from freeconnect import paths, tgproxy, tgws_loader, tgws_update

CORE_FILES = {
    "__init__.py": 'from .config import proxy_config\n__version__ = "1.11.4"\n',
    "config.py": "def proxy_config(*a, **k):\n    return {}\n",
    "tg_ws_proxy.py": "class TgWsProxy:\n    pass\n",
    "balancer.py": "class _B:\n    domains = ['a.example']\nbalancer = _B()\n",
    "bridge.py": "# bridge\n",
    "pool.py": "# pool\n",
}


def _zip_bytes(files: dict[str, str], root: str = "Flowseal-tg-ws-proxy-abc1234") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in files.items():
            zf.writestr(f"{root}/proxy/{name}", body)
        zf.writestr(f"{root}/LICENSE-tg-ws-proxy.txt", "license")
        zf.writestr(f"{root}/README.md", "# readme")
        zf.writestr(f"{root}/proxy/__pycache__/x.pyc", "junk")
    return buf.getvalue()


class FakeResponse:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False


class FakeOpener:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self.calls = 0

    def open(self, request, timeout=None):
        self.calls += 1
        return FakeResponse(self._data)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = Path(self.tmp.name) / "runtime"
        self.runtime.mkdir(parents=True)
        self._patches = [
            mock.patch.object(paths, "RUNTIME_DIR", self.runtime),
            mock.patch.object(paths, "BIN_DIR", self.runtime / "bin"),
            mock.patch.object(paths, "LISTS_DIR", self.runtime / "lists"),
        ]
        for p in self._patches:
            p.start()
        tgws_loader.reset_cache()

    def tearDown(self) -> None:
        tgws_loader.reset_cache()
        for p in self._patches:
            p.stop()
        self.tmp.cleanup()


class TestLoader(Base):
    def test_bundled_when_no_runtime_core(self):
        config, proxy, version, source = tgws_loader.core()
        self.assertTrue(version)
        self.assertEqual(source.name, "tgws")

    def test_runtime_core_wins(self):
        dest = tgws_loader.runtime_dir()
        dest.mkdir(parents=True)
        for name, body in CORE_FILES.items():
            (dest / name).write_text(body, encoding="utf-8")
        tgws_loader.reset_cache()
        _c, _p, version, source = tgws_loader.core()
        self.assertEqual(version, "1.11.4")
        self.assertEqual(source, dest)
        self.assertEqual(tgproxy.core_version(), "1.11.4")

    def test_broken_runtime_falls_back(self):
        dest = tgws_loader.runtime_dir()
        dest.mkdir(parents=True)
        (dest / "__init__.py").write_text("raise RuntimeError('битое ядро')\n", encoding="utf-8")
        (dest / "config.py").write_text("", encoding="utf-8")
        (dest / "tg_ws_proxy.py").write_text("", encoding="utf-8")
        tgws_loader.reset_cache()
        _c, _p, version, source = tgws_loader.core()
        self.assertEqual(source.name, "tgws", "должен вернуться к вендоренному ядру")
        self.assertNotEqual(version, "unknown")


class TestInstall(Base):
    def test_members_and_version(self):
        data = _zip_bytes(CORE_FILES)
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = tgws_update._proxy_members(zf)
            version = tgws_update._read_version(members, zf)
        self.assertEqual(version, "1.11.4")
        self.assertIn("tg_ws_proxy.py", members)
        self.assertNotIn("__pycache__/x.pyc", "".join(members))

    def test_install_writes_core(self):
        opener = FakeOpener(_zip_bytes(CORE_FILES))
        with mock.patch.object(tgws_update, "_opener", return_value=opener):
            res = tgws_update.install("v1.11.4")
        self.assertTrue(res["ok"], res.get("error"))
        dest = tgws_loader.runtime_dir()
        for name in ("__init__.py", "tg_ws_proxy.py", "balancer.py"):
            self.assertTrue((dest / name).is_file(), f"нет {name}")
        manifest = json.loads((dest / "UPSTREAM.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "1.11.4")
        self.assertIn("tg_ws_proxy.py", manifest["files"])
        self.assertEqual(tgproxy.core_version(), "1.11.4")

    def test_install_rejects_wrong_version(self):
        opener = FakeOpener(_zip_bytes(CORE_FILES))
        with mock.patch.object(tgws_update, "_opener", return_value=opener):
            res = tgws_update.install("v1.12.0")
        self.assertFalse(res["ok"])
        self.assertIn("не совпадает", res["error"])

    def test_install_keeps_prev_copy(self):
        opener = FakeOpener(_zip_bytes(CORE_FILES))
        with mock.patch.object(tgws_update, "_opener", return_value=opener):
            self.assertTrue(tgws_update.install("v1.11.4")["ok"])
            self.assertTrue(tgws_update.install("v1.11.4")["ok"])
        self.assertTrue((self.runtime / "tgws_prev").is_dir())


class TestAutoUpdate(Base):
    def test_updates_when_newer(self):
        info = {"local": "1.11.2", "latest": "1.11.4", "tag": "v1.11.4",
                "available": True, "error": ""}
        with mock.patch.object(tgws_update, "check", return_value=info), \
             mock.patch.object(tgws_update, "install",
                               return_value={"ok": True, "version": "1.11.4",
                                             "files": 6, "error": ""}) as inst:
            res = tgws_update.auto_update()
        self.assertTrue(res["checked"])
        self.assertTrue(res["updated"])
        inst.assert_called_once()

    def test_no_update_when_current(self):
        info = {"local": "1.11.4", "latest": "1.11.4", "tag": "v1.11.4",
                "available": False, "error": ""}
        with mock.patch.object(tgws_update, "check", return_value=info), \
             mock.patch.object(tgws_update, "install") as inst:
            res = tgws_update.auto_update()
        self.assertFalse(res["updated"])
        inst.assert_not_called()

    def test_network_error_is_not_fatal(self):
        info = {"local": "1.11.2", "latest": "", "tag": "", "available": False,
                "error": "URLError: нет сети"}
        with mock.patch.object(tgws_update, "check", return_value=info):
            res = tgws_update.auto_update()
        self.assertFalse(res["updated"])
        self.assertIn("нет сети", res["error"])


if __name__ == "__main__":
    unittest.main()
