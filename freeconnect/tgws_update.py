"""Проверка свежести ядра обхода Telegram (Flowseal/tg-ws-proxy).

Ядро вендорено в `freeconnect/tgws` и **само себя не обновляет**: код, который
исполняется в процессе приложения, не должен подменяться по сети. Поэтому модуль
только сообщает, что у upstream вышла новая версия, — она попадёт в следующем
релизе FreeConnect. При этом самая изменчивая часть, пул резервных Cloudflare-доменов,
обновляется внутри ядра самостоятельно (раз в час, прямо с их GitHub).

Модуль намеренно лёгкий: один запрос к GitHub Releases с коротким таймаутом,
результат кэшируется в конфиге. Исключений наружу не бросает.
"""
from __future__ import annotations

import json
import re
import time
from urllib.request import Request

from . import tgproxy

REPO = "Flowseal/tg-ws-proxy"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
CHECK_INTERVAL_H = 12.0   # как часто проверять в фоне
TIMEOUT = 6.0             # короткий: проверка не должна задерживать старт


def _opener():
    """Опенер ядра: он умеет ходить на GitHub по закреплённым адресам с certifi —
    это заметно надёжнее в сетях, где GitHub придушен. Если ядро недоступно,
    откатываемся на обычный urllib."""
    try:
        from .tgws.utils import build_github_opener
        return build_github_opener()
    except Exception:  # noqa: BLE001
        import urllib.request
        return urllib.request.build_opener()


def parse_version(text) -> tuple[int, ...]:
    """Версия -> кортеж чисел. 'v1.11.2' -> (1, 11, 2)."""
    return tuple(int(n) for n in re.findall(r"\d+", str(text or "")))


def is_newer(candidate, current) -> bool:
    """Строго новее ли candidate, чем current (сравниваем по числам)."""
    new, old = parse_version(candidate), parse_version(current)
    if not new:
        return False
    size = max(len(new), len(old))
    new += (0,) * (size - len(new))
    old += (0,) * (size - len(old))
    return new > old


