# GEO Analysis — Анализ представленности P&G в Яндекс Алиса AI

Пайплайн для анализа Generative Engine Optimization (GEO): как бренды P&G (Oral-B, Pantene, Pampers) представлены в ответах генеративного ИИ Яндекс Алиса.

## Пайплайн

```
Топ запросов → Скрапинг Яндекс Алиса → Парсинг HTML → Скачивание источников → Анализ → Визуализация
```

1. **Скрапинг** — автоматический поиск в Яндекс, переход в «Алиса AI», сохранение HTML
2. **Парсинг** — извлечение текста ответа Алисы и списка источников
3. **Скачивание** — загрузка контента цитируемых страниц
4. **Анализ** — подсчёт упоминаний P&G и конкурентов, выявление слепых зон
5. **Визуализация** — графики покрытия и тепловая карта слепых зон

## Установка

```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
playwright install chromium
```

## Использование

```bash
# Полный пайплайн для бренда
python run.py oral_care
python run.py pantene
python run.py pampers

# Отдельные шаги
python run.py oral_care --scrape    # только скрапинг
python run.py oral_care --extract   # парсинг + скачивание
python run.py oral_care --analyze   # только анализ

# Список брендов
python run.py --list

# Визуализация (после анализа)
python visualize_analysis.py
```

## Структура проекта

```
├── brands/                 # Конфиги брендов (запросы, конкуренты, типы доменов)
│   ├── oral_care.json
│   ├── pantene.json
│   ├── pampers.json
│   └── _template.json
├── scraper.py              # Скрапинг Яндекс Алиса (Playwright)
├── extract_and_fetch.py    # Парсинг HTML, скачивание источников
├── analyze_local.py        # Локальный анализ (покрытие, слепые зоны, E-E-A-T)
├── visualize_analysis.py   # Генерация графиков
├── run.py                  # CLI-оркестратор
└── requirements.txt
```

## Добавление нового бренда

1. Скопировать `brands/_template.json` → `brands/new_brand.json`
2. Заполнить: запросы по 4 сегментам, бренды P&G, конкуренты, типы доменов
3. Запустить: `python run.py new_brand`

## Результаты

- `results/{brand_id}/analysis_report.md` — полный отчёт
- `results/{brand_id}/alice_responses.json` — ответы Алисы
- `charts/` — PNG-графики для презентаций

## Лицензия

MIT
