"""
Визуализация анализа GEO (Generative Engine Optimization) для P&G.
5 профессиональных графиков в корпоративном стиле.

Использование:
    python visualize_report.py
"""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib
# Шрифт с поддержкой кириллицы
matplotlib.rcParams["font.family"] = ["DejaVu Sans", "Arial", "sans-serif"]
matplotlib.rcParams["axes.unicode_minus"] = False
import seaborn as sns
sns.set_style("white")
sns.set_context("notebook", font_scale=1.1)

# Корпоративная палитра P&G
COLORS = {
    "pg_blue": "#003366",      # тёмно-синий
    "accent_blue": "#1E88E5",  # акцентный синий
    "light_blue": "#64B5F6",   # голубой
    "pale_blue": "#B3D9FF",    # бледно-голубой
    "dark_gray": "#37474F",    # тёмно-серый
    "medium_gray": "#607D8B",  # серый
    "accent_red": "#D32F2F",   # акцентный красный (слепые зоны)
    "red_light": "#EF5350",    # светло-красный
}
PALETTE = [COLORS["pg_blue"], COLORS["accent_blue"], COLORS["light_blue"]]
GAP_PALETTE = [COLORS["accent_red"], COLORS["red_light"], COLORS["medium_gray"]]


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

    scraper_data = {}
    if yandex_path.exists():
        with open(yandex_path, encoding="utf-8") as f:
            for item in json.load(f):
                scraper_data[item["query"]] = item.get("query_type", "другое")

    config = load_brand_config(brand_id)
    if not config:
        return None

    pg_brands = config.get("pg_brands", [])
    competitors = config.get("competitors", [])
    domain_types = config.get("domain_types", {})
    brand_name = config.get("name", brand_id)

    SEGMENT_ORDER = ["брендовые", "категорийные", "сравнительные", "консультационные"]

    items_by_seg = defaultdict(list)
    for item in alice_data:
        seg = scraper_data.get(item["query"], "другое")
        item["segment"] = seg
        items_by_seg[seg].append(item)

    seg_stats = {}
    total_with_pg = 0
    all_gaps = []
    gap_competitors = Counter()
    domain_types_in_gaps = Counter()

    for seg in SEGMENT_ORDER:
        items = items_by_seg.get(seg, [])
        present = sum(1 for it in items if count_mentions(it.get("alice_response", ""), pg_brands))
        absent = len(items) - present
        seg_stats[seg] = {"total": len(items), "present": present, "absent": absent, "pct": (present * 100 // max(len(items), 1)) if items else 0}
        total_with_pg += present

        for it in items:
            resp = it.get("alice_response", "")
            pg = count_mentions(resp, pg_brands)
            comp = count_mentions(resp, competitors)
            if not pg:
                all_gaps.append({"query": it["query"], "segment": seg, "competitors": comp})
                for c, n in comp.items():
                    gap_competitors[c] += n
                for s in it.get("sources", []):
                    dom = s.get("domain", "")
                    if dom:
                        domain_types_in_gaps[classify_domain(dom, domain_types)] += 1

    total = len(alice_data)
    comparison_items = items_by_seg.get("сравнительные", [])
    wins_pg = wins_comp = wins_neutral = 0
    for it in comparison_items:
        resp = it.get("alice_response", "")
        pg_n = sum(count_mentions(resp, pg_brands).values())
        comp_n = sum(count_mentions(resp, competitors).values())
        if pg_n >= comp_n * 1.5:
            wins_pg += 1
        elif comp_n >= pg_n * 1.5:
            wins_comp += 1
        else:
            wins_neutral += 1

    return {
        "brand_id": brand_id,
        "brand_name": brand_name,
        "total": total,
        "total_with_pg": total_with_pg,
        "seg_stats": seg_stats,
        "gap_competitors": gap_competitors,
        "domain_types_in_gaps": domain_types_in_gaps,
        "comparison": {"pg": wins_pg, "competitor": wins_comp, "neutral": wins_neutral},
        "comparison_total": len(comparison_items),
    }


def setup_style(ax):
    """Минималистичный стиль графика."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(axis="both", labelsize=10)
    ax.yaxis.set_tick_params(pad=5)
    ax.xaxis.set_tick_params(pad=5)


def chart_1_coverage_by_segment(all_data: list[dict]):
    """График 1: Покрытие P&G по сегментам запросов (все бренды)."""
    SEGMENTS = ["Брендовые", "Категорийные", "Сравнительные", "Консультационные"]
    seg_keys = ["брендовые", "категорийные", "сравнительные", "консультационные"]

    fig, ax = plt.subplots(figsize=(10, 6))

    x = range(len(SEGMENTS))
    width = 0.25
    brands = [d["brand_name"] for d in all_data]

    for i, data in enumerate(all_data):
        pcts = [data["seg_stats"].get(s, {}).get("pct", 0) for s in seg_keys]
        offset = (i - len(all_data) / 2 + 0.5) * width
        bars = ax.bar([xi + offset for xi in x], pcts, width, label=data["brand_name"],
                      color=[COLORS["pg_blue"], COLORS["accent_blue"], COLORS["light_blue"]][i % 3])
        for j, (bar, pct) in enumerate(zip(bars, pcts)):
            if pct > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2,
                        f"{pct}%", ha="center", va="bottom", fontsize=8, fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(SEGMENTS)
    ax.set_ylabel("Покрытие P&G, %", fontsize=11)
    ax.set_title("Покрытие брендов P&G в выдаче Яндекс Алиса по сегментам запросов", fontsize=12, fontweight="bold")
    ax.set_ylim(0, 110)
    ax.legend(loc="upper right", frameon=False)
    setup_style(ax)
    plt.tight_layout()
    plt.savefig("results/visualizations/chart_1_coverage_by_segment.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("  [OK] chart_1_coverage_by_segment.png")


def chart_2_overall_coverage(all_data: list[dict]):
    """График 2: Общее покрытие по брендам (P&G есть / нет)."""
    fig, ax = plt.subplots(figsize=(8, 5))

    brands = [d["brand_name"] for d in all_data]
    present = [d["total_with_pg"] for d in all_data]
    absent = [d["total"] - d["total_with_pg"] for d in all_data]

    x = range(len(brands))
    bars1 = ax.barh(x, present, 0.5, label="P&G упоминается", color=COLORS["accent_blue"])
    bars2 = ax.barh(x, absent, 0.5, left=present, label="P&G отсутствует", color=COLORS["accent_red"])

    for i, (p, a, t) in enumerate(zip(present, absent, [d["total"] for d in all_data])):
        pct = p * 100 // max(t, 1)
        ax.text(p / 2, i, f"{p}\n({pct}%)", ha="center", va="center", fontsize=10, color="white", fontweight="bold")
        if a > 0:
            ax.text(p + a / 2, i, f"{a}", ha="center", va="center", fontsize=10, color="white", fontweight="bold")

    ax.set_yticks(x)
    ax.set_yticklabels(brands)
    ax.set_xlabel("Количество запросов", fontsize=11)
    ax.set_title("Общее покрытие P&G в генеративном поиске (Яндекс Алиса)", fontsize=12, fontweight="bold")
    ax.legend(loc="lower right", frameon=False)
    setup_style(ax)
    plt.tight_layout()
    plt.savefig("results/visualizations/chart_2_overall_coverage.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("  [OK] chart_2_overall_coverage.png")


def chart_3_blind_spots_competitors(all_data: list[dict]):
    """График 3: Слепые зоны — топ конкурентов в запросах без P&G."""
    combined = Counter()
    for d in all_data:
        for c, n in d["gap_competitors"].items():
            combined[c.lower()] += n

    top = combined.most_common(10)
    if not top:
        return

    fig, ax = plt.subplots(figsize=(9, 6))
    names = [n for n, _ in top]
    values = [v for _, v in top]

    bars = ax.barh(range(len(names)), values, 0.6, color=COLORS["accent_red"], alpha=0.85)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=10)
    for i, (bar, v) in enumerate(zip(bars, values)):
        ax.text(bar.get_width() + max(values) * 0.02, bar.get_y() + bar.get_height() / 2,
                str(v), va="center", fontsize=10, fontweight="bold", color=COLORS["dark_gray"])

    ax.set_xlabel("Упоминаний в ответах без P&G", fontsize=11)
    ax.set_title("Слепые зоны: конкуренты, доминирующие в запросах без P&G", fontsize=12, fontweight="bold")
    setup_style(ax)
    plt.tight_layout()
    plt.savefig("results/visualizations/chart_3_blind_spots_competitors.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("  [OK] chart_3_blind_spots_competitors.png")


def chart_4_platform_types_by_segment(all_data: list[dict]):
    """График 4: Типы площадок в слепых зонах (где P&G проигрывает)."""
    combined = Counter()
    for d in all_data:
        for dt, n in d["domain_types_in_gaps"].items():
            combined[dt] += n

    top = combined.most_common(8)
    if not top:
        return

    fig, ax = plt.subplots(figsize=(9, 5))
    names = [n for n, _ in top]
    values = [v for _, v in top]

    colors = [COLORS["accent_blue"]] * 3 + [COLORS["light_blue"]] * 2 + [COLORS["medium_gray"]] * 3
    bars = ax.bar(range(len(names)), values, 0.65, color=colors)
    for bar, v in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(values) * 0.02,
                str(v), ha="center", va="bottom", fontsize=10, fontweight="bold")

    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, rotation=35, ha="right")
    ax.set_ylabel("Цитирований в пробелах", fontsize=11)
    ax.set_title("Типы площадок в слепых зонах: где усилить присутствие P&G", fontsize=12, fontweight="bold")
    setup_style(ax)
    plt.tight_layout()
    plt.savefig("results/visualizations/chart_4_platform_types_gaps.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("  [OK] chart_4_platform_types_gaps.png")


def chart_5_comparison_winners(all_data: list[dict]):
    """График 5: Победитель в сравнительных запросах (P&G vs Конкуренты vs Нейтрально)."""
    fig, ax = plt.subplots(figsize=(8, 5))

    brands = [d["brand_name"] for d in all_data]
    pg_wins = [d["comparison"]["pg"] for d in all_data]
    comp_wins = [d["comparison"]["competitor"] for d in all_data]
    neutral = [d["comparison"]["neutral"] for d in all_data]
    totals = [d["comparison_total"] for d in all_data]

    x = range(len(brands))
    width = 0.6

    bars1 = ax.bar(x, pg_wins, width, label="P&G побеждает", color=COLORS["accent_blue"])
    bars2 = ax.bar(x, comp_wins, width, bottom=pg_wins, label="Конкуренты", color=COLORS["accent_red"])
    bars3 = ax.bar(x, neutral, width, bottom=[p + c for p, c in zip(pg_wins, comp_wins)], label="Нейтрально", color=COLORS["medium_gray"])

    for i, (p, c, n, t) in enumerate(zip(pg_wins, comp_wins, neutral, totals)):
        if t > 0:
            pct = p * 100 // t
            ax.text(i, p / 2, f"{p}\n({pct}%)" if p > 0 else "", ha="center", va="center", fontsize=9, color="white", fontweight="bold")
            if c > 0:
                ax.text(i, p + c / 2, f"{c}", ha="center", va="center", fontsize=9, color="white", fontweight="bold")
            if n > 0:
                ax.text(i, p + c + n / 2, f"{n}", ha="center", va="center", fontsize=9, color="white", fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(brands)
    ax.set_ylabel("Количество запросов", fontsize=11)
    ax.set_title("Сравнительные запросы: кто побеждает в рекомендациях Алисы", fontsize=12, fontweight="bold")
    ax.legend(loc="upper right", frameon=False)
    setup_style(ax)
    plt.tight_layout()
    plt.savefig("results/visualizations/chart_5_comparison_winners.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("  [OK] chart_5_comparison_winners.png")


def main():
    print("\nГенерация визуализаций GEO для P&G...\n")

    (Path("results") / "visualizations").mkdir(parents=True, exist_ok=True)

    brand_ids = ["oral_care", "pantene", "pampers"]
    all_data = []
    for bid in brand_ids:
        data = load_brand_data(bid)
        if data and data["total"] > 0:
            all_data.append(data)
            print(f"  Загружено: {data['brand_name']} ({data['total']} запросов)")

    if not all_data:
        print("Нет данных для визуализации. Запустите пайплайн для хотя бы одного бренда.")
        return

    print("\nСоздание графиков...")
    chart_1_coverage_by_segment(all_data)
    chart_2_overall_coverage(all_data)
    chart_3_blind_spots_competitors(all_data)
    chart_4_platform_types_by_segment(all_data)
    chart_5_comparison_winners(all_data)

    print(f"\nГотово! Графики сохранены в results/visualizations/")


if __name__ == "__main__":
    main()
