"""
DNS-over-HTTPS для FreeConnect.

Зачем: часть блокировок в РФ — DNS-уровневые: провайдер подменяет ответы (spoofing/
NXDOMAIN), и обход DPI не помогает, потому что домен резолвится в «неправильный» IP
или не резолвится вовсе. DoH шифрует DNS-запросы к доверенному резолверу по HTTPS
(443), то есть они идут через наш обход и провайдер их не видит.

Устройство:
  * локальный DNS-прокси на 127.0.0.1:53 (UDP) внутри процесса;
  * каждый запрос уходит POST'ом (RFC 8484) к DoH-резолверам по IP, параллельно —
    отвечает первый, кто успел (у разных провайдеров «живой» разный);
  * ответ возвращается клиенту.

Надёжность (важно — раньше тут были дыры):
  * ПЕРЕД сменой DNS сохраняем снимок прежних серверов в файл-маркер `doh_state.json`.
    При выключении возвращаем РОВНО их (а не «авто»): у человека мог быть свой
    статический DNS, и сбрасывать его в DHCP нельзя;
  * если приложение убили/упало — при следующем старте `recover_stale()` увидит
    маркер и вернёт прежний DNS (иначе система осталась бы с 127.0.0.1 и без сети);
  * локальный прокси больше НЕ умирает на первой же ошибке чтения сокета
    (на Windows UDP-сокет получает WSAECONNRESET от ICMP — это штатное событие);
  * если upstream не ответил — клиенту сразу уходит SERVFAIL, а не тишина
    (иначе браузер висит по 5 секунд на каждый неудачный резолв);
  * поток-сторож следит, что прокси жив: если умер — восстанавливаем DNS и
    помечаем DoH выключенным.
"""
from __future__ import annotations

import atexit
import json
import os
import socket
import struct
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from . import paths

_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
# Отключает генерацию WSAECONNRESET на UDP-сокете (Windows): иначе ICMP «port
# unreachable» от любого клиента роняет recvfrom и раньше убивал прокси навсегда.
_SIO_UDP_CONNRESET = 0x9800000C

_DOH_URLS = [
    "https://1.1.1.1/dns-query",
    "https://8.8.8.8/dns-query",
    "https://1.0.0.1/dns-query",
    "https://8.8.4.4/dns-query",
]
_FALLBACK_DNS = "8.8.8.8"   # запасной plaintext-резолвер рядом с 127.0.0.1
_STATE_NAME = "doh_state.json"

_executor: ThreadPoolExecutor | None = None
_executor_lock = threading.Lock()


def _pool() -> ThreadPoolExecutor:
    global _executor
    with _executor_lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="doh")
        return _executor


# ---------------------------------------------------------------- DNS wire ---
def _build_query(domain: str, qtype: int = 1) -> bytes:
    tid = os.urandom(2)
    header = tid + b"\x01\x00" + struct.pack("!HHHH", 1, 0, 0, 0)
    qname = b"".join(bytes([len(p)]) + p.encode() for p in domain.split(".")) + b"\x00"
    return header + qname + struct.pack("!HH", qtype, 1)


def _is_dns_response(resp: bytes | None) -> bool:
    """Корректный ли это DNS-ответ: QR=1 и вопрос реально лежит в пакете.

    В отличие от прежней проверки («RCODE=0 и есть записи») принимаем и НЕГАТИВНЫЕ
    ответы — NXDOMAIN и пустой NOERROR: это нормальные ответы DNS, и клиент должен
    их получить, иначе браузер висит по 5 секунд на каждом AAAA/несуществующем имени.
    Мусор (не DNS) при этом по-прежнему отбраковывается.
    """
    if not resp or len(resp) < 16:
        return False
    flags = struct.unpack("!H", resp[2:4])[0]
    if not (flags & 0x8000):          # QR: это должен быть ответ, а не запрос
        return False
    qdcount = struct.unpack("!H", resp[4:6])[0]
    if qdcount < 1:
        return False
    i = 12
    try:
        while i < len(resp) and resp[i] != 0:
            if resp[i] & 0xC0:        # сжатие в секции вопроса недопустимо
                return False
            i += 1 + resp[i]
        i += 1 + 4                    # 0 + QTYPE + QCLASS
    except Exception:  # noqa: BLE001
        return False
    return i <= len(resp)


def _servfail(query: bytes) -> bytes:
    """SERVFAIL на исходный запрос: клиент сразу получит отказ вместо ожидания."""
    if len(query) < 12:
        return b""
    # найдём конец секции вопроса, чтобы вернуть её обратно
    i = 12
    try:
        while i < len(query) and query[i] != 0:
            i += 1 + query[i]
        i += 1 + 4          # нулевой байт + QTYPE + QCLASS
    except Exception:  # noqa: BLE001
        i = 12
    flags = struct.pack("!H", 0x8182)  # QR=1, RD=1, RA=1, RCODE=2 (SERVFAIL)
    header = query[:2] + flags + struct.pack("!HHHH", 1, 0, 0, 0)
    return header + query[12:i]


