# -*- coding: utf-8 -*-
"""Уточняем валидацию DNS-ответа и приводим тесты DoH в соответствие."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- doh.py
p = ROOT / "freeconnect" / "doh.py"
t = p.read_text(encoding="utf-8")
OLD = '''def _is_dns_response(resp: bytes | None) -> bool:
    """Любой корректный DNS-ответ (включая NXDOMAIN и пустой NOERROR).

    Раньше принимались только ответы «RCODE=0 и есть записи», из-за чего негативные
    ответы (частые AAAA/NXDOMAIN) выбрасывались и клиент вообще не получал ответа.
    """
    return bool(resp) and len(resp) >= 12'''
NEW = '''def _is_dns_response(resp: bytes | None) -> bool:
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
    return i <= len(resp)'''
assert OLD in t, "не найден _is_dns_response"
t = t.replace(OLD, NEW, 1)
p.write_text(t, encoding="utf-8", newline="")
print("doh.py: валидация ответа уточнена")

# ---------------------------------------------------------------- tests
tp = ROOT / "tests" / "test_doh.py"
tt = tp.read_text(encoding="utf-8")

OLD_HELPER = '''def _resp(rcode: int, ancount: int) -> bytes:
    tid = b"\\xab\\xcd"
    flags = struct.pack("!H", 0x8000 | (rcode & 0x0F))  # QR=1 + RCODE
    return tid + flags + struct.pack("!HHHH", 1, ancount, 0, 0)'''
NEW_HELPER = '''def _resp(rcode: int, ancount: int) -> bytes:
    """Ответ DNS с настоящей секцией вопроса (иначе парсер его не примет)."""
    tid = b"\\xab\\xcd"
    flags = struct.pack("!H", 0x8000 | (rcode & 0x0F))  # QR=1 + RCODE
    header = tid + flags + struct.pack("!HHHH", 1, ancount, 0, 0)
    question = b"\\x07example\\x03com\\x00" + struct.pack("!HH", 1, 1)
    return header + question'''
assert OLD_HELPER in tt, "не найден _resp"
tt = tt.replace(OLD_HELPER, NEW_HELPER, 1)

OLD_T = '''    def test_response_ok_true(self):
        self.assertTrue(doh._response_ok(_resp(0, 1)))         # NOERROR + есть ответ

    def test_response_ok_false(self):
        self.assertFalse(doh._response_ok(_resp(3, 0)))        # NXDOMAIN
        self.assertFalse(doh._response_ok(_resp(0, 0)))        # нет ответов
        self.assertFalse(doh._response_ok(b""))                # пусто
        self.assertFalse(doh._response_ok(b"\\x00" * 8))        # короче заголовка'''
NEW_T = '''    def test_valid_response_accepted(self):
        self.assertTrue(doh._is_dns_response(_resp(0, 1)))     # NOERROR + ответ
        # Негативные ответы — это нормальный DNS, клиент должен их получить
        self.assertTrue(doh._is_dns_response(_resp(3, 0)))     # NXDOMAIN
        self.assertTrue(doh._is_dns_response(_resp(0, 0)))     # пустой NOERROR

    def test_garbage_rejected(self):
        self.assertFalse(doh._is_dns_response(b""))            # пусто
        self.assertFalse(doh._is_dns_response(b"\\x00" * 8))    # короче заголовка
        self.assertFalse(doh._is_dns_response(b"not-a-dns-answer"))  # не DNS'''
assert OLD_T in tt, "не найден блок тестов _response_ok"
tt = tt.replace(OLD_T, NEW_T, 1)
tp.write_text(tt, encoding="utf-8", newline="")
print("tests/test_doh.py: обновлены проверки")