def check(timeout: float = TIMEOUT) -> dict:
    """Спрашивает у GitHub последний релиз ядра. Всегда возвращает словарь:
    {'local', 'latest', 'tag', 'url', 'available', 'error'}."""
    local = tgproxy.core_version()
    out = {"local": local, "latest": "", "tag": "", "url": "",
           "available": False, "error": ""}
    try:
        request = Request(LATEST_URL, headers={
            "User-Agent": "FreeConnect",
            "Accept": "application/vnd.github+json",
        })
        with _opener().open(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out

    tag = str(data.get("tag_name") or "").strip()
    out["tag"] = tag
    out["latest"] = tag.lstrip("v")
    out["url"] = str(data.get("html_url") or "")
    out["available"] = is_newer(out["latest"], local)
    return out


def maybe_check(cfg: dict, interval_h: float = CHECK_INTERVAL_H) -> dict:
    """Проверяет не чаще, чем раз в interval_h часов. Пишет результат в конфиг.
    Возвращает то же, что `check`, плюс флаг 'checked' (делали ли запрос сейчас)."""
    now = time.time()
    last = float(cfg.get("tg_core_checked_at") or 0)
    local = tgproxy.core_version()
    if now - last < interval_h * 3600:
        latest = str(cfg.get("tg_core_latest") or "")
        return {"checked": False, "local": local, "latest": latest, "tag": "",
                "url": "", "available": is_newer(latest, local), "error": ""}

    info = check()
    if not info.get("error"):
        cfg["tg_core_latest"] = info["latest"]
        cfg["tg_core_checked_at"] = now
    return {**info, "checked": True}


# ---------------------------------------------------------------- установка ядра
# Ядро в апстриме — это Python-пакет в каталоге `proxy/` тега. Релизные ассеты
# (exe/dmg/deb) нам не подходят: их нельзя импортировать. Поэтому качаем архив
# исходников тега и забираем из него только `proxy/*.py`.
ZIP_URL = "https://codeload.github.com/Flowseal/tg-ws-proxy/zip/refs/tags/{tag}"
_REQUIRED = ("__init__.py", "config.py", "tg_ws_proxy.py", "balancer.py",
             "bridge.py", "pool.py")


def _proxy_members(archive) -> dict:
    """{имя файла: ZipInfo} для upstream `proxy/*.py` (без __pycache__)."""
    found: dict = {}
    for info in archive.infolist():
        if info.is_dir():
            continue
        parts = info.filename.replace("\\", "/").split("/")
        if "__pycache__" in parts:
            continue
        if len(parts) >= 2 and parts[-2] == "proxy" and parts[-1].endswith(".py"):
            found[parts[-1]] = info
    return found


def _read_version(files: dict, archive) -> str:
    """Версия из `__init__.py` (там строка __version__ = "x.y.z")."""
    info = files.get("__init__.py")
    if info is None:
        return ""
    body = archive.read(info).decode("utf-8", "replace")
    match = re.search(r"__version__\s*=\s*[\"\']([^\"\']+)", body)
    return match.group(1) if match else ""


def install(tag: str, timeout: float = 120.0, log=None) -> dict:
    """Скачивает ядро версии `tag` и раскладывает его в runtime/tgws.

    Возвращает {'ok', 'version', 'files', 'error'}. Прежняя версия сохраняется
    в runtime/tgws_prev — если новая окажется битой, загрузчик сам вернётся к
    вендоренной копии, а человек сможет откатиться.
    """
    import io
    import json as _json
    import shutil
    import zipfile

    from . import paths, tgws_loader

    def _log(msg: str) -> None:
        if log:
            try:
                log(msg)
            except Exception:  # noqa: BLE001
                pass

    tag = (tag or "").strip()
    if not tag:
        return {"ok": False, "version": "", "files": 0, "error": "не указан тег"}
    url = ZIP_URL.format(tag=tag)
    _log(f"tgws: качаю ядро {tag}…")
    try:
        request = Request(url, headers={"User-Agent": "FreeConnect"})
        with _opener().open(request, timeout=timeout) as response:
            data = response.read()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "version": "", "files": 0,
                "error": f"скачать не удалось: {type(exc).__name__}: {exc}"}

    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "version": "", "files": 0,
                "error": f"архив битый: {exc}"}

    with archive:
        files = _proxy_members(archive)
        missing = [name for name in _REQUIRED if name not in files]
        if missing:
            return {"ok": False, "version": "", "files": 0,
                    "error": f"в архиве нет файлов ядра: {', '.join(missing)}"}
        version = _read_version(files, archive)
        want = tag.lstrip("v")
        if version and want and not version.startswith(want) and not want.startswith(version):
            return {"ok": False, "version": version, "files": 0,
                    "error": f"версия в архиве ({version}) не совпадает с тегом ({tag})"}

        dest = tgws_loader.runtime_dir()
        prev = dest.parent / "tgws_prev"
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                shutil.rmtree(prev, ignore_errors=True)
                dest.rename(prev)
            dest.mkdir(parents=True, exist_ok=True)
            manifest = {"repo": REPO, "ref": tag, "version": version, "files": {}}
            import hashlib
            for name, info in sorted(files.items()):
                body = archive.read(info)
                (dest / name).write_bytes(body)
                manifest["files"][name] = {
                    "sha256": hashlib.sha256(body).hexdigest(), "size": len(body)}
            (dest / "UPSTREAM.json").write_text(
                _json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            # лицензию апстрима сохраняем рядом, если она есть в архиве
            for entry in archive.infolist():
                name = entry.filename.lower()
                if "license" in name and "tg-ws-proxy" in name:
                    try:
                        (dest / "LICENSE-tg-ws-proxy.txt").write_bytes(archive.read(entry))
                    except Exception:  # noqa: BLE001
                        pass
                    break
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "version": version, "files": 0,
                    "error": f"запись ядра не удалась: {exc}"}

    tgws_loader.reset_cache()
    if not tgws_loader.runtime_dir().is_dir():
        return {"ok": False, "version": version, "files": 0,
                "error": "ядро не установилось"}
    active = tgws_loader.version()
    _log(f"tgws: ядро обновлено до {active} ({len(files)} файлов)")
    return {"ok": True, "version": active, "files": len(files), "error": ""}


def auto_update(log=None, timeout: float = TIMEOUT) -> dict:
    """Обновление при запуске приложения: проверить и, если есть новее, поставить.

    Ничего не бросает: при любой ошибке приложение продолжает работать на том
    ядре, что есть. Возвращает {'checked','updated','local','latest','error'}.
    """
    out = {"checked": False, "updated": False, "local": tgproxy.core_version(),
           "latest": "", "error": ""}

    def _log(msg: str) -> None:
        if log:
            try:
                log(msg)
            except Exception:  # noqa: BLE001
                pass

    try:
        info = check(timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    out["checked"] = True
    out["local"] = info.get("local") or out["local"]
    out["latest"] = info.get("latest") or ""
    if info.get("error"):
        out["error"] = info["error"]
        return out
    if not info.get("available"):
        _log(f"tgws: ядро актуально ({out['local']})")
        return out
    _log(f"tgws: вышло ядро {out['latest']} (у нас {out['local']}) — обновляю")
    result = install(info.get("tag") or "", timeout=max(timeout, 60.0), log=log)
    out["updated"] = bool(result.get("ok"))
    if not result.get("ok"):
        out["error"] = result.get("error", "не удалось обновить")
        _log(f"tgws: обновление не удалось — {out['error']}")
    else:
        out["local"] = result.get("version") or out["local"]
    return out
