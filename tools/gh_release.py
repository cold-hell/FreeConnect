# -*- coding: utf-8 -*-
"""Создаёт GitHub-релиз v0.6.0 и загружает установщик как ассет.

Токен берётся из GITHUB_TOKEN. Ничего не печатает, кроме результата.
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

REPO = "cold-hell/FreeConnect"
TAG = "v0.6.0"
NAME = "FreeConnect 0.6.0"
SETUP = Path(r"C:\Users\Pavel Durov\Desktop\work\deepseek\FreeConnect\installer\Output\FreeConnect-Setup.exe")

BODY = """**Игровой обход**
- Игровой фильтр как в zapret: STUN-пакет-обманка + список подсетей (ipset) — открывает европейские серверы и FACEIT.
- «Steam и Dota без обхода»: трафик Valve и Akamai исключён из десинка, чтобы Dota не теряла связь со Steam.
- Замена активных фейков (аналог «Replace active fakes» из zapret): отдельно для Discord и для игрового трафика, 18 вариантов.

**Удобство**
- «Свои сайты в обход»: домены одним списком, применяются сразу после сохранения.
- Кнопка обновления списков подсетей для игрового обхода.

**Надёжность**
- Сторож winws: если обход упал — поднимает сам, а если не получается, честно показывает «выключено» и пишет причину.
- Telegram: ядро обхода обновляется при запуске, плюс кнопка «Обновить ядро».
- DNS: при аварийном выходе настройки DNS возвращаются к прежним (защита от «остался 127.0.0.1 → нет интернета»).

**Установка:** скачай `FreeConnect-Setup.exe` ниже и запусти. Обновление поверх старой версии — без удаления.

**Проверка целостности (SHA-256):** `{sha}`
"""


def req(url: str, method: str = "GET", data: bytes | None = None,
        headers: dict | None = None, token: str = "") -> tuple[int, bytes]:
    hdrs = {"User-Agent": "FreeConnect", "Accept": "application/vnd.github+json",
            "Authorization": f"bearer {token}"}
    if headers:
        hdrs.update(headers)
    r = urllib.request.Request(url, method=method, data=data, headers=hdrs)
    with urllib.request.urlopen(r, timeout=180) as resp:
        return resp.status, resp.read()


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("нет токена")
        return
    sha = os.environ.get("SETUP_SHA", "")
    body = BODY.replace("{sha}", sha)
    payload = json.dumps({
        "tag_name": TAG, "name": NAME, "body": body,
        "draft": False, "prerelease": False,
    }).encode()

    # если релиз уже есть — обновим его
    try:
        _, raw = req(f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}", token=token)
        existing = json.loads(raw)
        print("релиз уже существует, обновляю:", existing.get("html_url"))
        pid = existing["id"]
        status, raw = req(f"https://api.github.com/repos/{REPO}/releases/{pid}",
                          method="PATCH", data=payload,
                          headers={"Content-Type": "application/json"}, token=token)
        rel = json.loads(raw)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            print("ошибка проверки релиза:", e.code, e.read()[:200])
            return
        status, raw = req(f"https://api.github.com/repos/{REPO}/releases",
                          method="POST", data=payload,
                          headers={"Content-Type": "application/json"}, token=token)
        rel = json.loads(raw)
    print("релиз:", rel.get("html_url"), "| id:", rel.get("id"))

    data = SETUP.read_bytes()
    print(f"установщик: {len(data)/1024/1024:.1f} МБ")
    # удалить старый ассет с тем же именем, если есть
    for asset in rel.get("assets", []) or []:
        if asset.get("name") == SETUP.name:
            req(f"https://api.github.com/repos/{REPO}/releases/assets/{asset['id']}",
                method="DELETE", token=token)
            print("старый ассет удалён")

    upload = (f"https://uploads.github.com/repos/{REPO}/releases/{rel['id']}"
              f"/assets?name={SETUP.name}")
    status, raw = req(upload, method="POST", data=data,
                      headers={"Content-Type": "application/octet-stream"}, token=token)
    asset = json.loads(raw)
    print("ассет загружен:", asset.get("name"), asset.get("size"), "б")
    print("browser_download_url:", asset.get("browser_download_url"))


if __name__ == "__main__":
    main()
