#!/usr/bin/env python3
"""
Droga Raia Product Scraper
==========================
Scrapes product information from the Droga Raia pharmacy website
(https://www.drogaraia.com.br) based on a search query.

Uses the internal GraphQL API with curl-cffi to bypass Akamai bot
protection via TLS fingerprint impersonation.

Usage:
    python drogaraia_scraper.py "dipirona"
    python drogaraia_scraper.py "vitamina c" --max-pages 2
    python drogaraia_scraper.py "protetor solar" --output resultados.csv
"""

import argparse
import csv
import html
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from curl_cffi import requests as cffi_requests


# ─── Constants ───────────────────────────────────────────────────────────────

GRAPHQL_URL = "https://www.drogaraia.com.br/api/next/busca/graphql"
BASE_URL = "https://www.drogaraia.com.br"
DEFAULT_ITEMS_PER_PAGE = 48
REQUEST_DELAY = 1.5  # seconds between requests

SEARCH_QUERY = """
query SearchProductsV4($input: SearchProductsV4InputDTO!) {
    searchProductsByStoreName(input: $input) {
      results {
        products {
          sku
          name
          brand
          price
          url
          description
          productDescription
          isActive
          status
          isKit
          numberOfVariants
          images { default }
          categories {
            __typename
            ... on DigitalSearchProductCategoryDTO {
              id
              name
              parentId
            }
          }
        }
      }
      metadata {
        totalRegister
        totalPages
        limit
        currentPage
        perPage
      }
    }
  }
"""


# ─── Helpers ─────────────────────────────────────────────────────────────────


def strip_html(text: str) -> str:
    """Remove HTML tags and decode entities from a string."""
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def create_session() -> cffi_requests.Session:
    """
    Create a curl-cffi session with Chrome TLS impersonation.
    This bypasses Akamai bot protection.
    """
    session = cffi_requests.Session(impersonate="chrome")
    # Warm up session with a homepage visit to establish cookies
    try:
        session.get(BASE_URL, timeout=15)
    except Exception:
        pass
    return session


# ─── Core Scraper ────────────────────────────────────────────────────────────


def search_products(
    query: str,
    offset: int = 0,
    limit: int = DEFAULT_ITEMS_PER_PAGE,
    session: cffi_requests.Session | None = None,
) -> dict:
    """
    Search for products on Droga Raia using their GraphQL API.

    Args:
        query: Search term (e.g., "dipirona").
        offset: Pagination offset (0-based).
        limit: Number of items per page.
        session: curl-cffi session for connection reuse.

    Returns:
        dict with keys: metadata, results.

    Raises:
        Exception: On network errors or unexpected responses.
    """
    requester = session or create_session()

    variables = {
        "input": {
            "term": query,
            "limit": limit,
            "offset": offset,
            "sort_by": "",
            "source": "DROGARAIA",
        }
    }

    response = requester.post(
        GRAPHQL_URL,
        json={"query": SEARCH_QUERY, "variables": variables},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )

    if response.status_code != 200:
        raise Exception(
            f"API returned HTTP {response.status_code}: {response.text[:200]}"
        )

    data = response.json()

    if "errors" in data and data["errors"]:
        error_msgs = "; ".join(e.get("message", "") for e in data["errors"][:3])
        raise Exception(f"GraphQL errors: {error_msgs}")

    result = data.get("data", {}).get("searchProductsByStoreName")
    if not result:
        raise Exception("Unexpected API response: missing searchProductsByStoreName")

    return result


