"""
Локальный анализ представленности P&G в Яндекс Алиса AI.

Использование:
    python analyze_local.py oral_care
    python analyze_local.py baby_care
"""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

SEGMENT_NAMES = {
    "брендовые": "Брендовые",
    "категорийные": "Категорийные",
    "сравнительные": "Сравнительные",
    "консультационные": "Консультационные",
}
SEGMENT_ORDER = ["брендовые", "категорийные", "сравнительные", "консультационные"]

WINNER_MARKERS = [
    "лучше выбрать", "рекомендуется", "побеждает", "преимущество у",
    "оптимальный выбор", "лучший вариант", "стоит выбрать",
    "лидер", "признанный лидер", "превосходит", "выигрывает",
    "более продвинут", "рекомендуем", "лучше подходит",
    "предпочтительн", "однозначно лучше", "выбор номер один",
    "наилучший", "топовый", "первое место",
]


def load_brand_config(brand_id: str) -> dict:
    path = Path("brands") / f"{brand_id}.json"
    if not path.exists():
        available = [f.stem for f in Path("brands").glob("*.json") if not f.stem.startswith("_")]
        print(f"Бренд '{brand_id}' не найден. Доступные: {', '.join(available)}")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def classify_domain(domain: str, domain_types: dict) -> str:
    for dtype, domains in domain_types.items():
        if domain in domains:
            return dtype
    return "Прочее"


def count_mentions(text: str, terms: list[str]) -> dict[str, int]:
    text_lower = text.lower()
    counts = {}
    for term in terms:
        n = len(re.findall(re.escape(term.lower()), text_lower))
        if n > 0:
            counts[term] = n
    return counts


def total_mentions(text: str, terms: list[str]) -> int:
    return sum(count_mentions(text, terms).values())


def detect_winner(alice_response: str, pg_brands: list[str], competitors: list[str]) -> str:
    """Эвристика: кого Алиса рекомендует в сравнительном ответе.
    Возвращает: 'pg', 'competitor', 'neutral'.
    Двухэтапный алгоритм:
      1) Proximity — ищем маркеры рекомендации и бренд рядом (±80 символов).
      2) Fallback — ratio упоминаний (если перевес >1.5x).
    """
    text = alice_response.lower()

    pg_near = 0
    comp_near = 0
    window = 80

    for marker in WINNER_MARKERS:
        for m in re.finditer(re.escape(marker), text):
            start = max(0, m.start() - window)
            end = min(len(text), m.end() + window)
            vicinity = text[start:end]
            pg_hit = any(re.search(re.escape(b.lower()), vicinity) for b in pg_brands)
            comp_hit = any(re.search(re.escape(c.lower()), vicinity) for c in competitors)
            if pg_hit and not comp_hit:
                pg_near += 1
            elif comp_hit and not pg_hit:
                comp_near += 1

    if pg_near > comp_near:
        return "pg"
    if comp_near > pg_near:
        return "competitor"

    pg_count = total_mentions(text, pg_brands)
    comp_count = total_mentions(text, competitors)

    if pg_count == 0 and comp_count == 0:
        return "neutral"
    if pg_count >= comp_count * 1.5:
        return "pg"
    if comp_count >= pg_count * 1.5:
        return "competitor"
    return "neutral"


def count_lists_in_text(text: str) -> int:
    """Количество элементов списков/буллитов в тексте."""
    patterns = [
        r'(?m)^\s*[-•●►]\s+',
        r'(?m)^\s*\d{1,2}[.)]\s+',
    ]
    total = 0
    for p in patterns:
        total += len(re.findall(p, text))
    return total


def pct(a: int, b: int) -> str:
    return f"{a * 100 // max(b, 1)}%"


def bar(value: int, max_val: int, width: int = 20) -> str:
    filled = round(value / max(max_val, 1) * width)
    return "█" * filled + "░" * (width - filled)


