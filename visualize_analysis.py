"""
Визуализация анализа GEO (Generative Engine Optimization) для P&G.
5 профессиональных графиков в корпоративном стиле McKinsey.

Запуск: python visualize_analysis.py
Результат: charts/ — PNG-файлы графиков
"""

import json
import re
from pathlib import Path
from collections import Counter, defaultdict

import matplotlib.pyplot as plt
import matplotlib
import seaborn as sns
import numpy as np

# Стиль McKinsey: минимализм, читаемость
plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.unicode_minus"] = False
sns.set_style("whitegrid")
sns.set_palette("husl")

# Корпоративная палитра P&G
COLORS = {
    "pg_blue": "#003DA5",      # тёмно-синий P&G
    "blue": "#0066B3",         # синий
    "light_blue": "#4A90D9",   # голубой
    "pale_blue": "#B8D4E8",    # бледно-голубой
    "dark_gray": "#2D2D2D",    # тёмно-серый
    "gray": "#5C5C5C",        # серый
    "light_gray": "#9E9E9E",   # светло-серый
    "accent_red": "#C41E3A",   # акцентный красный (слепые зоны)
    "white": "#FFFFFF",
}

SEGMENT_ORDER = ["брендовые", "категорийные", "сравнительные", "консультационные"]
SEGMENT_LABELS = {
    "брендовые": "Брендовые",
    "категорийные": "Категорийные",
    "сравнительные": "Сравнительные",
    "консультационные": "Консультационные",
}

BRAND_NAMES = {
    "oral_care": "Oral-B",
    "pantene": "Pantene",
    "pampers": "Pampers",
}


def load_brand_config(brand_id: str) -> dict:
    path = Path("brands") / f"{brand_id}.json"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def count_mentions(text: str, terms: list[str]) -> dict:
    text_lower = text.lower()
    counts = {}
    for term in terms:
        n = len(re.findall(re.escape(term.lower()), text_lower))
        if n > 0:
            counts[term] = n
    return counts


def classify_domain(domain: str, domain_types: dict) -> str:
    for dtype, domains in domain_types.items():
        if domain in domains:
            return dtype
    return "Прочее"


def load_brand_data(brand_id: str) -> dict | None:
    """Загружает и агрегирует данные по бренду."""
    results_dir = Path("results") / brand_id
    alice_path = results_dir / "alice_responses.json"
    yandex_path = results_dir / "yandex_alice_results.json"

    if not alice_path.exists():
        return None

    with open(alice_path, encoding="utf-8") as f:
        alice_data = json.load(f)

    config = load_brand_config(brand_id)
    if not config:
        return None

    pg_brands = config.get("pg_brands", [])
    competitors = config.get("competitors", [])
    domain_types = config.get("domain_types", {})

    scraper_data = {}
    if yandex_path.exists():
        with open(yandex_path, encoding="utf-8") as f:
            for item in json.load(f):
                scraper_data[item["query"]] = item.get("query_type", "")

    for item in alice_data:
        item["segment"] = scraper_data.get(item["query"], "другое")

    items_by_seg = defaultdict(list)
    for item in alice_data:
        items_by_seg[item["segment"]].append(item)

    seg_stats = {}
    total_with_pg = 0
    for seg in SEGMENT_ORDER:
        items = items_by_seg.get(seg, [])
        present = sum(1 for it in items if count_mentions(it.get("alice_response", ""), pg_brands))
        absent = len(items) - present
        seg_stats[seg] = {"total": len(items), "present": present, "absent": absent}
        total_with_pg += present

    all_gaps = []
    comp_in_gaps = Counter()
    domain_types_in_gaps = Counter()
    for seg in SEGMENT_ORDER:
        for item in items_by_seg.get(seg, []):
            resp = item.get("alice_response", "")
            pg = count_mentions(resp, pg_brands)
            comp = count_mentions(resp, competitors)
            if not pg:
                all_gaps.append({"segment": seg, "competitors": comp, "sources": item.get("sources", [])})
                for c, n in comp.items():
                    comp_in_gaps[c] += n
                for s in item.get("sources", []):
                    d = s.get("domain", "")
                    if d:
                        domain_types_in_gaps[classify_domain(d, domain_types)] += 1

    return {
        "brand_id": brand_id,
        "name": BRAND_NAMES.get(brand_id, brand_id),
        "total": len(alice_data),
        "total_with_pg": total_with_pg,
        "seg_stats": seg_stats,
        "gaps": all_gaps,
        "comp_in_gaps": comp_in_gaps,
        "domain_types_in_gaps": domain_types_in_gaps,
    }


