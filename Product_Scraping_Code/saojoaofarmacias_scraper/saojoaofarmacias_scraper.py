#!/usr/bin/env python3
"""
São João Farmácias Product Scraper
====================================
Scrapes product information from the São João Farmácias website
(https://www.saojoaofarmacias.com.br) based on a search query.

Uses the VTEX Intelligent Search API with proper session initialization
to correctly return search results.

NOTE: This scraper must be run from a residential/non-datacenter IP.
      Server/cloud IPs are blocked by the São João WAF.

Usage:
    python saojoaofarmacias_scraper.py "dipirona"
    python saojoaofarmacias_scraper.py "vitamina c" --max-pages 3
    python saojoaofarmacias_scraper.py "protetor solar" --output resultados.csv
"""

import argparse
import csv
import html
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests


# ─── Constants ───────────────────────────────────────────────────────────────

BASE_URL       = "https://www.saojoaofarmacias.com.br"
SEARCH_API_URL = f"{BASE_URL}/api/io/_v/api/intelligent-search/product_search"
DEFAULT_ITEMS_PER_PAGE = 24
MAX_VTEX_PAGES = 50
REQUEST_DELAY  = 1.5  # seconds between requests

# Full browser-like headers — required to pass WAF and get correct results
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}

API_HEADERS = {
    "User-Agent": HEADERS["User-Agent"],
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": f"{BASE_URL}/",
    "Origin": BASE_URL,
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "Connection": "keep-alive",
}


# ─── Session bootstrap ───────────────────────────────────────────────────────

def _init_session(query: str) -> requests.Session:
    """
    Initialises a session by visiting the storefront search page first.
    This sets the cookies that VTEX Intelligent Search requires to correctly
    return search results instead of default shelf products.
    """
    s = requests.Session()

    # Step 1: load homepage to get base cookies (VtexRCMacroData, etc.)
    try:
        s.get(BASE_URL, headers=HEADERS, timeout=20)
    except requests.RequestException:
        pass  # continue anyway

    # Step 2: load the actual search page — this triggers IS session context
    try:
        s.get(
            f"{BASE_URL}/busca/{requests.utils.quote(query)}",
            headers=HEADERS,
            timeout=20,
        )
    except requests.RequestException:
        pass

    return s


# ─── Helpers ─────────────────────────────────────────────────────────────────

