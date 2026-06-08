#!/usr/bin/env python3
"""
Pague Menos Product Scraper
============================
Scrapes product information from Pague Menos pharmacy website
(https://www.paguemenos.com.br) based on a search query.
Uses the VTEX Intelligent Search API to fetch product data and saves
results to a CSV file.

Usage:
    python paguemenos_scraper.py "dipirona"
    python paguemenos_scraper.py "vitamina c" --max-pages 3
    python paguemenos_scraper.py "protetor solar" --output resultados.csv --items-per-page 48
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

BASE_URL = "https://www.paguemenos.com.br"
SEARCH_API_URL = f"{BASE_URL}/api/io/_v/api/intelligent-search/product_search/"
DEFAULT_ITEMS_PER_PAGE = 24
MAX_ITEMS_PER_PAGE = 50  # VTEX intelligent search max
REQUEST_DELAY = 1.0  # seconds between requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": f"{BASE_URL}/",
}


# ─── Helpers ─────────────────────────────────────────────────────────────────


def strip_html(text: str) -> str:
    """Remove HTML tags and decode entities from a string."""
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# ─── Core Scraper ────────────────────────────────────────────────────────────


def search_products(
    query: str,
    page: int = 1,
    items_per_page: int = DEFAULT_ITEMS_PER_PAGE,
    session: requests.Session | None = None,
) -> dict:
    """
    Search for products on Pague Menos using the VTEX Intelligent Search API.

    Args:
        query: Search term (e.g., "dipirona").
        page: Page number (1-based).
        items_per_page: Number of items per page (max 50).
        session: Optional requests session for connection reuse.

    Returns:
        dict with keys: products, recordsFiltered, pagination, etc.

    Raises:
        requests.RequestException: On network errors.
        ValueError: If the API returns an unexpected response.
    """
    requester = session or requests

    params = {
        "page": page,
        "count": items_per_page,
        "locale": "pt-BR",
        "query": query,
    }

    url = f"{SEARCH_API_URL}{query}"

    response = requester.get(
        url,
        headers=HEADERS,
        params=params,
        timeout=30,
    )
    response.raise_for_status()

    data = response.json()
    if not isinstance(data, dict) or "products" not in data:
        raise ValueError(
            f"Unexpected API response structure: "
            f"{list(data.keys()) if isinstance(data, dict) else type(data)}"
        )

    return data


def extract_product_info(product: dict) -> dict:
    """
    Extract structured product information from a raw VTEX product.

    Args:
        product: Raw product dict from the VTEX API.

    Returns:
        dict with standardized product fields.
    """
    # Basic info
    product_name = product.get("productName", "").strip()
    brand = product.get("brand", "").strip()
    product_id = product.get("productId", "")
    product_ref = product.get("productReference", "")
    description_raw = product.get("description", "") or ""
    description = strip_html(description_raw)
    link_text = product.get("linkText", "")
    product_url = product.get("link", "") or f"/{link_text}/p"
    if product_url and not product_url.startswith("http"):
        product_url = f"{BASE_URL}{product_url}"

    # Categories
    categories = product.get("categories", [])
    category_path = categories[0] if categories else ""

    # Price range
    price_range = product.get("priceRange", {})
    selling_price_range = price_range.get("sellingPrice", {})
    list_price_range = price_range.get("listPrice", {})

    # Extract from first SKU/item
    items = product.get("items", [])
    sku_name = ""
    sku_id = ""
    ean = ""
    image_url = ""
    price = ""
    list_price = ""
    available_quantity = 0
    seller_name = ""
    measurement_unit = ""

    if items:
        item = items[0]
        sku_name = item.get("nameComplete", "") or item.get("name", "")
        sku_id = item.get("itemId", "")
        measurement_unit = item.get("measurementUnit", "")

        # EAN
        ean_info = item.get("ean", "")
        if isinstance(ean_info, list):
            ean = ean_info[0] if ean_info else ""
        else:
            ean = str(ean_info) if ean_info else ""

        # Reference ID
        ref_ids = item.get("referenceId", [])
        if ref_ids and isinstance(ref_ids, list):
            product_ref = product_ref or ref_ids[0].get("Value", "")

        # Images
        images = item.get("images", [])
        if images:
            image_url = images[0].get("imageUrl", "")
            # Clean up VTEX image URL (remove size params for original)
            if image_url:
                image_url = re.sub(r"\?v=\d+$", "", image_url)

        # Sellers & pricing
        sellers = item.get("sellers", [])
        if sellers:
            seller = sellers[0]
            seller_name = seller.get("sellerName", "")
            offer = seller.get("commertialOffer", {})
            price = offer.get("Price", "")
            list_price = offer.get("ListPrice", "")
            available_quantity = offer.get("AvailableQuantity", 0)

    # Availability
    availability = "Disponível" if available_quantity and available_quantity > 0 else "Indisponível"

    # Discount
    discount_percentage = ""
    if price and list_price and list_price > 0 and price < list_price:
        discount_percentage = round((1 - price / list_price) * 100, 1)

    # Clusters / highlights
    clusters = product.get("clusterHighlights", [])
    highlights = []
    if isinstance(clusters, list):
        for c in clusters:
            if isinstance(c, dict):
                highlights.append(c.get("name", ""))
    elif isinstance(clusters, dict):
        highlights = list(clusters.values())

    return {
        "name": product_name,
        "brand": brand,
        "product_id": product_id,
        "sku_id": sku_id,
        "ean": ean,
        "product_reference": product_ref,
        "price": price,
        "list_price": list_price,
        "discount_percentage": discount_percentage,
        "availability": availability,
        "description": description[:500] if description else "",
        "image_url": image_url,
        "product_url": product_url,
        "category": category_path,
        "seller": seller_name,
        "measurement_unit": measurement_unit,
        "highlights": ", ".join(highlights) if highlights else "",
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
        items_per_page: Items per page (max 50).

    Returns:
        List of product dicts.
    """
    all_products = []
    current_page = 1

    session = requests.Session()
    # Warm up session with homepage visit (sets cookies)
    try:
        session.get(BASE_URL, headers=HEADERS, timeout=15)
    except requests.RequestException:
        pass

    print(f"\n🔍  Buscando produtos para: \"{query}\"")
    print(f"{'─' * 50}")

    while True:
        try:
            data = search_products(
                query, page=current_page, items_per_page=items_per_page, session=session
            )
        except requests.RequestException as e:
            print(f"\n❌  Erro de rede na página {current_page}: {e}")
            break
        except ValueError as e:
            print(f"\n❌  Resposta inesperada na página {current_page}: {e}")
            break

        total_items = data.get("recordsFiltered", 0)
        products = data.get("products", [])
        pagination = data.get("pagination", {})
        total_pages = pagination.get("count", 1)

        if current_page == 1:
            print(f"📦  Total de produtos encontrados: {total_items}")
            print(f"📄  Total de páginas: {total_pages}")
            if max_pages:
                effective_pages = min(max_pages, total_pages)
                print(f"📋  Páginas a serem coletadas: {effective_pages}")
            print()

        if not products:
            if current_page == 1:
                print("⚠️  Nenhum produto encontrado para esta busca.")
            break

        for product in products:
            info = extract_product_info(product)
            all_products.append(info)

        print(
            f"  ✅  Página {current_page}/{total_pages} — "
            f"{len(products)} produtos coletados "
            f"(total acumulado: {len(all_products)})"
        )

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
    "product_id",
    "sku_id",
    "ean",
    "product_reference",
    "price",
    "list_price",
    "discount_percentage",
    "availability",
    "description",
    "image_url",
    "product_url",
    "category",
    "seller",
    "measurement_unit",
    "highlights",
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
    return f"paguemenos_{safe_query}_{timestamp}.csv"


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Pague Menos Product Scraper — "
            "Busca e extrai informações de produtos da Pague Menos."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  python paguemenos_scraper.py "dipirona"
  python paguemenos_scraper.py "vitamina c" --max-pages 2
  python paguemenos_scraper.py "protetor solar" --output resultados.csv
  python paguemenos_scraper.py "shampoo" --items-per-page 48
        """,
    )
    parser.add_argument(
        "query",
        help="Termo de busca (ex: 'dipirona', 'vitamina c')",
    )
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="Caminho do arquivo CSV de saída (padrão: paguemenos_<query>_<timestamp>.csv)",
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
        help=f"Itens por página, máximo {MAX_ITEMS_PER_PAGE} (padrão: {DEFAULT_ITEMS_PER_PAGE})",
    )

    args = parser.parse_args()

    # Validate items per page
    if args.items_per_page < 1 or args.items_per_page > MAX_ITEMS_PER_PAGE:
        print(f"❌  Itens por página deve ser entre 1 e {MAX_ITEMS_PER_PAGE}.")
        sys.exit(1)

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