def setup_style(ax):
    """Минималистичный стиль McKinsey."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(axis="both", colors=COLORS["dark_gray"])
    ax.yaxis.grid(True, linestyle="--", alpha=0.3, color=COLORS["light_gray"])
    ax.set_axisbelow(True)


def chart_1_coverage_by_segment(all_data: list[dict]):
    """График 1: Покрытие P&G по сегментам запросов (все бренды)."""
    fig, ax = plt.subplots(figsize=(10, 6))

    brands = [d["name"] for d in all_data]
    x = np.arange(len(SEGMENT_ORDER))
    width = 0.25

    for i, bdata in enumerate(all_data):
        pcts = []
        for seg in SEGMENT_ORDER:
            s = bdata["seg_stats"].get(seg, {"total": 0, "present": 0})
            pct = (s["present"] / s["total"] * 100) if s["total"] > 0 else 0
            pcts.append(pct)

        offset = (i - len(all_data) / 2 + 0.5) * width
        bars = ax.bar(x + offset, pcts, width, label=bdata["name"],
                     color=[COLORS["pg_blue"], COLORS["blue"], COLORS["light_blue"]][i % 3])

        for j, (bar, v) in enumerate(zip(bars, pcts)):
            y_pos = bar.get_height() + 2 if v > 0 else 3
            ax.text(bar.get_x() + bar.get_width() / 2, y_pos, f"{v:.0f}%",
                    ha="center", va="bottom", fontsize=8, fontweight="bold")

    ax.set_ylabel("Покрытие P&G (%)", fontsize=11, color=COLORS["dark_gray"])
    ax.set_xlabel("Сегмент запросов", fontsize=11, color=COLORS["dark_gray"])
    ax.set_title("Покрытие брендов P&G в ответах Яндекс Алиса по сегментам", fontsize=13, fontweight="bold", pad=15)
    ax.set_xticks(x)
    ax.set_xticklabels([SEGMENT_LABELS[s] for s in SEGMENT_ORDER])
    ax.set_ylim(0, 110)
    ax.legend(loc="upper right", frameon=False)
    setup_style(ax)

    plt.tight_layout()
    plt.savefig("charts/01_coverage_by_segment.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()
    print("  [OK] 01_coverage_by_segment.png")


def chart_2_blind_zones_heatmap(all_data: list[dict]):
    """График 2: Слепые зоны — где P&G проигрывает (по сегментам)."""
    fig, ax = plt.subplots(figsize=(10, 5))

    brands = [d["name"] for d in all_data]
    segments = [SEGMENT_LABELS[s] for s in SEGMENT_ORDER]

    matrix = []
    for bdata in all_data:
        row = []
        for seg in SEGMENT_ORDER:
            s = bdata["seg_stats"].get(seg, {"total": 0, "absent": 0})
            pct_gap = (s["absent"] / s["total"] * 100) if s["total"] > 0 else 0
            row.append(pct_gap)
        matrix.append(row)

    matrix = np.array(matrix)
    im = ax.imshow(matrix, cmap="RdYlGn_r", aspect="auto", vmin=0, vmax=100)

    for i in range(len(brands)):
        for j in range(len(segments)):
            val = matrix[i, j]
            color = "white" if val > 50 else COLORS["dark_gray"]
            ax.text(j, i, f"{val:.0f}%", ha="center", va="center", fontsize=11, fontweight="bold", color=color)

    ax.set_xticks(np.arange(len(segments)))
    ax.set_yticks(np.arange(len(brands)))
    ax.set_xticklabels(segments)
    ax.set_yticklabels(brands)
    ax.set_title("Слепые зоны: доля запросов без упоминания P&G (%)", fontsize=13, fontweight="bold", pad=15)
    plt.colorbar(im, ax=ax, label="% запросов без P&G")
    setup_style(ax)

    plt.tight_layout()
    plt.savefig("charts/02_blind_zones_heatmap.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()
    print("  [OK] 02_blind_zones_heatmap.png")


def chart_3_overall_brand_comparison(all_data: list[dict]):
    """График 3: Общее покрытие по брендам (водопад/сравнение)."""
    fig, ax = plt.subplots(figsize=(8, 5))

    brands = [d["name"] for d in all_data]
    pcts = [d["total_with_pg"] / d["total"] * 100 if d["total"] > 0 else 0 for d in all_data]
    totals = [d["total"] for d in all_data]

    colors = [COLORS["pg_blue"] if p >= 50 else COLORS["accent_red"] for p in pcts]
    bars = ax.barh(brands, pcts, color=colors, height=0.5)

    for bar, pct, total in zip(bars, pcts, totals):
        ax.text(bar.get_width() + 2, bar.get_y() + bar.get_height() / 2,
                f"{pct:.0f}% ({int(total * pct / 100)}/{total})",
                va="center", fontsize=10, fontweight="bold")

    ax.set_xlabel("Покрытие P&G (%)", fontsize=11, color=COLORS["dark_gray"])
    ax.set_title("Общее представленность брендов P&G в Яндекс Алиса", fontsize=13, fontweight="bold", pad=15)
    ax.set_xlim(0, 110)
    setup_style(ax)

    plt.tight_layout()
    plt.savefig("charts/03_overall_brand_comparison.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()
    print("  [OK] 03_overall_brand_comparison.png")


def chart_4_competitors_in_gaps(all_data: list[dict]):
    """График 4: Кто побеждает в слепых зонах (топ конкурентов)."""
    fig, ax = plt.subplots(figsize=(10, 6))

    all_comps = Counter()
    for d in all_data:
        all_comps.update(d["comp_in_gaps"])

    top_comps = all_comps.most_common(10)
    if not top_comps:
        ax.text(0.5, 0.5, "Нет данных о конкурентах в слепых зонах", ha="center", va="center", transform=ax.transAxes)
    else:
        names = [c[0][:20] for c in top_comps]
        counts = [c[1] for c in top_comps]
        colors = [COLORS["accent_red"]] * len(names)
        bars = ax.barh(names[::-1], counts[::-1], color=colors, height=0.6)

        for bar, cnt in zip(bars, counts[::-1]):
            ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height() / 2,
                    str(cnt), va="center", fontsize=10, fontweight="bold")

    ax.set_xlabel("Упоминаний в ответах без P&G", fontsize=11, color=COLORS["dark_gray"])
    ax.set_title("Топ конкурентов в слепых зонах (запросы без P&G)", fontsize=13, fontweight="bold", pad=15)
    setup_style(ax)

    plt.tight_layout()
    plt.savefig("charts/04_competitors_in_gaps.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()
    print("  [OK] 04_competitors_in_gaps.png")


def chart_5_platform_types_blind_zones(all_data: list[dict]):
    """График 5: Слепые зоны по типам площадок (где атаковать)."""
    fig, ax = plt.subplots(figsize=(10, 6))

    all_dtypes = Counter()
    for d in all_data:
        all_dtypes.update(d["domain_types_in_gaps"])

    # Убираем "Прочее" для ясности или оставляем
    items = [(k, v) for k, v in all_dtypes.most_common(8) if v > 0]
    if not items:
        ax.text(0.5, 0.5, "Нет данных по типам площадок", ha="center", va="center", transform=ax.transAxes)
    else:
        names = [x[0][:25] for x in items]
        counts = [x[1] for x in items]
        colors = [COLORS["light_blue"] if i < 3 else COLORS["gray"] for i in range(len(names))]
        bars = ax.barh(names[::-1], counts[::-1], color=colors[::-1], height=0.5)

        for bar, cnt in zip(bars, counts[::-1]):
            ax.text(bar.get_width() + 0.5, bar.get_y() + bar.get_height() / 2,
                    str(cnt), va="center", fontsize=10, fontweight="bold")

    ax.set_xlabel("Цитирований в слепых зонах", fontsize=11, color=COLORS["dark_gray"])
    ax.set_title("Типы площадок в слепых зонах — приоритеты для GEO-атаки", fontsize=13, fontweight="bold", pad=15)
    setup_style(ax)

    plt.tight_layout()
    plt.savefig("charts/05_platform_types_blind_zones.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()
    print("  [OK] 05_platform_types_blind_zones.png")


def main():
    Path("charts").mkdir(exist_ok=True)

    brand_ids = ["oral_care", "pantene", "pampers"]
    all_data = []
    for bid in brand_ids:
        data = load_brand_data(bid)
        if data and data["total"] > 0:
            all_data.append(data)
            print(f"Загружено: {data['name']} ({data['total']} запросов)")

    if not all_data:
        print("Нет данных для визуализации. Запустите analyze_local.py для брендов.")
        return

    print("\nГенерация графиков...")
    chart_1_coverage_by_segment(all_data)
    chart_2_blind_zones_heatmap(all_data)
    chart_3_overall_brand_comparison(all_data)
    chart_4_competitors_in_gaps(all_data)
    chart_5_platform_types_blind_zones(all_data)

    print(f"\nГотово! Графики сохранены в папке charts/")


if __name__ == "__main__":
    main()
