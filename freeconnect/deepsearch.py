"""
Глубокий поиск — генерация собственных стратегий на основе рабочей базы.

Идея (как и просил пользователь): берём рабочую базу (например ALT), мутируем
ключевые «ручки» DPI-десинка winws, тестируем каждую комбинацию вживую и сохраняем
рабочие как «FreeConnect #N». Так программа не зависит от автора zapret.

Мы НЕ знаем внутренностей ТСПУ — просто эмпирически измеряем, что проходит сейчас.
Некорректные комбинации winws отсеиваются сами: процесс мгновенно завершается и
кандидат получает 0 (см. autosearch.evaluate_strategy).
"""
from __future__ import annotations

import random
import threading
from typing import Callable

from . import custom
from .autosearch import StrategyScore, evaluate_strategy
from .engine import Engine
from .strategies import Strategy

# ------------------------------------------------------------------ zapret 2.0.0
# Ручки мутации для winws2 (--lua-desync=...). Значения — из стратегий 2.0.0.
#   repeats — сколько раз повторять fake-пакет (--lua-desync=fake:...:repeats=N);
#   pos     — точки разрыва multidisorder (--lua-desync=multidisorder:pos=...);
#   urepeats — то же для голосовой UDP-секции Discord;
#   ufake   — blob-имя фейка в голосовой секции (ACTIVE_DISCORD → другой блоб).
KNOBS: dict[str, list[str]] = {
    "repeats": ["5", "8", "11", "15"],
    "pos":     ["1,midsld", "1,midsld-1", "1,sld+2,midsld+2,endhost-3", "1,2,3"],
    "midhost": ["midsld-1", "midsld", "sld+2"],      # hostfakesplit: midhost=...
    "seqovl":  ["1", "681", "717"],                  # multisplit: seqovl=...
    "host":    ["www.google.com", "mail.ru"],        # hostfakesplit: host=...
}
UDP_KNOBS: dict[str, list[str]] = {
    "urepeats": ["4", "8", "12"],
    "ufake":    ["quic_steamcomm", "quic_rutube", "stun", "quic_google2"],
}


def _split_sections(args: list[str]) -> list[list[str]]:
    sections, cur = [], []
    for a in args:
        if a == "--new":
            sections.append(cur)
            cur = []
        else:
            cur.append(a)
    sections.append(cur)
    return sections


def _join_sections(sections: list[list[str]]) -> list[str]:
    out: list[str] = []
    for i, sec in enumerate(sections):
        if i:
            out.append("--new")
        out.extend(sec)
    return out


def _lua_set(token: str, key: str, value: str) -> str:
    """Меняет параметр key=... внутри --lua-desync=... (или добавляет его в конец)."""
    parts = token.split(":")
    key_eq = key + "="
    for i, part in enumerate(parts):
        if part.startswith(key_eq):
            parts[i] = key_eq + value
            return ":".join(parts)
    parts.append(key_eq + value)
    return ":".join(parts)


def _is_tcp_section(section: list[str]) -> bool:
    return any(t.startswith("--filter-tcp") for t in section)


def _is_voice_udp_section(section: list[str]) -> bool:
    """Голосовая UDP-секция Discord: есть --filter-udp и l7-фильтр discord/stun."""
    has_udp = any(t.startswith("--filter-udp") for t in section)
    has_l7 = any(t.startswith("--filter-l7") and ("discord" in t or "stun" in t)
                 for t in section)
    return has_udp and has_l7


def mutate(base_args: list[str], knobs: dict[str, str]) -> list[str]:
    """Применяет ручки winws2: TCP-ручки к TCP-секциям, UDP-ручки — к голосовой.

    TCP-секции: repeats меняет `--lua-desync=fake:...:repeats=N`, pos — значение
    `pos=` в `--lua-desync=multidisorder:...`.
    Голосовая секция Discord: urepeats — repeats у fake-токенов, ufake — blob
    `ACTIVE_DISCORD` заменяется на другой блоб (ACTIVE_DISCORD и т.п.).
    Остальные секции не трогаем.
    """
    tcp_knobs = {k: v for k, v in knobs.items() if k in KNOBS}
    udp_knobs = {k: v for k, v in knobs.items() if k in UDP_KNOBS}
    sections = _split_sections(base_args)
    for sec in sections:
        if _is_tcp_section(sec):
            for i, tok in enumerate(sec):
                if not tok.startswith("--lua-desync="):
                    continue
                if tok.startswith("--lua-desync=fake:") and "repeats" in tcp_knobs:
                    tok = _lua_set(tok, "repeats", tcp_knobs["repeats"])
                if ("multidisorder:" in tok or "multisplit:" in tok) and "pos" in tcp_knobs:
                    tok = _lua_set(tok, "pos", tcp_knobs["pos"])
                if "hostfakesplit" in tok and "midhost" in tcp_knobs and "midhost=" in tok:
                    tok = _lua_set(tok, "midhost", tcp_knobs["midhost"])
                if "hostfakesplit" in tok and "host" in tcp_knobs and "host=" in tok:
                    tok = _lua_set(tok, "host", tcp_knobs["host"])
                if "seqovl=" in tok and "seqovl" in tcp_knobs:
                    tok = _lua_set(tok, "seqovl", tcp_knobs["seqovl"])
                sec[i] = tok
        elif udp_knobs and _is_voice_udp_section(sec):
            for i, tok in enumerate(sec):
                if not tok.startswith("--lua-desync=fake:"):
                    continue
                if "urepeats" in udp_knobs:
                    tok = _lua_set(tok, "repeats", udp_knobs["urepeats"])
                if "ufake" in udp_knobs and "blob=ACTIVE_DISCORD" in tok:
                    tok = tok.replace("blob=ACTIVE_DISCORD", "blob=" + udp_knobs["ufake"])
                sec[i] = tok
    return _join_sections(sections)


