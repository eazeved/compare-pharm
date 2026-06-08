#!/usr/bin/env python3
"""
Panvel.com Product Scraper
==========================
Scrapes product information from Panvel pharmacy website (https://www.panvel.com)
based on a search query. Uses the internal API to fetch product data and saves
results to a CSV file.

Usage:
    python panvel_scraper.py "dipirona"
    python panvel_scraper.py "vitamina c" --max-pages 3
    python panvel_scraper.py "protetor solar" --output resultados.csv --items-per-page 48
"""

import argparse
import csv
import hashlib
import json
import random
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import requests


# ─── Constants ───────────────────────────────────────────────────────────────

SEARCH_API_URL = "https://www.panvel.com/api/v3/search"
DEFAULT_ITEMS_PER_PAGE = 48  # Max allowed by the API (options: 16, 24, 48)
REQUEST_DELAY = 1.0  # seconds between requests to be respectful
APP_TOKEN = "ZYkPuDaVJEiD"  # Static application token used by Panvel's SPA

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}

API_HEADERS = {
    **BASE_HEADERS,
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Origin": "https://www.panvel.com",
    "app-token": APP_TOKEN,
    "client-ip": "1",
    "search-new": "A",
    "source": "desktop",
}


# ─── Core Scraper ────────────────────────────────────────────────────────────


def _build_request_headers(query: str) -> dict:
    """Build request headers with dynamic identifiers for each session."""
    return {
        **API_HEADERS,
        "Referer": f"https://www.panvel.com/panvel/buscarProduto.do?termoPesquisa={query}",
        "finger-print": hashlib.md5(str(random.random()).encode()).hexdigest(),
        "user-id": str(random.randint(1_000_000, 9_999_999)),
        "sessionid": str(uuid.uuid4()),
    }


def search_products(
    query: str,
    page: int = 1,
    items_per_page: int = DEFAULT_ITEMS_PER_PAGE,
    session: requests.Session | None = None,
    extra_headers: dict | None = None,
) -> dict:
    """
    Search for products on Panvel using their internal API.

    Args:
        query: Search term (e.g., "dipirona").
        page: Page number (1-based).
        items_per_page: Number of items per page (16, 24, or 48).
        session: Optional requests session for connection reuse.
        extra_headers: Additional headers to include in the request.

    Returns:
        dict with keys: totalItems, totalPages, items, etc.

    Raises:
        requests.RequestException: On network errors.
        ValueError: If the API returns an unexpected response.
    """
    requester = session or requests

    payload = {
        "term": query,
        "itemsPerPage": items_per_page,
        "currentPage": page,
        "assortment": "mais relevantes",
        "filters": [],
        "searchOffers": False,
        "searchType": "term",
    }

    params = {"type": "CSR", "uf": "-"}
    headers = _build_request_headers(query)
    if extra_headers:
        headers.update(extra_headers)

    response = requester.post(
        SEARCH_API_URL,
        headers=headers,
        params=params,
        json=payload,
        timeout=30,
    )
    response.raise_for_status()

    data = response.json()
    if not isinstance(data, dict) or "items" not in data:
        raise ValueError(f"Unexpected API response structure: {list(data.keys()) if isinstance(data, dict) else type(data)}")

    return data


def extract_product_info(item: dict) -> dict:
    """
    Extract structured product information from a raw API item.

    Args:
        item: Raw product dict from the Panvel API.

    Returns:
        dict with standardized product fields.
    """
    price_data = item.get("price") or {}
    discount_data = price_data.get("discount") or {}
    event_data = item.get("event") or {}
    tag_data = item.get("tag") or {}
    tags = tag_data.get("tags") or []

    return {
        "name": item.get("name", "").strip(),
        "brand": item.get("brandName", "").strip(),
        "panvel_code": item.get("panvelCode", ""),
        "presentation": item.get("presentationTitle", "").strip(),
        "original_price": price_data.get("originalPrice", ""),
        "deal_price": price_data.get("dealPrice", ""),
        "price_per_unit": price_data.get("pricePerUnit", ""),
        "discount_percentage": discount_data.get("percentage", ""),
        "discount_value": discount_data.get("discountValue", ""),
        "image_url": item.get("image", ""),
        "product_url": item.get("link", ""),
        "category_1": event_data.get("itemCategory1", ""),
        "category_2": event_data.get("itemCategory2", ""),
        "category_3": event_data.get("itemCategory3", ""),
        "tags": ", ".join(tags) if tags else "",
        "availability": "Disponível" if not item.get("redirectToItemDetailPage", False) else "Consultar",
    }