def strip_html(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_categories(raw) -> list[str]:
    if isinstance(raw, list):
        cats, seen = [], set()
        for path in raw:
            for p in path.strip("/").split("/"):
                p = p.strip()
                if p and p not in seen:
                    seen.add(p)
                    cats.append(p)
        return cats
    if isinstance(raw, str):
        import ast
        try:
            return parse_categories(ast.literal_eval(raw))
        except Exception:
            return [raw] if raw else []
    return []


# ─── Core Scraper ────────────────────────────────────────────────────────────

def search_products(
    query: str,
    page: int = 1,
    count: int = DEFAULT_ITEMS_PER_PAGE,
    session: requests.Session | None = None,
) -> dict:
    """
    Search for products using the VTEX Intelligent Search API.
    The session must be pre-initialised via _init_session() for the
    search term to be respected by the API.
    """
    requester = session or requests

    # The query goes both in the URL path AND as a query parameter.
    # The URL path segment is used for routing; the `query` param is
    # what IS actually uses to filter results.
    url = f"{SEARCH_API_URL}/{requests.utils.quote(query)}"

    params = {
        "page":   page,
        "count":  count,
        "locale": "pt-BR",
        "query":  query,     # ← explicit query param — critical for correct results
        "sort":   "score:desc",
        "operator": "and",
    }

    response = requester.get(url, headers=API_HEADERS, params=params, timeout=30)
    response.raise_for_status()

    data = response.json()
    if not isinstance(data, dict) or "products" not in data:
        raise ValueError(
            f"Unexpected API response: "
            f"{list(data.keys()) if isinstance(data, dict) else type(data)}"
        )

    # Sanity-check: warn if results look unrelated to the query
    products = data.get("products", [])
    if products:
        first_name = (products[0].get("productName") or "").lower()
        query_terms = query.lower().split()
        if not any(t in first_name for t in query_terms):
            print(
                f"  ⚠ Warning: first result '{products[0].get('productName')}' "
                f"may not match '{query}' — session cookies may be missing."
            )

    return data


def extract_product_info(product: dict) -> dict:
    items = product.get("items") or []
    price = list_price = spot_price = discount_percentage = ""
    available_quantity = 0
    image_url = ean = sku_id = ""

    if items:
        item      = items[0]
        sku_id    = item.get("itemId", "")
        ean       = item.get("ean", "")
        images    = item.get("images") or []
        if images:
            image_url = images[0].get("imageUrl", "")
        sellers = item.get("sellers") or []
        if sellers:
            offer           = sellers[0].get("commertialOffer") or {}
            price           = offer.get("Price", "")
            list_price      = offer.get("ListPrice", "")
            spot_price      = offer.get("spotPrice", "")
            available_quantity = offer.get("AvailableQuantity", 0)
            if list_price and price and list_price > 0 and price < list_price:
                discount_percentage = round((1 - price / list_price) * 100, 1)

    link = product.get("link", "")
    product_url = f"{BASE_URL}{link}" if link and not link.startswith("http") else link
    cat_list = parse_categories(product.get("categories") or [])

    return {
        "name":               (product.get("productName") or "").strip(),
        "brand":              (product.get("brand") or "").strip(),
        "product_id":         product.get("productId", ""),
        "sku_id":             sku_id,
        "ean":                ean,
        "product_reference":  (product.get("productReference") or "").strip(),
        "price":              price,
        "list_price":         list_price,
        "spot_price":         spot_price,
        "discount_percentage": discount_percentage,
        "description":        strip_html(product.get("description") or "")[:500],
        "image_url":          image_url,
        "product_url":        product_url,
        "category_1":         cat_list[0] if len(cat_list) > 0 else "",
        "category_2":         cat_list[1] if len(cat_list) > 1 else "",
        "category_3":         cat_list[2] if len(cat_list) > 2 else "",
        "availability":       "Disponível" if available_quantity and available_quantity > 0 else "Indisponível",
    }


def scrape_all_products(
    query: str,
    max_pages: int | None = None,
    items_per_page: int = DEFAULT_ITEMS_PER_PAGE,
) -> list[dict]:
    all_products = []
    current_page = 1

    print(f'\n🔍  Buscando produtos para: "{query}"')
    print(f"{'─' * 50}")
    print("🔐  Inicializando sessão com o storefront...")

    session = _init_session(query)
    print(f"    Cookies obtidos: {list(session.cookies.keys()) or '(nenhum — resultado pode ser incorreto)'}")
    print()

    while True:
        try:
            data = search_products(query, page=current_page, count=items_per_page, session=session)
        except requests.RequestException as e:
            print(f"\n❌  Erro de rede na página {current_page}: {e}")
            break
        except ValueError as e:
            print(f"\n❌  Resposta inesperada na página {current_page}: {e}")
            break

        records_filtered  = data.get("recordsFiltered", 0)
        pagination        = data.get("pagination", {})
        total_vtex_pages  = pagination.get("count", 0) or 1
        products_raw      = data.get("products", [])
        total_pages       = min(total_vtex_pages, MAX_VTEX_PAGES)

        if current_page == 1:
            print(f"📦  Total de produtos encontrados: {records_filtered}")
            print(f"📄  Total de páginas disponíveis: {total_pages}")
            if max_pages:
                print(f"📋  Páginas a serem coletadas: {min(max_pages, total_pages)}")
            print()

        if not products_raw:
            if current_page == 1:
                print("⚠️  Nenhum produto encontrado para esta busca.")
            break

        for item in products_raw:
            all_products.append(extract_product_info(item))

        print(
            f"  ✅  Página {current_page}/{total_pages} — "
            f"{len(products_raw)} produtos coletados "
            f"(total acumulado: {len(all_products)})"
        )

        if current_page >= total_pages:
            break
        if max_pages and current_page >= max_pages:
            print(f"\n⏹️  Limite de páginas atingido ({max_pages}).")
            break

        current_page += 1
        time.sleep(REQUEST_DELAY)

    session.close()
    return all_products


# ─── Output ──────────────────────────────────────────────────────────────────

CSV_COLUMNS = [
    "name", "brand", "product_id", "sku_id", "ean", "product_reference",
    "price", "list_price", "spot_price", "discount_percentage", "description",
    "image_url", "product_url", "category_1", "category_2", "category_3", "availability",
]


def save_to_csv(products: list[dict], filepath: str) -> str:
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(products)
    return str(path.resolve())


def build_default_filename(query: str) -> str:
    safe = "".join(c if c.isalnum() or c in " -_" else "" for c in query).strip().replace(" ", "_")
    return f"saojoao_{safe}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="São João Farmácias Product Scraper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  python saojoaofarmacias_scraper.py "venvanse"
  python saojoaofarmacias_scraper.py "dipirona 500mg" --max-pages 2
  python saojoaofarmacias_scraper.py "vitamina c" --output resultados.csv
        """,
    )
    parser.add_argument("query", help="Termo de busca")
    parser.add_argument("-o", "--output", default=None)
    parser.add_argument("--max-pages", type=int, default=None)
    parser.add_argument("--items-per-page", type=int, default=DEFAULT_ITEMS_PER_PAGE)
    args = parser.parse_args()

    products = scrape_all_products(args.query, args.max_pages, args.items_per_page)
    if not products:
        print("\n❌  Nenhum produto coletado.")
        sys.exit(1)

    saved = save_to_csv(products, args.output or build_default_filename(args.query))
    print(f"\n{'─' * 50}")
    print(f"✅  {len(products)} produtos salvos em: {saved}")
    print(f"{'─' * 50}\n")


if __name__ == "__main__":
    main()