def extract_product_info(item: dict) -> dict:
    """
    Extract structured product information from a raw GraphQL product item.

    Args:
        item: Raw product dict from the GraphQL API.

    Returns:
        dict with standardized product fields.
    """
    images = item.get("images") or {}
    image_url = images.get("default", "")
    if image_url and not image_url.startswith("http"):
        image_url = f"https://lh6.googleusercontent.com/6rRTvBH6GZrq-xu1m0nh1Q_y5fkA65SYPLHz0m8kxKL2Tqoh2vt5-FJPX07RXrYd43UoubMmBPRdhGAn900SNngUFJ5srPgZN2b0dvT6czxH9SBsnR2YWg69Lleg_dqgz3TAhqc5mBKNygePIg"

    product_url = item.get("url", "")
    if product_url and not product_url.startswith("http"):
        product_url = f"{BASE_URL}/{product_url.lstrip('/')}"

    categories = item.get("categories") or []
    cat_names = [c.get("name", "") for c in categories if isinstance(c, dict)]

    # Determine availability
    is_active = item.get("isActive")
    status = item.get("status")
    if is_active is True or status == "ACTIVE":
        availability = "Disponível"
    elif is_active is False:
        availability = "Indisponível"
    else:
        availability = "Consultar"

    return {
        "name": (item.get("name") or "").strip(),
        "brand": (item.get("brand") or "").strip(),
        "sku": item.get("sku", ""),
        "price": item.get("price", ""),
        "description": strip_html(item.get("description") or ""),
        "product_description": strip_html(item.get("productDescription") or ""),
        "image_url": image_url,
        "product_url": product_url,
        "category_1": cat_names[0] if len(cat_names) > 0 else "",
        "category_2": cat_names[1] if len(cat_names) > 1 else "",
        "category_3": cat_names[2] if len(cat_names) > 2 else "",
        "is_kit": item.get("isKit", False),
        "num_variants": item.get("numberOfVariants", 0),
        "availability": availability,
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
        items_per_page: Items per page.

    Returns:
        List of product dicts.
    """
    all_products = []
    current_page = 1
    offset = 0

    session = create_session()

    print(f'\n🔍  Buscando produtos para: "{query}"')
    print(f"{'─' * 50}")

    while True:
        try:
            result = search_products(
                query, offset=offset, limit=items_per_page, session=session
            )
        except Exception as e:
            print(f"\n❌  Erro na página {current_page}: {e}")
            break

        metadata = result.get("metadata", {})
        total_items = metadata.get("totalRegister", 0)
        total_pages = metadata.get("totalPages", 0) or 1
        products_raw = result.get("results", {}).get("products", [])

        if current_page == 1:
            print(f"📦  Total de produtos encontrados: {total_items}")
            print(f"📄  Total de páginas: {total_pages}")
            if max_pages:
                effective_pages = min(max_pages, total_pages)
                print(f"📋  Páginas a serem coletadas: {effective_pages}")
            print()

        if not products_raw:
            if current_page == 1:
                print("⚠️  Nenhum produto encontrado para esta busca.")
            break

        for item in products_raw:
            product = extract_product_info(item)
            all_products.append(product)

        print(
            f"  ✅  Página {current_page}/{total_pages} — "
            f"{len(products_raw)} produtos coletados "
            f"(total acumulado: {len(all_products)})"
        )

        # Check if we should continue
        if current_page >= total_pages:
            break
        if max_pages and current_page >= max_pages:
            print(f"\n⏹️  Limite de páginas atingido ({max_pages}).")
            break

        current_page += 1
        offset += items_per_page
        time.sleep(REQUEST_DELAY)

    return all_products


# ─── Output ──────────────────────────────────────────────────────────────────

CSV_COLUMNS = [
    "name",
    "brand",
    "sku",
    "price",
    "description",
    "product_description",
    "image_url",
    "product_url",
    "category_1",
    "category_2",
    "category_3",
    "is_kit",
    "num_variants",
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
    safe_query = "".join(
        c if c.isalnum() or c in (" ", "-", "_") else "" for c in query
    ).strip().replace(" ", "_")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"drogaraia_{safe_query}_{timestamp}.csv"


def main():
    parser = argparse.ArgumentParser(
        description="Droga Raia Product Scraper — Busca e extrai informações de produtos.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  python drogaraia_scraper.py "dipirona"
  python drogaraia_scraper.py "vitamina c" --max-pages 2
  python drogaraia_scraper.py "protetor solar" --output resultados.csv
        """,
    )
    parser.add_argument(
        "query", help="Termo de busca (ex: 'dipirona', 'vitamina c')"
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Caminho do arquivo CSV de saída (padrão: drogaraia_<query>_<timestamp>.csv)",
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
