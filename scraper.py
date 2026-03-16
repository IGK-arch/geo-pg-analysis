"""
Парсер генеративной выдачи Яндекса (вкладка «Алиса») для кейса P&G.

Использование:
    python scraper.py oral_care
    python scraper.py baby_care
"""

import asyncio
import json
import random
import re
import sys
import urllib.parse
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

from playwright.async_api import async_playwright, Page

# ─────────────────────────────────────────────
# Настройки
# ─────────────────────────────────────────────

YANDEX_SEARCH_URL = "https://yandex.ru/search/"
REGION_ID = 213
DELAY_RANGE = (5, 10)
ALICE_RESPONSE_TIMEOUT = 20000
HEADLESS = False

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
]


def load_brand_config(brand_id: str) -> dict:
    path = Path("brands") / f"{brand_id}.json"
    if not path.exists():
        available = [f.stem for f in Path("brands").glob("*.json") if not f.stem.startswith("_")]
        print(f"Бренд '{brand_id}' не найден.")
        print(f"Доступные: {', '.join(available)}")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_results_dir(brand_id: str) -> Path:
    return Path("results") / brand_id


@dataclass
class SearchResult:
    category: str
    query_type: str
    query: str
    has_alice: bool = False
    alice_text: str = ""
    alice_sources: list[dict] = field(default_factory=list)
    screenshot_path: str = ""
    timestamp: str = ""


