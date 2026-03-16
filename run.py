"""
Единый CLI для запуска всего пайплайна анализа P&G.

Использование:
    python run.py oral_care              — полный пайплайн (скрапинг + парсинг + анализ)
    python run.py oral_care --scrape     — только скрапинг
    python run.py oral_care --extract    — только парсинг HTML и скачивание источников
    python run.py oral_care --analyze    — только анализ
    python run.py --list                 — список доступных брендов
"""

import asyncio
import subprocess
import sys
from pathlib import Path


def get_python() -> str:
    venv = Path(".venv/Scripts/python.exe")
    if venv.exists():
        return str(venv)
    return sys.executable


def list_brands():
    brands_dir = Path("brands")
    if not brands_dir.exists():
        print("Папка brands/ не найдена")
        return
    brands = [f.stem for f in brands_dir.glob("*.json") if not f.stem.startswith("_")]
    if not brands:
        print("Нет конфигов в brands/. Скопируйте _template.json и заполните.")
        return
    print("Доступные бренды:")
    for b in sorted(brands):
        print(f"  - {b}")
    print(f"\nИспользование: python run.py <brand_id> [--scrape|--extract|--analyze]")


def run_step(script: str, brand_id: str, step_name: str) -> bool:
    python = get_python()
    print(f"\n{'='*60}")
    print(f"  {step_name}")
    print(f"{'='*60}\n")
    result = subprocess.run([python, script, brand_id])
    if result.returncode != 0:
        print(f"\nОШИБКА на шаге: {step_name}")
        return False
    return True


def main():
    args = sys.argv[1:]

    if not args or "--list" in args:
        list_brands()
        return

    brand_id = args[0]

    config_path = Path("brands") / f"{brand_id}.json"
    if not config_path.exists():
        print(f"Бренд '{brand_id}' не найден!")
        list_brands()
        return

    do_scrape = "--scrape" in args
    do_extract = "--extract" in args
    do_analyze = "--analyze" in args
    do_all = not (do_scrape or do_extract or do_analyze)

    print(f"\n  Бренд: {brand_id}")
    print(f"  Конфиг: {config_path}")
    print(f"  Результаты: results/{brand_id}/")

    if do_all or do_scrape:
        if not run_step("scraper.py", brand_id, f"Шаг 1/3 · Скрапинг Яндекс Алиса ({brand_id})"):
            return

    if do_all or do_extract:
        if not run_step("extract_and_fetch.py", brand_id, f"Шаг 2/3 · Парсинг HTML и скачивание источников ({brand_id})"):
            return

    if do_all or do_analyze:
        if not run_step("analyze_local.py", brand_id, f"Шаг 3/3 · Анализ ({brand_id})"):
            return

    print(f"\n{'='*60}")
    print(f"  Готово! Отчёт: results/{brand_id}/analysis_report.md")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
