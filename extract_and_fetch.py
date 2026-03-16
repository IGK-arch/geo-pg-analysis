"""
Извлечение ответов Алисы AI и источников из сохранённых HTML,
скачивание контента каждого источника для дальнейшего анализа.

Использование:
    python extract_and_fetch.py oral_care
    python extract_and_fetch.py baby_care
"""

import asyncio
import json
import re
import sys
import urllib.parse
from pathlib import Path
from dataclasses import dataclass, field

import httpx
from bs4 import BeautifulSoup

MAX_CONCURRENT = 5
REQUEST_TIMEOUT = 15
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def get_brand_dirs(brand_id: str) -> tuple[Path, Path, Path]:
    base = Path("results") / brand_id
    return base / "html", base, base / "source_pages"


def load_brand_config(brand_id: str) -> dict:
    path = Path("brands") / f"{brand_id}.json"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _normalize_query(q: str) -> str:
    """Нормализация для сопоставления (пробелы, регистр, &)."""
    s = q.lower().strip()
    s = re.sub(r"\s+", " ", s)
    s = s.replace("&", " ").replace("  ", " ")
    return s


def infer_query_type(query: str, config: dict) -> str:
    """Сопоставляет запрос с сегментом из конфига бренда."""
    if not config or "queries" not in config:
        return "другое"
    q_norm = _normalize_query(query)
    for seg, queries in config["queries"].items():
        for q in queries:
            if _normalize_query(q) == q_norm:
                return seg
    return "другое"


@dataclass
class QueryResult:
    query: str
    alice_response: str
    sources: list[dict] = field(default_factory=list)


def extract_query_from_html(soup: BeautifulSoup) -> str:
    title = soup.find("title")
    if title:
        t = title.get_text(strip=True)
        match = re.match(r'^(.+?)\s*—\s*Яндекс', t)
        if match:
            return match.group(1).strip()

    search_input = soup.select_one("input.HeaderForm-Input, input[name='text']")
    if search_input:
        val = search_input.get("value", "")
        if val:
            return val.strip()

    for script in soup.find_all("noframes"):
        text = script.get_text()
        match = re.search(r'"source_query=([^"&]+)', text)
        if match:
            return urllib.parse.unquote(match.group(1))
        match = re.search(r'"text":"([^"]+)"', text)
        if match:
            return match.group(1)
    return ""


def extract_alice_response(soup: BeautifulSoup) -> str:
    container = soup.select_one("section.FuturisGPTMessage")
    if container:
        content = container.select_one(".FuturisGPTMessage-GroupContent, .FuturisMarkdown")
        if content:
            return content.get_text("\n", strip=True)
        return container.get_text("\n", strip=True)

    md = soup.select_one("div.FuturisMarkdown")
    if md:
        return md.get_text("\n", strip=True)

    for msg in soup.select(".Message"):
        if "Message_from_user" in msg.get("class", []):
            continue
        md = msg.select_one(".MarkdownText")
        if md:
            return md.get_text("\n", strip=True)
        bubble = msg.select_one(".AliceTextBubbleAnimated, .AliceTextBubble")
        if bubble:
            return bubble.get_text("\n", strip=True)
    return ""


def extract_sources(soup: BeautifulSoup) -> list[dict]:
    sources = []
    seen = set()

    for link in soup.select("a.FuturisSource[href]"):
        href = link.get("href", "")
        host_el = link.select_one(".FuturisSource-Host")
        domain_text = host_el.get_text(strip=True) if host_el else ""
        if href:
            parsed = urllib.parse.urlparse(href)
            qs = urllib.parse.parse_qs(parsed.query)
            real_url = qs.get("url", [href])[0]
            domain = domain_text or urllib.parse.urlparse(real_url).netloc
            if domain and domain not in seen:
                seen.add(domain)
                sources.append({"domain": domain, "url": real_url})
    if sources:
        return sources

    for el in soup.select("i.FuturisSource-Icon, span.FuturisFootnote-Icon"):
        style = el.get("style", "")
        match = re.search(r'favicon\.yandex\.net/favicon/v2/(https?://[^?&"\']+)', style)
        if match:
            raw_url = urllib.parse.unquote(match.group(1))
            domain = urllib.parse.urlparse(raw_url).netloc
            if domain and domain not in seen:
                seen.add(domain)
                sources.append({"domain": domain, "url": raw_url})
    if sources:
        return sources

    for el in soup.select(".Favicon, [class*='Favicon']"):
        style = el.get("style", "")
        match = re.search(r'favicon\.yandex\.net/favicon/v2/(https?://[^?&"\']+)', style)
        if match:
            raw_url = urllib.parse.unquote(match.group(1))
            domain = urllib.parse.urlparse(raw_url).netloc
            if domain and domain not in seen:
                seen.add(domain)
                sources.append({"domain": domain, "url": raw_url})
    return sources


def extract_sources_from_state(html_text: str) -> list[dict]:
    sources = []
    seen = set()
    for match in re.finditer(r'favicon\.yandex\.net/favicon/v2/(https?://[^?&"\'\\]+)', html_text):
        raw_url = urllib.parse.unquote(match.group(1))
        domain = urllib.parse.urlparse(raw_url).netloc
        if domain and domain not in seen:
            if any(x in domain for x in ("yandex.", "yastatic.", "ya.ru")):
                continue
            seen.add(domain)
            sources.append({"domain": domain, "url": raw_url})
    return sources