def _doh_one(url: str, raw: bytes, timeout: float) -> bytes | None:
    try:
        req = urllib.request.Request(
            url, data=raw, method="POST",
            headers={
                "Content-Type": "application/dns-message",
                "Accept": "application/dns-message",
                "User-Agent": "FreeConnect-DoH",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            resp = r.read()
        return resp if _is_dns_response(resp) else None
    except Exception:  # noqa: BLE001
        return None


def _doh_query(raw: bytes, timeout: float = 4.0) -> bytes | None:
    """Параллельный запрос к резолверам; берём первый ответ, остальные не ждём."""
    ex = _pool()
    futures = [ex.submit(_doh_one, url, raw, timeout) for url in _DOH_URLS]
    try:
        for fut in as_completed(futures, timeout=timeout + 0.5):
            resp = fut.result()
            if resp:
                for other in futures:
                    other.cancel()
                return resp
    except TimeoutError:
        pass
    return None


# ------------------------------------------------------------ локальный прокси ---
class DoHProxy:
    """UDP-сервер 127.0.0.1:53, пересылающий запросы в DoH."""

    def __init__(self, host: str = "127.0.0.1", port: int = 53,
                 log: Callable[[str], None] | None = None) -> None:
        self.host = host
        self.port = port
        self._log = log or (lambda *_: None)
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._errors = 0

    def start(self) -> bool:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:  # Windows: не падать от ICMP на UDP
                s.ioctl(_SIO_UDP_CONNRESET, False)
            except Exception:  # noqa: BLE001
                pass
            s.bind((self.host, self.port))
            s.settimeout(0.5)
        except OSError as e:
            self._log(f"DoH: не удалось занять {self.host}:{self.port} ({e})")
            return False
        self._sock = s
        self._stop.clear()
        self._errors = 0
        self._thread = threading.Thread(target=self._serve, daemon=True, name="doh-serve")
        self._thread.start()
        return True

    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def _serve(self) -> None:
        while not self._stop.is_set():
            sock = self._sock
            if sock is None:
                break
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                # Не выходим: на Windows это штатный ICMP-отклик, а не смерть прокси.
                self._errors += 1
                if self._errors in (1, 100, 1000):
                    self._log(f"DoH: сбой чтения сокета (всего {self._errors}) — продолжаю")
                time.sleep(0.05)
                continue
            try:
                _pool().submit(self._handle, data, addr)
            except RuntimeError:
                break   # пул закрыт при остановке

    def _handle(self, data: bytes, addr) -> None:
        resp = _doh_query(data)
        if not resp:
            resp = _servfail(data)
        sock = self._sock
        if not resp or sock is None:
            return
        try:
            sock.sendto(resp, addr)
        except OSError:
            pass

    def self_test(self) -> bool:
        return _is_dns_response(_doh_query(_build_query("cloudflare.com"), timeout=6.0))

    def stop(self) -> None:
        self._stop.set()
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None


# --------------------------------------------------- смена DNS адаптера (PowerShell) ---
def _ps(script: str, timeout: float = 20.0) -> tuple[int, str]:
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script],
            capture_output=True, timeout=timeout, creationflags=_NO_WINDOW,
        )
        return p.returncode, (p.stdout or b"").decode("utf-8", "replace").strip()
    except Exception as e:  # noqa: BLE001
        return 1, str(e)


def get_active_adapter() -> str | None:
    """Физический адаптер с шлюзом по умолчанию (не TUN от VPN)."""
    phys = (
        "$p=@(Get-NetAdapter -Physical -ErrorAction SilentlyContinue "
        "| Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty ifIndex); "
        "(Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway -ne $null "
        "-and $p -contains $_.InterfaceIndex} "
        "| Sort-Object {$_.IPv4DefaultGateway.RouteMetric} "
        "| Select-Object -First 1 -ExpandProperty InterfaceAlias)"
    )
    rc, out = _ps(phys)
    if rc == 0 and out.strip():
        return out.splitlines()[0].strip()
    rc, out = _ps(
        "(Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway -ne $null} "
        "| Sort-Object {$_.IPv4DefaultGateway.RouteMetric} "
        "| Select-Object -First 1 -ExpandProperty InterfaceAlias)"
    )
    return out.splitlines()[0].strip() if (rc == 0 and out.strip()) else None


def get_dns(alias: str) -> list[str]:
    rc, out = _ps(
        f"(Get-DnsClientServerAddress -InterfaceAlias '{alias}' "
        f"-AddressFamily IPv4).ServerAddresses -join ','"
    )
    return [s for s in out.split(",") if s] if rc == 0 else []


def set_dns(alias: str, servers: list[str]) -> bool:
    joined = ",".join(f"'{s}'" for s in servers)
    rc, _ = _ps(
        f"Set-DnsClientServerAddress -InterfaceAlias '{alias}' -ServerAddresses ({joined})"
    )
    if rc != 0:
        return False
    _ps("Clear-DnsClientCache")
    # Проверяем фактическое состояние: команда могла «пройти», но не примениться.
    return sorted(get_dns(alias)) == sorted(servers)