# Разнообразные базы-структуры (разные семейства приёмов). Даже если НИ ОДНА
# авторская стратегия не работает как есть, мутации поверх нескольких структур
# сильно расширяют охват — так мы не привязаны к одной рабочей базе.
FALLBACK_BASES = ["ALT", "ALT3", "ALT9", "SIMPLE FAKE", "FAKE TLS AUTO", "ALT2"]


def pick_bases(primary: Strategy | None) -> list[Strategy]:
    from .strategies import load_strategies
    by_name = {s.name: s for s in load_strategies(include_custom=False)}
    bases: list[Strategy] = []
    if primary:
        bases.append(primary)
    for name in FALLBACK_BASES:
        s = by_name.get(name)
        if s and all(s.name != b.name for b in bases):
            bases.append(s)
    if not bases:
        bases = list(by_name.values())[:5]
    return bases[:5]


def generate_candidates(bases: list[Strategy], budget: int, seed: int = 0) -> list[Strategy]:
    """Генерирует кандидатов из НЕСКОЛЬКИХ баз: координатный проход + случайные."""
    rng = random.Random(seed or None)
    seen: set[tuple[str, ...]] = set()
    out: list[Strategy] = []
    per_base = max(6, budget // max(1, len(bases)))

    def _add(base: Strategy, knobs: dict[str, str]) -> None:
        args = mutate(base.args, knobs)
        key = tuple(args)
        if key in seen:
            return
        seen.add(key)
        out.append(Strategy(id=f"cand_{len(out)}", name=f"Кандидат {len(out) + 1}",
                            source_bat=f"deepsearch(base={base.name})", args=args))

    # Голосовые ручки идут ПЕРВЫМИ в координатном проходе, чтобы точно попасть в
    # квоту (иначе TCP-ручки её выбирали и голос никогда не менялся).
    all_knobs = {**UDP_KNOBS, **KNOBS}
    for base in bases:
        start = len(out)
        # Часть квоты резервируем под случайные комбинации — они крутят TCP и
        # голос одновременно, гарантируя покрытие голосовых мутаций.
        rand_quota = max(2, per_base // 2)
        coord_quota = per_base - rand_quota
        # 1) координатный проход — по одной ручке за раз (сначала голосовые)
        for knob, values in all_knobs.items():
            for v in values:
                if len(out) - start >= coord_quota or len(out) >= budget:
                    break
                _add(base, {knob: v})
        # 2) случайные комбинации до квоты базы (TCP + голос сразу)
        guard = 0
        while len(out) - start < per_base and len(out) < budget and guard < per_base * 20:
            guard += 1
            _add(base, {k: rng.choice(vs) for k, vs in all_knobs.items()})

    return out[:budget]


def collect_site_candidates(
    base: Strategy,
    engine: Engine | None = None,
    want: int = 5,
    budget: int = 60,
    timeout: float = 5.0,
    settle: float = 4.0,
    services: list[str] | None = None,
    on_progress: Callable[[int, int, Strategy], None] | None = None,
    cancel: threading.Event | None = None,
) -> list[StrategyScore]:
    """Для гайд-режима голоса: генерит кандидатов, у кого Discord открыт ПО САЙТАМ
    (TCP/TLS), и возвращает шорт-лист, ОТСОРТИРОВАННЫЙ по качеству: сперва полноценные
    «All» (Discord+YouTube по сайтам), затем по задержке (быстрейшие первыми). Голос
    здесь НЕ проверяем — его глазами подтвердит человек в живом Discord (единственный
    честный ground truth без залогина).

    Порядок важен: иначе человеку первым предлагался «первый попавшийся» кандидат —
    был реальный баг, когда закрепляли стратегию с задержкой 1038 мс, хотя рядом лежала
    172 мс, и через минуту голос уплывал в 5000 мс. Теперь первым идёт самый быстрый.

    Собираем, пока не наберём `want` полноценных «All» (или не кончится бюджет), чтобы
    у пользователя был запас стратегий для ручного переключения, а не одна.

    winws гасится в конце; выбранного кандидата вызывающий поднимает заново сам.
    """
    from . import tester
    svcs = services or list(tester.DEFAULT_TARGETS.keys())
    bases = pick_bases(base)
    candidates = generate_candidates(bases, budget)
    eng = engine or Engine()
    out: list[StrategyScore] = []
    try:
        for i, cand in enumerate(candidates):
            if cancel is not None and cancel.is_set():
                break
            if on_progress:
                on_progress(i, len(candidates), cand)
            sc = evaluate_strategy(eng, cand, svcs, timeout=timeout, settle=settle)
            disc = next((s for s in sc.services if s.service == "discord"), None)
            if disc and disc.sites_ok:
                out.append(sc)
                # Цель — набрать `want` именно «All» (Discord+YouTube по сайтам); их и
                # предложим/сохраним первыми. Discord-only остаются запасом в хвосте.
                if sum(1 for s in out if _all_sites_ok(s)) >= want:
                    break
    finally:
        eng.stop()
    out.sort(key=_shortlist_sort_key)
    return out


def _all_sites_ok(sc: StrategyScore) -> bool:
    """Все целевые сервисы открыты хотя бы по сайтам (TCP/TLS). В гайд-режиме голос
    подтверждает человек, поэтому «All» здесь = Discord+YouTube по сайтам."""
    return len(sc.services) > 0 and all(s.sites_ok for s in sc.services)


def _shortlist_sort_key(sc: StrategyScore):
    """Сортировка шорт-листа: сперва «All», затем по задержке (меньше — раньше).
    Кандидат без измеренной задержки уезжает в конец."""
    lat = sc.avg_latency_ms
    return (0 if _all_sites_ok(sc) else 1, lat if lat >= 0 else 1e9)


def deep_search(
    base: Strategy,
    services: list[str] | None = None,
    budget: int = 60,
    timeout: float = 5.0,
    settle: float = 4.0,
    engine: Engine | None = None,
    on_progress: Callable[[int, int, Strategy], None] | None = None,
    on_result: Callable[[StrategyScore], None] | None = None,
    on_found: Callable[[Strategy, StrategyScore], None] | None = None,
    cancel: threading.Event | None = None,
    stop_after: int = 0,
    stop_on_all: bool = True,
    max_youtube_only: int = 1,
    min_all: int = 2,
) -> list[StrategyScore]:
    """Перебирает сгенерированных кандидатов, сохраняя рабочих как FreeConnect #N.

    ПРИОРИТЕТ — Discord (голос). Логика сохранения/остановки (по требованию юзера):
      - сохраняем кандидата с рабочим Discord (метка Discord/All) всегда;
      - ютуб-онли сохраняем максимум `max_youtube_only` штук (как запасную), чтобы
        не засорять список и не «останавливаться» на ютубе;
      - `stop_on_all` — останавливаемся, когда найдено `min_all` кандидатов с ВСЕМИ
        сервисами (Discord+голос И YouTube) и НАДЁЖНЫМ голосом (voice_conf=high).
        Даём пользователю не одну, а несколько «All» на выбор (просил друг-тестер);
      - `stop_after` — доп. лимит по числу сохранённых Discord/All (0 = без лимита).
    """
    from . import tester
    svcs = services or list(tester.DEFAULT_TARGETS.keys())
    bases = pick_bases(base)              # мутируем несколько структур, не одну
    candidates = generate_candidates(bases, budget)
    eng = engine or Engine()
    results: list[StrategyScore] = []
    found_discord = 0
    found_all_high = 0
    yt_only_saved = 0
    total = len(candidates)

    try:
        for i, cand in enumerate(candidates):
            if cancel is not None and cancel.is_set():
                break
            if on_progress:
                on_progress(i, total, cand)
            sc = evaluate_strategy(eng, cand, svcs, timeout=timeout, settle=settle)
            results.append(sc)

            ok_services = sc.working_services
            disc_ok = "discord" in ok_services
            all_ok = sc.services_ok == len(svcs) and len(svcs) > 0
            # Уверенность авто-проверки голоса Discord (high/low). Низкая = метрики
            # пограничные (потери/джиттер/большие пакеты) → возможен рвущийся голос
            # или сломанная демонстрация. Такой «All» сохраняем, но НЕ останавливаемся.
            disc_conf = next((s.voice_conf for s in sc.services if s.service == "discord"), "")
            all_ok_high = all_ok and disc_conf == "high"

            # решаем, сохранять ли (приоритет — Discord; ютуб-онли лимитируем)
            keep = False
            if sc.working:
                if disc_ok:
                    keep = True
                elif yt_only_saved < max_youtube_only:
                    keep = True
                    yt_only_saved += 1
            if keep:
                saved = custom.add_custom(cand.args, base_name=(base.name if base else "auto"),
                                          label=sc.result_label())
                sc.strategy = saved
                if disc_ok:
                    found_discord += 1
                if all_ok_high:
                    found_all_high += 1
                if on_found:
                    on_found(saved, sc)
            if on_result:
                on_result(sc)

            if stop_on_all and found_all_high >= max(1, min_all):
                break                       # набрали min_all надёжных All — цель достигнута
            if stop_after and found_discord >= stop_after:
                break
    finally:
        eng.stop()

    results.sort(key=lambda s: s.score, reverse=True)
    return results