def parse_html_file(filepath: Path) -> QueryResult:
    html_text = filepath.read_text(encoding="utf-8")
    soup = BeautifulSoup(html_text, "html.parser")

    query = extract_query_from_html(soup)
    if not query:
        query = filepath.stem.replace("_", " ")

    response = extract_alice_response(soup)
    srcs = extract_sources(soup)
    if not srcs:
        srcs = extract_sources_from_state(html_text)

    return QueryResult(query=query, alice_response=response, sources=srcs)


def html_to_clean_text(html: str, max_length: int = 15000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "iframe", "svg", "meta", "link"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    text = "\n".join(lines)
    if len(text) > max_length:
        text = text[:max_length] + "\n\n[...текст обрезан...]"
    return text


async def fetch_source_page(client, url, semaphore):
    async with semaphore:
        try:
            resp = await client.get(url, follow_redirects=True, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            if "text/html" not in content_type:
                return url, "", f"[не HTML: {content_type}]"
            html = resp.text
            soup = BeautifulSoup(html, "html.parser")
            title_tag = soup.find("title")
            title = title_tag.get_text(strip=True) if title_tag else ""
            clean = html_to_clean_text(html)
            return url, title, clean
        except Exception as e:
            return url, "", f"[ошибка загрузки: {e}]"


async def fetch_all_sources(all_sources):
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, verify=False) as client:
        tasks = [fetch_source_page(client, url, semaphore) for url in all_sources.values()]
        results = await asyncio.gather(*tasks)
    fetched = {}
    for url, title, text in results:
        domain = urllib.parse.urlparse(url).netloc
        fetched[domain] = {"url": url, "title": title, "text": text}
    return fetched


def main():
    if len(sys.argv) < 2:
        available = [f.stem for f in Path("brands").glob("*.json") if not f.stem.startswith("_")]
        print("Использование: python extract_and_fetch.py <brand_id>")
        print(f"Доступные бренды: {', '.join(available)}")
        return

    brand_id = sys.argv[1]
    html_dir, output_dir, sources_dir = get_brand_dirs(brand_id)
    config = load_brand_config(brand_id)

    if not html_dir.exists():
        print(f"Папка {html_dir} не найдена. Сначала запустите scraper.py {brand_id}")
        return

    print("=" * 60)
    print(f"  Извлечение данных — {brand_id}")
    print("=" * 60)

    sources_dir.mkdir(parents=True, exist_ok=True)

    html_files = sorted(html_dir.glob("*.html"))
    print(f"\nHTML файлов: {len(html_files)}")

    query_results = []
    all_source_urls = {}

    for f in html_files:
        result = parse_html_file(f)
        query_results.append(result)
        has_resp = "ДА" if result.alice_response else "нет"
        print(f"  {result.query[:55]:<55} ответ: {has_resp}, ист.: {len(result.sources)}")
        for s in result.sources:
            if s["domain"] not in all_source_urls:
                all_source_urls[s["domain"]] = s["url"]

    print(f"\nУникальных источников: {len(all_source_urls)}")

    alice_data = [{"query": r.query, "alice_response": r.alice_response, "sources": r.sources} for r in query_results]
    alice_path = output_dir / "alice_responses.json"
    alice_path.write_text(json.dumps(alice_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Ответы Алисы: {alice_path}")

    # Создаём yandex_alice_results.json для analyze_local (сопоставление запросов с сегментами)
    yandex_results = [
        {"query": r.query, "query_type": infer_query_type(r.query, config)}
        for r in query_results
    ]
    yandex_path = output_dir / "yandex_alice_results.json"
    yandex_path.write_text(json.dumps(yandex_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Сегменты (для анализа): {yandex_path}")

    print(f"\nСкачиваем {len(all_source_urls)} источников...")
    fetched = asyncio.run(fetch_all_sources(all_source_urls))
    success = sum(1 for v in fetched.values() if not v["text"].startswith("["))
    print(f"Успешно: {success}/{len(fetched)}")

    sources_path = output_dir / "source_contents.json"
    sources_path.write_text(json.dumps(fetched, ensure_ascii=False, indent=2), encoding="utf-8")

    for domain, data in fetched.items():
        safe = re.sub(r'[^\w\-.]', '_', domain)
        (sources_dir / f"{safe}.txt").write_text(
            f"URL: {data['url']}\nTitle: {data['title']}\n\n{data['text']}", encoding="utf-8"
        )

    combined = []
    for r in query_results:
        entry = {"query": r.query, "alice_response": r.alice_response, "sources": []}
        for s in r.sources:
            sd = fetched.get(s["domain"], {})
            entry["sources"].append({
                "domain": s["domain"], "url": s["url"],
                "page_title": sd.get("title", ""), "page_text": sd.get("text", ""),
            })
        combined.append(entry)

    (output_dir / "full_data_for_llm.json").write_text(
        json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nГотово! Все файлы в {output_dir}/")


if __name__ == "__main__":
    main()