def reset_dns(alias: str) -> bool:
    rc, _ = _ps(f"Set-DnsClientServerAddress -InterfaceAlias '{alias}' -ResetServerAddresses")
    _ps("Clear-DnsClientCache")
    return rc == 0


def restore_dns(alias: str, servers: list[str]) -> bool:
    """Вернуть сохранённые серверы; пустой список = «как выдал DHCP»."""
    ok = set_dns(alias, servers) if servers else reset_dns(alias)
    return ok


# ------------------------------------------------------------------ снимок ---
def state_path():
    return paths.RUNTIME_DIR / _STATE_NAME


def save_state(adapter: str, servers: list[str]) -> None:
    try:
        paths.RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        payload = {"adapter": adapter, "servers": list(servers), "ts": time.time()}
        tmp = state_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(state_path())
    except OSError as e:
        # не критично, но сообщим: без снимка откат будет в DHCP
        pass


def load_state() -> dict | None:
    try:
        return json.loads(state_path().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def clear_state() -> None:
    try:
        state_path().unlink()
    except OSError:
        pass


# ------------------------------------------------------------------ менеджер ---
class DoHManager:
    """Прокси -> self-test -> смена DNS; и откат в сохранённый DNS, а не в DHCP."""

    _serializable = False

    def __init__(self, log: Callable[[str], None] | None = None) -> None:
        self._log = log or (lambda *_: None)
        self._proxy: DoHProxy | None = None
        self._adapter: str | None = None
        self._saved: list[str] = []
        self._active = False
        self._lock = threading.RLock()
        self._watch_stop = threading.Event()
        self._watch: threading.Thread | None = None
        atexit.register(self.stop)

    @property
    def active(self) -> bool:
        return self._active

    # --- восстановление после аварии -------------------------------------
    def recover_stale(self) -> bool:
        """Если прошлый запуск оставил DNS на 127.0.0.1 — вернуть прежние серверы.

        Вызывается на старте приложения: без этого после убийства процесса
        компьютер оставался бы без резолвинга.
        """
        st = load_state()
        if not st:
            return False
        adapter = st.get("adapter") or ""
        servers = st.get("servers") or []
        if not adapter:
            clear_state()
            return False
        current = get_dns(adapter)
        if "127.0.0.1" not in current:
            clear_state()      # DNS уже не наш — откат не нужен
            return False
        ok = restore_dns(adapter, servers)
        self._log(f"DoH: восстановлен DNS на «{adapter}» после аварийного выхода "
                  f"({'ok' if ok else 'не удалось'})")
        clear_state()
        return ok

    # --- включение/выключение --------------------------------------------
    def start(self) -> bool:
        with self._lock:
            if self._active:
                return True
            proxy = DoHProxy(log=self._log)
            if not proxy.start():
                return False
            if not proxy.self_test():
                self._log("DoH: upstream не отвечает — откат")
                proxy.stop()
                return False
            adapter = get_active_adapter()
            if not adapter:
                self._log("DoH: активный адаптер не найден — откат")
                proxy.stop()
                return False
            prev = get_dns(adapter)          # снимок ДО смены
            save_state(adapter, prev)
            if not set_dns(adapter, ["127.0.0.1", _FALLBACK_DNS]):
                self._log("DoH: не удалось сменить DNS адаптера — откат")
                restore_dns(adapter, prev)
                clear_state()
                proxy.stop()
                return False
            self._proxy, self._adapter, self._saved = proxy, adapter, prev
            self._active = True
            self._start_watch()
            self._log(f"DoH включён на «{adapter}» (было: {', '.join(prev) or 'авто'})")
            return True

    def stop(self) -> None:
        with self._lock:
            self._watch_stop.set()
            if not self._active and not self._proxy:
                return
            adapter, saved = self._adapter, list(self._saved)
            if adapter:
                ok = restore_dns(adapter, saved)
                self._log(f"DoH выключен, DNS «{adapter}» -> "
                          f"{', '.join(saved) or 'авто'} ({'ok' if ok else 'ошибка'})")
            if self._proxy:
                self._proxy.stop()
            self._proxy, self._adapter, self._saved = None, None, []
            self._active = False
            if adapter:
                clear_state()

    # --- сторож ----------------------------------------------------------
    def _start_watch(self) -> None:
        self._watch_stop.clear()

        def loop() -> None:
            while not self._watch_stop.wait(5.0):
                proxy = self._proxy
                if proxy is None:
                    return
                if not proxy.alive():
                    self._log("DoH: локальный прокси умер — возвращаю DNS и выключаю DoH")
                    self.stop()
                    return

        self._watch = threading.Thread(target=loop, daemon=True, name="doh-watch")
        self._watch.start()