def main():
    if len(sys.argv) < 2:
        available = [f.stem for f in Path("brands").glob("*.json") if not f.stem.startswith("_")]
        print("Использование: python analyze_local.py <brand_id>")
        print(f"Доступные бренды: {', '.join(available)}")
        return

    brand_id = sys.argv[1]
    config = load_brand_config(brand_id)
    results_dir = Path("results") / brand_id
    output_file = results_dir / "analysis_report.md"

    pg_brands = config["pg_brands"]
    competitors = config["competitors"]
    domain_types = config.get("domain_types", {})

    with open(results_dir / "alice_responses.json", encoding="utf-8") as f:
        alice_data = json.load(f)

    scraper_data = {}
    sp = results_dir / "yandex_alice_results.json"
    if sp.exists():
        with open(sp, encoding="utf-8") as f:
            for item in json.load(f):
                scraper_data[item["query"]] = item.get("query_type", "")

    source_contents: dict = {}
    sc = results_dir / "source_contents.json"
    if sc.exists():
        with open(sc, encoding="utf-8") as f:
            source_contents = json.load(f)

    for item in alice_data:
        item["segment"] = scraper_data.get(item["query"], "другое")

    items_by_seg = defaultdict(list)
    for item in alice_data:
        items_by_seg[item["segment"]].append(item)

    # ── Подсчёт основных метрик ──

    total = len(alice_data)
    seg_stats = {}
    total_with_pg = 0

    for seg in SEGMENT_ORDER:
        items = items_by_seg.get(seg, [])
        present = sum(1 for it in items if count_mentions(it.get("alice_response", ""), pg_brands))
        absent = len(items) - present
        seg_stats[seg] = {"total": len(items), "present": present, "absent": absent}
        total_with_pg += present

    total_without_pg = total - total_with_pg

    all_domains = Counter()
    for item in alice_data:
        for s in item.get("sources", []):
            d = s.get("domain", "")
            if d:
                all_domains[d] += 1

    # ── Блок 1: Домены и типы площадок по сегментам ──

    domains_by_seg: dict[str, Counter] = {}
    domain_types_by_seg: dict[str, Counter] = {}
    for seg in SEGMENT_ORDER:
        seg_domains: Counter = Counter()
        seg_dtypes: Counter = Counter()
        for item in items_by_seg.get(seg, []):
            for s in item.get("sources", []):
                d = s.get("domain", "")
                if d:
                    seg_domains[d] += 1
                    seg_dtypes[classify_domain(d, domain_types)] += 1
        domains_by_seg[seg] = seg_domains
        domain_types_by_seg[seg] = seg_dtypes

    # ── Блок 2: Победитель в сравнительных запросах ──

    comparison_results: list[dict] = []
    for item in items_by_seg.get("сравнительные", []):
        resp = item.get("alice_response", "")
        winner = detect_winner(resp, pg_brands, competitors)
        pg_n = total_mentions(resp, pg_brands)
        comp_n = total_mentions(resp, competitors)
        comparison_results.append({
            "query": item["query"],
            "winner": winner,
            "pg_mentions": pg_n,
            "comp_mentions": comp_n,
        })

    wins_pg = sum(1 for c in comparison_results if c["winner"] == "pg")
    wins_comp = sum(1 for c in comparison_results if c["winner"] == "competitor")
    wins_neutral = sum(1 for c in comparison_results if c["winner"] == "neutral")

    # ── Блок 3: E-E-A-T анализ контента источников ──

    domain_text_lengths: dict[str, list[int]] = defaultdict(list)
    domain_list_counts: dict[str, list[int]] = defaultdict(list)
    all_text_lengths: list[int] = []
    all_list_counts: list[int] = []

    for domain, data in source_contents.items():
        text = data.get("text", "")
        if text.startswith("["):
            continue
        tlen = len(text)
        if tlen < 50:
            continue
        lists = count_lists_in_text(text)
        domain_text_lengths[domain].append(tlen)
        domain_list_counts[domain].append(lists)
        all_text_lengths.append(tlen)
        all_list_counts.append(lists)

    avg_text_len = int(sum(all_text_lengths) / max(len(all_text_lengths), 1))
    avg_list_count = round(sum(all_list_counts) / max(len(all_list_counts), 1), 1)

    top_domains_for_eeat = all_domains.most_common(10)
    eeat_rows: list[dict] = []
    for domain, cite_count in top_domains_for_eeat:
        lengths = domain_text_lengths.get(domain, [])
        lists = domain_list_counts.get(domain, [])
        if lengths:
            avg_len = int(sum(lengths) / len(lengths))
            avg_lists = round(sum(lists) / len(lists), 1)
        else:
            avg_len = 0
            avg_lists = 0.0
        eeat_rows.append({
            "domain": domain,
            "citations": cite_count,
            "avg_len": avg_len,
            "avg_lists": avg_lists,
        })

    # ── Блок 4: Матрица слепых зон ──

    all_gaps: list[dict] = []
    for seg in SEGMENT_ORDER:
        for item in items_by_seg.get(seg, []):
            resp = item.get("alice_response", "")
            pg = count_mentions(resp, pg_brands)
            comp = count_mentions(resp, competitors)
            if not pg:
                all_gaps.append({
                    "query": item["query"],
                    "segment": seg,
                    "competitors": comp,
                    "sources": [s.get("domain", "") for s in item.get("sources", [])],
                })

    blind_spot_matrix: dict[str, dict] = defaultdict(lambda: {
        "comp_counter": Counter(),
        "domains": Counter(),
        "queries": [],
    })
    for g in all_gaps:
        for d in g["sources"]:
            if d:
                dtype = classify_domain(d, domain_types)
                blind_spot_matrix[dtype]["domains"][d] += 1
                for c in g["competitors"]:
                    blind_spot_matrix[dtype]["comp_counter"][c] += g["competitors"][c]
                blind_spot_matrix[dtype]["queries"].append(g["query"])

    # ── Построение отчёта ──

    r: list[str] = []
    w = r.append

    w(f"# Анализ представленности {config['name']} (P&G) в Яндекс Алиса AI")
    w("")
    w(f"> **{total}** запросов · **{len(all_domains)}** уникальных источников · "
      f"**{total_with_pg}/{total}** ответов с P&G ({pct(total_with_pg, total)})")
    w("")
    w("---")
    w("")

    # ── СВОДКА ──

    w("## 1. Сводка по сегментам запросов")
    w("")
    w("| Сегмент | Запросов | P&G есть | P&G нет | Покрытие | |")
    w("|---------|---------|----------|---------|----------|---|")
    for seg in SEGMENT_ORDER:
        s = seg_stats.get(seg, {"total": 0, "present": 0, "absent": 0})
        name = SEGMENT_NAMES.get(seg, seg)
        visual = bar(s["present"], s["total"], 15)
        w(f"| **{name}** | {s['total']} | {s['present']} | {s['absent']} | **{pct(s['present'], s['total'])}** | `{visual}` |")
    w(f"| **ИТОГО** | **{total}** | **{total_with_pg}** | **{total_without_pg}** | **{pct(total_with_pg, total)}** | |")
    w("")

    # ── КАЖДЫЙ СЕГМЕНТ ──

    for seg in SEGMENT_ORDER:
        items = items_by_seg.get(seg, [])
        if not items:
            continue

        name = SEGMENT_NAMES.get(seg, seg)
        s = seg_stats[seg]

        w("---")
        w("")
        w(f"## {name} запросы ({s['total']} шт.)")
        w("")
        w(f"> P&G упоминается в **{s['present']}/{s['total']}** ответах (**{pct(s['present'], s['total'])}**)")
        w("")
        w("| # | Запрос | P&G | Конкуренты | Источников |")
        w("|---|--------|-----|------------|------------|")

        seg_comp = Counter()

        for i, item in enumerate(items, 1):
            resp = item.get("alice_response", "")
            pg = count_mentions(resp, pg_brands)
            comp = count_mentions(resp, competitors)
            src_count = len(item.get("sources", []))

            for k, v in comp.items():
                seg_comp[k] += v

            if pg:
                pg_str = ", ".join(sorted(set(k.lower() for k in pg)))
                mark = "✅"
            else:
                pg_str = "—"
                mark = "❌"

            comp_str = ", ".join(sorted(set(k.lower() for k in comp))) if comp else "—"
            w(f"| {i} | {item['query']} | {mark} {pg_str} | {comp_str} | {src_count} |")

        w("")
        if seg_comp:
            w(f"**Топ конкурентов ({name}):** " + ", ".join(f"{c}({n})" for c, n in seg_comp.most_common(8)))
            w("")

    # ── БЛОК 1: КРОСС-АНАЛИЗ ДОМЕНОВ ПО СЕГМЕНТАМ ──

    w("---")
    w("")
    w("## 2. Кросс-анализ: Домены и типы площадок по сегментам")
    w("")
    w("Какие источники Алиса использует в каждом типе запросов.")
    w("")

    for seg in SEGMENT_ORDER:
        name = SEGMENT_NAMES.get(seg, seg)
        sd = domains_by_seg.get(seg, Counter())
        st = domain_types_by_seg.get(seg, Counter())
        if not sd:
            continue

        w(f"### {name}")
        w("")

        w("**ТОП-5 доменов:**")
        w("")
        w("| # | Домен | Тип площадки | Цитирований |")
        w("|---|-------|-------------|-------------|")
        for i, (domain, cnt) in enumerate(sd.most_common(5), 1):
            dtype = classify_domain(domain, domain_types)
            w(f"| {i} | {domain} | {dtype} | {cnt} |")
        w("")

        w("**ТОП-3 типа площадок:**")
        w("")
        w("| # | Тип площадки | Цитирований | Доля |")
        w("|---|-------------|-------------|------|")
        seg_total_cite = sum(st.values())
        for i, (dtype, cnt) in enumerate(st.most_common(3), 1):
            w(f"| {i} | {dtype} | {cnt} | {pct(cnt, seg_total_cite)} |")
        w("")

    # ── БЛОК 2: ПОБЕДИТЕЛЬ В СРАВНИТЕЛЬНЫХ ──

    w("---")
    w("")
    w("## 3. Анализ победителя в сравнительных запросах")
    w("")

    total_comp = len(comparison_results)
    if total_comp:
        w(f"> Из **{total_comp}** сравнительных запросов: "
          f"**P&G побеждает в {wins_pg}** · "
          f"**Конкуренты в {wins_comp}** · "
          f"**Нейтрально {wins_neutral}**")
        w("")

        w("| Победитель | Запросов | Доля | |")
        w("|-----------|---------|------|---|")
        w(f"| ✅ P&G | {wins_pg} | {pct(wins_pg, total_comp)} | `{bar(wins_pg, total_comp, 15)}` |")
        w(f"| ❌ Конкуренты | {wins_comp} | {pct(wins_comp, total_comp)} | `{bar(wins_comp, total_comp, 15)}` |")
        w(f"| ⚖️ Нейтрально | {wins_neutral} | {pct(wins_neutral, total_comp)} | `{bar(wins_neutral, total_comp, 15)}` |")
        w("")

        w("**Детализация по запросам:**")
        w("")
        w("| # | Запрос | Победитель | P&G упом. | Конк. упом. | Ratio |")
        w("|---|--------|-----------|-----------|------------|-------|")
        for i, cr in enumerate(comparison_results, 1):
            winner_label = {"pg": "✅ P&G", "competitor": "❌ Конкурент", "neutral": "⚖️ Нейтр."}[cr["winner"]]
            total_m = cr["pg_mentions"] + cr["comp_mentions"]
            ratio = f"{cr['pg_mentions']}:{cr['comp_mentions']}"
            w(f"| {i} | {cr['query']} | {winner_label} | {cr['pg_mentions']} | {cr['comp_mentions']} | {ratio} |")
        w("")
    else:
        w("*Нет сравнительных запросов для анализа.*")
        w("")

    # ── БЛОК 3: E-E-A-T АНАЛИЗ КОНТЕНТА ──

    w("---")
    w("")
    w("## 4. Анализ контента источников (E-E-A-T)")
    w("")

    if all_text_lengths:
        median_len = sorted(all_text_lengths)[len(all_text_lengths) // 2]
        w(f"> Средняя статья, которую берёт Алиса: **{avg_text_len:,}** символов "
          f"(медиана: **{median_len:,}**) и содержит **{avg_list_count}** элементов списков.")
        w("")
        w(f"Проанализировано **{len(all_text_lengths)}** источников.")
        w("")

        w("### Характеристики ТОП-10 цитируемых доменов")
        w("")
        w("| # | Домен | Цитирований | Сред. длина (симв.) | Сред. списков |")
        w("|---|-------|-------------|---------------------|---------------|")
        for i, row in enumerate(eeat_rows, 1):
            len_str = f"{row['avg_len']:,}" if row["avg_len"] else "н/д"
            lists_str = str(row["avg_lists"]) if row["avg_len"] else "н/д"
            w(f"| {i} | {row['domain']} | {row['citations']} | {len_str} | {lists_str} |")
        w("")

        long_articles = [l for l in all_text_lengths if l >= 5000]
        short_articles = [l for l in all_text_lengths if l < 2000]
        w("### Распределение длины контента")
        w("")
        w("| Категория | Кол-во | Доля |")
        w("|-----------|--------|------|")
        w(f"| Короткие (<2 000 симв.) | {len(short_articles)} | {pct(len(short_articles), len(all_text_lengths))} |")
        w(f"| Средние (2 000–5 000 симв.) | {len(all_text_lengths) - len(long_articles) - len(short_articles)} | {pct(len(all_text_lengths) - len(long_articles) - len(short_articles), len(all_text_lengths))} |")
        w(f"| Длинные (≥5 000 симв.) | {len(long_articles)} | {pct(len(long_articles), len(all_text_lengths))} |")
        w("")
    else:
        w("*source_contents.json не найден или пуст.*")
        w("")

    # ── ПРОБЕЛЫ ──

    w("---")
    w("")
    w(f"## 5. Пробелы: запросы без P&G ({len(all_gaps)} из {total})")
    w("")

    gaps_by_seg = defaultdict(list)
    for g in all_gaps:
        gaps_by_seg[g["segment"]].append(g)

    for seg in SEGMENT_ORDER:
        seg_gaps = gaps_by_seg.get(seg, [])
        if not seg_gaps:
            continue
        name = SEGMENT_NAMES.get(seg, seg)
        w(f"### {name} ({len(seg_gaps)} пробелов)")
        w("")
        w("| Запрос | Конкуренты вместо P&G | Топ-3 источника |")
        w("|--------|-----------------------|-----------------|")
        for g in seg_gaps:
            comp = ", ".join(sorted(set(k.lower() for k in g["competitors"]))) or "—"
            src = ", ".join(g["sources"][:3]) or "—"
            w(f"| {g['query']} | {comp} | {src} |")
        w("")

    # ── БЛОК 4: МАТРИЦА СЛЕПЫХ ЗОН (ACTION PLAN) ──

    w("---")
    w("")
    w("## 6. Матрица слепых зон (Action Plan)")
    w("")
    w("Группировка пробелов по типам площадок: кто побеждает и куда атаковать.")
    w("")

    if blind_spot_matrix:
        w("| Тип площадки | Запросов без P&G | Победитель (конкуренты) | Целевые домены для атаки P&G |")
        w("|-------------|-----------------|------------------------|------------------------------|")

        sorted_types = sorted(
            blind_spot_matrix.items(),
            key=lambda x: sum(x[1]["domains"].values()),
            reverse=True,
        )
        for dtype, data in sorted_types:
            n_queries = len(set(data["queries"]))
            top_comps = data["comp_counter"].most_common(3)
            comp_str = ", ".join(f"{c}({n})" for c, n in top_comps) if top_comps else "—"
            top_domains = data["domains"].most_common(3)
            dom_str = ", ".join(f"{d}({n})" for d, n in top_domains)
            w(f"| **{dtype}** | {n_queries} | {comp_str} | {dom_str} |")
        w("")

        w("### Детализация по типам площадок")
        w("")
        for dtype, data in sorted_types:
            unique_queries = sorted(set(data["queries"]))
            if not unique_queries:
                continue
            w(f"**{dtype}** ({len(unique_queries)} запросов без P&G):")
            w("")
            w("- Конкуренты: " + (", ".join(f"{c}({n})" for c, n in data["comp_counter"].most_common(5)) or "—"))
            w("- Домены: " + ", ".join(f"{d}({n})" for d, n in data["domains"].most_common(5)))
            w("- Запросы: " + "; ".join(unique_queries[:5]))
            if len(unique_queries) > 5:
                w(f"  _(и ещё {len(unique_queries) - 5})_")
            w("")
    else:
        w("*Нет пробелов для построения матрицы.*")
        w("")

    # ── ИСТОЧНИКИ ──

    w("---")
    w("")
    w(f"## 7. Источники ({len(all_domains)} доменов)")
    w("")
    w("### Топ-25 площадок")
    w("")
    w("| # | Домен | Тип | Цитирований | |")
    w("|---|-------|-----|-------------|---|")
    max_cite = all_domains.most_common(1)[0][1] if all_domains else 1
    for i, (domain, count) in enumerate(all_domains.most_common(25), 1):
        dtype = classify_domain(domain, domain_types)
        visual = bar(count, max_cite, 12)
        w(f"| {i} | {domain} | {dtype} | {count} | `{visual}` |")

    w("")
    w("### По типам площадок")
    w("")
    type_counts = Counter()
    for domain in all_domains:
        type_counts[classify_domain(domain, domain_types)] += all_domains[domain]
    total_cit = sum(type_counts.values())
    max_type = type_counts.most_common(1)[0][1] if type_counts else 1

    w("| Тип | Цитирований | Доля | |")
    w("|-----|-------------|------|---|")
    for dtype, count in type_counts.most_common():
        visual = bar(count, max_type, 15)
        w(f"| {dtype} | {count} | {pct(count, total_cit)} | `{visual}` |")

    # ── ПЛОЩАДКИ БЕЗ P&G ──

    w("")
    w("### Площадки без контента P&G (цитируются ≥2 раз)")
    w("")

    pg_absent = []
    for domain, data in source_contents.items():
        text = data.get("text", "")
        if text.startswith("["):
            continue
        if not count_mentions(text, pg_brands) and all_domains.get(domain, 0) >= 2:
            pg_absent.append((domain, all_domains[domain], classify_domain(domain, domain_types)))
    pg_absent.sort(key=lambda x: -x[1])

    if pg_absent:
        w("| # | Домен | Тип | Цитирований |")
        w("|---|-------|-----|-------------|")
        for i, (domain, count, dtype) in enumerate(pg_absent[:20], 1):
            w(f"| {i} | **{domain}** | {dtype} | {count} |")
    w("")

    # ── КЛЮЧЕВЫЕ ВЫВОДЫ ──

    w("---")
    w("")
    w("## 8. Ключевые выводы")
    w("")

    comp_total = Counter()
    pg_total = Counter()
    for item in alice_data:
        resp = item.get("alice_response", "")
        for k, v in count_mentions(resp, pg_brands).items():
            pg_total[k] += v
        for k, v in count_mentions(resp, competitors).items():
            comp_total[k] += v

    w("**Бренды P&G:** " + ", ".join(f"{b}({n})" for b, n in pg_total.most_common(10)))
    w("")
    w("**Конкуренты:** " + ", ".join(f"{c}({n})" for c, n in comp_total.most_common(10)))
    w("")

    w("### Основные находки")
    w("")
    w(f"1. **Общее покрытие:** {total_with_pg}/{total} ({pct(total_with_pg, total)})")
    for seg in SEGMENT_ORDER:
        s = seg_stats.get(seg, {"total": 0, "present": 0})
        name = SEGMENT_NAMES.get(seg, seg)
        idx = SEGMENT_ORDER.index(seg) + 2
        w(f"{idx}. **{name}:** {s['present']}/{s['total']} ({pct(s['present'], s['total'])})")

    if total_comp:
        w(f"6. **Сравнительные: P&G побеждает** в {wins_pg}/{total_comp} ({pct(wins_pg, total_comp)}) запросах")

    top_comp = comp_total.most_common(3)
    if top_comp:
        w(f"7. **Главные конкуренты:** {', '.join(f'{c}({n})' for c, n in top_comp)}")

    if all_domains:
        top_d = all_domains.most_common(1)[0]
        w(f"8. **Топ площадка:** {top_d[0]} ({top_d[1]} цитирований)")

    w(f"9. **Площадок без P&G:** {len(pg_absent)}")

    if all_text_lengths:
        w(f"10. **Средний контент источника:** {avg_text_len:,} символов, {avg_list_count} списков")

    w("")

    # ── СОХРАНЕНИЕ ──

    report_text = "\n".join(r)
    output_file.write_text(report_text, encoding="utf-8")

    print(f"\nОтчёт: {output_file}")
    print(f"Размер: {len(report_text):,} символов\n")
    for seg in SEGMENT_ORDER:
        s = seg_stats.get(seg, {"total": 0, "present": 0})
        name = SEGMENT_NAMES.get(seg, seg)
        print(f"  {name:20s}: {s['present']}/{s['total']} ({pct(s['present'], s['total'])})")
    print(f"  {'ИТОГО':20s}: {total_with_pg}/{total} ({pct(total_with_pg, total)})")
    if total_comp:
        print(f"\n  Сравнительные — P&G побеждает: {wins_pg}/{total_comp} | Конкуренты: {wins_comp}/{total_comp} | Нейтрально: {wins_neutral}/{total_comp}")
    if all_text_lengths:
        print(f"  E-E-A-T — Средняя длина: {avg_text_len:,} симв. | Списков: {avg_list_count}")


if __name__ == "__main__":
    main()