def scrape_all_products(
    query: str,
    max_pages: int | None = None,
    items_per_page: int = DEFAULT_ITEMS_PER_PAGE,
) -> list[dict]:
    """
    Scrape all product pages for a given search query.

    Args:
        query: Search term.
        max_pages: Maximum number of pages to scrape (None = all).
        items_per_page: Items per page (16, 24, or 48).

    Returns:
        List of product dicts.
    """
    all_products = []
    current_page = 1

    session = requests.Session()
    # Warm up session with a GET to the homepage (sets required cookies)
    try:
        session.get("https://www.panvel.com/", headers=BASE_HEADERS, timeout=15)
    except requests.RequestException:
        pass  # Proceed anyway

    print(f"\n🔍  Buscando produtos para: \"{query}\"")
    print(f"{'─' * 50}")

    while True:
        try:
            data = search_products(query, page=current_page, items_per_page=items_per_page, session=session)
        except requests.RequestException as e:
            print(f"\n❌  Erro de rede na página {current_page}: {e}")
            break
        except ValueError as e:
            print(f"\n❌  Resposta inesperada na página {current_page}: {e}")
            break

        total_items = data.get("totalItems", 0)
        total_pages = data.get("totalPages", 0)
        items = data.get("items", [])

        if current_page == 1:
            print(f"📦  Total de produtos encontrados: {total_items}")
            print(f"📄  Total de páginas: {total_pages}")
            if max_pages:
                effective_pages = min(max_pages, total_pages)
                print(f"📋  Páginas a serem coletadas: {effective_pages}")
            print()

        if not items:
            if current_page == 1:
                print("⚠️  Nenhum produto encontrado para esta busca.")
            break

        for item in items:
            product = extract_product_info(item)
            all_products.append(product)

        print(f"  ✅  Página {current_page}/{total_pages} — {len(items)} produtos coletados (total acumulado: {len(all_products)})")

        # Check if we should continue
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
    "name",
    "brand",
    "panvel_code",
    "presentation",
    "original_price",
    "deal_price",
    "price_per_unit",
    "discount_percentage",
    "discount_value",
    "image_url",
    "product_url",
    "category_1",
    "category_2",
    "category_3",
    "tags",
    "availability",
]


def save_to_csv(products: list[dict], filepath: str) -> str:
    """
    Save product data to a CSV file.

    Args:
        products: List of product dicts.
        filepath: Output CSV path.

    Returns:
        Absolute path to the saved file.
    """
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(products)

    return str(path.resolve())


# ─── CLI ─────────────────────────────────────────────────────────────────────


def build_default_filename(query: str) -> str:
    """Generate a default output filename based on query and timestamp."""
    safe_query = "".join(c if c.isalnum() or c in (" ", "-", "_") else "" for c in query).strip().replace(" ", "_")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"panvel_{safe_query}_{timestamp}.csv"


def main():
    parser = argparse.ArgumentParser(
        description="Panvel.com Product Scraper — Busca e extrai informações de produtos da Panvel.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  python panvel_scraper.py "dipirona"
  python panvel_scraper.py "vitamina c" --max-pages 2
  python panvel_scraper.py "protetor solar" --output resultados.csv
  python panvel_scraper.py "shampoo" --items-per-page 16
        """,
    )
    parser.add_argument("query", help="Termo de busca (ex: 'dipirona', 'vitamina c')")
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="Caminho do arquivo CSV de saída (padrão: panvel_<query>_<timestamp>.csv)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Número máximo de páginas a coletar (padrão: todas)",
    )
    parser.add_argument(
        "--items-per-page",
        type=int,
        choices=[16, 24, 48],
        default=DEFAULT_ITEMS_PER_PAGE,
        help=f"Itens por página (padrão: {DEFAULT_ITEMS_PER_PAGE})",
    )

    args = parser.parse_args()

    # Scrape
    products = scrape_all_products(
        query=args.query,
        max_pages=args.max_pages,
        items_per_page=args.items_per_page,
    )

    if not products:
        print("\n❌  Nenhum produto coletado. Encerrando.")
        sys.exit(1)

    # Save
    output_file = args.output or build_default_filename(args.query)
    saved_path = save_to_csv(products, output_file)

    print(f"\n{'─' * 50}")
    print(f"✅  {len(products)} produtos salvos em: {saved_path}")
    print(f"{'─' * 50}\n")


if __name__ == "__main__":
    main()