class YandexAliceScraper:

    def __init__(self, brand_id: str, headless: bool = HEADLESS, delay_range: tuple = DELAY_RANGE):
        self.brand_id = brand_id
        self.headless = headless
        self.delay_range = delay_range
        self.results: list[SearchResult] = []
        self.results_dir = get_results_dir(brand_id)
        self.screenshots_dir = self.results_dir / "screenshots"
        self.html_dir = self.results_dir / "html"

    async def run(self, queries: dict[str, dict[str, list[str]]]):
        self.results_dir.mkdir(parents=True, exist_ok=True)
        self.screenshots_dir.mkdir(exist_ok=True)
        self.html_dir.mkdir(exist_ok=True)

        total = sum(len(q) for t in queries.values() for q in t.values())
        current = 0

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=self.headless,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = await browser.new_context(
                viewport={"width": 1920, "height": 1080},
                user_agent=random.choice(USER_AGENTS),
                locale="ru-RU",
                timezone_id="Europe/Moscow",
            )
            await context.add_init_script(
                "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
            )
            page = await context.new_page()

            for category, types in queries.items():
                for qtype, qlist in types.items():
                    for query in qlist:
                        current += 1
                        print(f"\n[{current}/{total}] {category} | {qtype} | {query}")

                        result = await self._process_query(page, query, category, qtype)
                        self.results.append(result)

                        status = "АЛИСА AI" if result.has_alice else "нет ответа"
                        src_count = len(result.alice_sources)
                        print(f"         -> {status}, источников: {src_count}")

                        if result.alice_text:
                            preview = result.alice_text[:120].replace("\n", " ")
                            print(f"         -> «{preview}...»")

                        delay = random.uniform(*self.delay_range)
                        print(f"         -> пауза {delay:.1f}с")
                        await asyncio.sleep(delay)

            await browser.close()
        return self.results

    async def _process_query(self, page: Page, query: str, category: str, query_type: str) -> SearchResult:
        timestamp = datetime.now().isoformat()
        safe_name = re.sub(r'[^\w\-]', '_', query)[:80]

        params = urllib.parse.urlencode({"text": query, "lr": REGION_ID})
        url = f"{YANDEX_SEARCH_URL}?{params}"

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            print(f"         -> ОШИБКА загрузки: {e}")
            return SearchResult(category=category, query_type=query_type, query=query, timestamp=timestamp)

        await page.wait_for_timeout(2000)

        if await self._handle_captcha(page):
            await page.wait_for_timeout(2000)

        alice_clicked = await self._click_alice_tab(page)

        if not alice_clicked:
            print("         -> вкладка не найдена, пробуем URL...")
            neuro_url = f"{YANDEX_SEARCH_URL}?{params}&source=tabbar&promo=force_neuro"
            try:
                await page.goto(neuro_url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(3000)
                if await self._handle_captcha(page):
                    await page.wait_for_timeout(2000)
            except Exception:
                pass

        alice_text, alice_sources = await self._extract_alice_response(page)
        has_alice = bool(alice_text)

        screenshot_path = str(self.screenshots_dir / f"{safe_name}.png")
        try:
            await page.screenshot(path=screenshot_path, full_page=False)
        except Exception:
            screenshot_path = ""

        try:
            html = await page.content()
            (self.html_dir / f"{safe_name}.html").write_text(html, encoding="utf-8")
        except Exception:
            pass

        return SearchResult(
            category=category, query_type=query_type, query=query,
            has_alice=has_alice, alice_text=alice_text,
            alice_sources=alice_sources,
            screenshot_path=screenshot_path, timestamp=timestamp,
        )

    async def _click_alice_tab(self, page: Page) -> bool:
        tab_selectors = [
            ".HeaderNav a:has-text('Алиса AI')",
            ".HeaderNav a:has-text('Алиса')",
            "a.HeaderNav-Tab:has-text('Алиса')",
            "a[href*='alice.yandex']",
            "a[href*='force_neuro']",
            "a:has-text('Алиса AI')",
            "a:has-text('алиса')",
        ]

        for selector in tab_selectors:
            try:
                tab = await page.query_selector(selector)
                if tab:
                    text = (await tab.inner_text()).strip()
                    print(f"         -> клик по вкладке «{text}»")
                    await tab.click()
                    await page.wait_for_timeout(5000)
                    if await self._handle_captcha(page):
                        await page.wait_for_timeout(2000)
                    return True
            except Exception:
                continue
        return False

    async def _extract_alice_response(self, page: Page) -> tuple[str, list[dict]]:
        response_selectors = [
            "section.FuturisGPTMessage",
            "div.FuturisMarkdown",
            "div.FuturisMarkdown-Paragraph",
            ".AliceTextBubbleAnimated .MarkdownText",
            ".AliceTextBubbleAnimated",
        ]

        container = None
        combined = ", ".join(response_selectors)
        try:
            await page.wait_for_selector(combined, timeout=ALICE_RESPONSE_TIMEOUT)
        except Exception:
            pass

        for sel in response_selectors:
            el = await page.query_selector(sel)
            if el:
                container = el
                break

        if not container:
            return "", []

        for _ in range(30):
            try:
                text = (await container.inner_text()).strip()
                if len(text) > 50:
                    await page.wait_for_timeout(2000)
                    new_text = (await container.inner_text()).strip()
                    if len(new_text) == len(text):
                        break
            except Exception:
                pass
            await page.wait_for_timeout(1000)

        try:
            full_text = (await container.inner_text()).strip()
        except Exception:
            full_text = ""

        sources = await self._extract_sources(page)
        return full_text, sources

    async def _extract_sources(self, page: Page) -> list[dict]:
        sources = []
        seen = set()

        try:
            source_links = await page.query_selector_all("a.FuturisSource[href]")
            for link in source_links:
                href = await link.get_attribute("href") or ""
                host_el = await link.query_selector(".FuturisSource-Host")
                title = ""
                if host_el:
                    title = (await host_el.inner_text()).strip()
                if not title:
                    title = (await link.inner_text()).strip()
                if not href or href.startswith("#"):
                    continue
                real_url = self._clean_url(href)
                domain = urllib.parse.urlparse(real_url).netloc
                if domain and domain not in seen:
                    seen.add(domain)
                    sources.append({"title": title or domain, "url": real_url})
        except Exception:
            pass

        if not sources:
            try:
                icons = await page.query_selector_all("i.FuturisSource-Icon, span.FuturisFootnote-Icon")
                for icon in icons:
                    style = await icon.get_attribute("style") or ""
                    match = re.search(r'favicon\.yandex\.net/favicon/v2/(https?://[^?&"]+)', style)
                    if match:
                        raw_url = urllib.parse.unquote(match.group(1))
                        domain = urllib.parse.urlparse(raw_url).netloc
                        if domain and domain not in seen:
                            seen.add(domain)
                            sources.append({"title": domain, "url": raw_url})
            except Exception:
                pass

        return sources

    @staticmethod
    def _clean_url(href: str) -> str:
        parsed = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parsed.query)
        if "url" in qs:
            return qs["url"][0]
        return href

    async def _handle_captcha(self, page: Page) -> bool:
        current_url = page.url.lower()
        is_captcha = any(x in current_url for x in ("showcaptcha", "captcha", "smartcaptcha"))

        if not is_captcha:
            try:
                body_text = (await page.inner_text("body")).lower()
                is_captcha = (
                    "подтвердите, что запросы отправляете вы" in body_text
                    or "я не робот" in body_text
                )
            except Exception:
                pass

        if is_captcha:
            print("         -> CAPTCHA! Решите её в браузере, затем нажмите Enter...")
            await asyncio.get_event_loop().run_in_executor(None, input)
            return True
        return False

    def save_to_excel(self):
        import pandas as pd

        filepath = self.results_dir / "yandex_alice_results.xlsx"
        rows = []
        for r in self.results:
            sources_text = "\n".join(f"{s['title']} — {s['url']}" for s in r.alice_sources)
            sources_urls = "\n".join(s["url"] for s in r.alice_sources)
            domains = []
            for s in r.alice_sources:
                try:
                    domain = urllib.parse.urlparse(s["url"]).netloc
                    if domain:
                        domains.append(domain)
                except Exception:
                    pass
            rows.append({
                "Категория": r.category,
                "Тип запроса": r.query_type,
                "Запрос": r.query,
                "Есть ответ Алисы": "Да" if r.has_alice else "Нет",
                "Текст ответа": r.alice_text,
                "Источники (название — URL)": sources_text,
                "URL источников": sources_urls,
                "Домены источников": "\n".join(domains),
                "Кол-во источников": len(r.alice_sources),
                "Скриншот": r.screenshot_path,
                "Время": r.timestamp,
            })
        df = pd.DataFrame(rows)

        with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="Все результаты", index=False)
            for qtype in df["Тип запроса"].unique():
                sheet_name = qtype[:31]
                df[df["Тип запроса"] == qtype].to_excel(writer, sheet_name=sheet_name, index=False)

        print(f"\nExcel: {filepath}")

    def save_to_json(self):
        filepath = self.results_dir / "yandex_alice_results.json"
        data = [asdict(r) for r in self.results]
        filepath.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON:  {filepath}")


async def main():
    if len(sys.argv) < 2:
        available = [f.stem for f in Path("brands").glob("*.json") if not f.stem.startswith("_")]
        print("Использование: python scraper.py <brand_id>")
        print(f"Доступные бренды: {', '.join(available)}")
        return

    brand_id = sys.argv[1]
    config = load_brand_config(brand_id)

    queries = {config["name"]: config["queries"]}
    total_q = sum(len(q) for seg in config["queries"].values() for q in [seg])

    print("=" * 60)
    print(f"  Парсер Яндекс Алиса AI — {config['name']}")
    print("=" * 60)
    print(f"  Бренд: {brand_id}")
    print(f"  Запросов: {total_q}")
    print(f"  Сегментов: {len(config['queries'])}")
    print(f"  Режим: {'headless' if HEADLESS else 'с окном браузера'}")
    print("=" * 60)

    scraper = YandexAliceScraper(brand_id=brand_id, headless=HEADLESS)
    await scraper.run(queries)

    scraper.save_to_excel()
    scraper.save_to_json()

    total = len(scraper.results)
    with_alice = sum(1 for r in scraper.results if r.has_alice)
    print(f"\nИтого: {with_alice}/{total} запросов с ответом Алисы AI")

    all_domains = []
    for r in scraper.results:
        for s in r.alice_sources:
            try:
                domain = urllib.parse.urlparse(s["url"]).netloc
                if domain:
                    all_domains.append(domain)
            except Exception:
                pass

    if all_domains:
        from collections import Counter
        print("\nТоп-10 доменов:")
        for domain, count in Counter(all_domains).most_common(10):
            print(f"  {domain}: {count}")


if __name__ == "__main__":
    asyncio.run(main())
