#!/usr/bin/env python3
"""
Preço Popular Product Scraper
==============================
Scrapes product information from Preço Popular pharmacy website
(https://www.precopopular.com.br) based on a search query.
Uses the VTEX Intelligent Search API to fetch product data and saves
results to a CSV file.

FIX: The Preço Popular VTEX IS endpoint returns HTTP 500 when the URL path
segment contains spaces (%20). The path is only used for routing — the actual
search is driven by the `query=` parameter. This version sanitizes the path
segment to hyphen-separated tokens, keeping the full query in the param.

Usage:
    python precopopular_scraper.py "dipirona"
    python precopopular_scraper.py "Dimesilato de Lisdexanfetamina" --max-pages 3
    python precopopular_scraper.py "protetor solar" --output resultados.csv
"""

import argparse
import csv
import math
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests


# ─── Constants ───────────────────────────────────────────────────────────────

BASE_URL = "https://www.precopopular.com.br"
SEARCH_API_URL = f"{BASE_URL}/api/intelligent-search/product_search"
DEFAULT_ITEMS_PER_PAGE = 50  # VTEX max per page
REQUEST_DELAY = 1.0

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": BASE_URL + "/",
}


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _safe_path_segment(query: str) -> str:
    """
    Produces a URL-safe path segment for the VTEX IS router.

    The Preco Popular endpoint returns HTTP 500 when the path contains spaces
    (even percent-encoded as %20). The router only uses the path for dispatch;
    the `query=` param drives the actual search results, so we can safely
    simplify the path to hyphen-joined significant tokens.
    """
    stopwords = {"de", "da", "do", "das", "dos", "e", "a", "o", "as", "os",
                 "em", "para", "com", "di"}
    tokens = re.sub(r"[^\w\s]", " ", query.lower()).split()
    significant = [t for t in tokens if t not in stopwords] or tokens[:1]
    return "-".join(significant[:5])


def _strip_html(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


# ─── Core Scraper ────────────────────────────────────────────────────────────

def search_products(
    query: str,
    page: int = 1,
    items_per_page: int = DEFAULT_ITEMS_PER_PAGE,
    session: requests.Session | None = None,
) -> dict:
    """
    Search for products on Preco Popular using the VTEX Intelligent Search API.
    """
    requester = session or requests

    # Path segment must NOT contain spaces — use sanitized version
    # The full query goes into the `query=` param for actual search filtering
    url = f"{SEARCH_API_URL}/{_safe_path_segment(query)}"

    params = {
        "page":   page,
        "count":  items_per_page,
        "locale": "pt-BR",
        "query":  query,          # full query here — this drives the search
    }

    response = requester.get(url, headers=HEADERS, params=params, timeout=30)
    response.raise_for_status()

    data = response.json()
    if not isinstance(data, dict) or "products" not in data:
        raise ValueError(
            f"Unexpected API response: "
            f"{list(data.keys()) if isinstance(data, dict) else type(data)}"
        )
    return data


def extract_product_info(product: dict) -> dict:
    name        = product.get("productName", "").strip()
    brand       = product.get("brand", "").strip()
    product_id  = product.get("productId", "")
    product_ref = product.get("productReference", "").strip()
    description = _strip_html(product.get("description", ""))
    link        = product.get("link", "")
    product_url = f"{BASE_URL}{link}" if link and not link.startswith("http") else link
    categories  = product.get("categories", [])
    category    = categories[0] if categories else ""

    items  = product.get("items", [])
    item   = items[0] if items else {}
    images = item.get("images", [])
    image_url = ""
    if images:
        raw = images[0].get("imageUrl", "")
        image_url = "https:" + raw if raw.startswith("//") else raw

    ean     = item.get("ean", "")
    sellers = item.get("sellers", [])
    offer   = sellers[0].get("commertialOffer", {}) if sellers else {}

    price      = offer.get("Price", "")
    list_price = offer.get("ListPrice", "")
    spot_price = offer.get("spotPrice", "")
    avail_qty  = offer.get("AvailableQuantity", 0)
    availability = "Disponível" if avail_qty and avail_qty > 0 else "Indisponível"

    discount_percentage = discount_value = ""
    if list_price and price and list_price > price and list_price > 0:
        discount_value      = round(list_price - price, 2)
        discount_percentage = round((discount_value / list_price) * 100, 1)

    installments_list = offer.get("Installments", [])
    installments_info = ""
    if installments_list:
        best = max(installments_list, key=lambda x: x.get("NumberOfInstallments", 0))
        n, v = best.get("NumberOfInstallments", 1), best.get("Value", 0)
        if n > 1:
            installments_info = f"{n}x de R$ {v:.2f}"

    teasers    = offer.get("teasers", [])
    promotions = "; ".join(t.get("name", "") for t in teasers if t.get("name"))
    highlights = product.get("clusterHighlights", [])
    tags       = ", ".join(h.get("name", "") for h in highlights if h.get("name"))

    return {
        "name": name, "brand": brand, "product_id": product_id,
        "product_reference": product_ref, "ean": ean,
        "description": description[:500] if description else "",
        "price": price, "list_price": list_price, "spot_price": spot_price,
        "discount_percentage": discount_percentage, "discount_value": discount_value,
        "installments": installments_info, "availability": availability,
        "image_url": image_url, "product_url": product_url,
        "category": category, "tags": tags, "promotions": promotions,
    }


def scrape_all_products(
    query: str,
    max_pages: int | None = None,
    items_per_page: int = DEFAULT_ITEMS_PER_PAGE,
) -> list[dict]:
    all_products  = []
    current_page  = 1
    session       = requests.Session()

    print(f'\n Buscando produtos para: "{query}"')
    print(f"{'─' * 50}")
    print(f"   Path segment: /{_safe_path_segment(query)}")
    print()

    while True:
        try:
            data = search_products(query, page=current_page,
                                   items_per_page=items_per_page, session=session)
        except requests.RequestException as e:
            print(f"\n Erro de rede na pagina {current_page}: {e}")
            break
        except ValueError as e:
            print(f"\n Resposta inesperada na pagina {current_page}: {e}")
            break

        total_records = data.get("recordsFiltered", 0)
        products      = data.get("products", [])
        total_pages   = min(math.ceil(total_records / items_per_page) if total_records else 0, 50)

        if current_page == 1:
            print(f"   Total de produtos: {total_records}")
            print(f"   Total de paginas:  {total_pages}")
            if max_pages:
                print(f"   Paginas a coletar: {min(max_pages, total_pages)}")
            print()

        if not products:
            if current_page == 1:
                print("   Nenhum produto encontrado.")
            break

        for p in products:
            all_products.append(extract_product_info(p))

        print(f"  Pagina {current_page}/{total_pages} — {len(products)} produtos (total: {len(all_products)})")

        if current_page >= total_pages:
            break
        if max_pages and current_page >= max_pages:
            print(f"\n  Limite de paginas atingido ({max_pages}).")
            break

        current_page += 1
        time.sleep(REQUEST_DELAY)

    session.close()
    return all_products


# ─── Output ──────────────────────────────────────────────────────────────────

CSV_COLUMNS = [
    "name", "brand", "product_id", "product_reference", "ean", "description",
    "price", "list_price", "spot_price", "discount_percentage", "discount_value",
    "installments", "availability", "image_url", "product_url",
    "category", "tags", "promotions",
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
    return f"precopopular_{safe}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Preco Popular Product Scraper",
        epilog="""
Exemplos:
  python precopopular_scraper.py "dipirona"
  python precopopular_scraper.py "Dimesilato de Lisdexanfetamina"
  python precopopular_scraper.py "vitamina c" --max-pages 2
        """,
    )
    parser.add_argument("query")
    parser.add_argument("-o", "--output", default=None)
    parser.add_argument("--max-pages", type=int, default=None)
    parser.add_argument("--items-per-page", type=int, default=DEFAULT_ITEMS_PER_PAGE)
    args = parser.parse_args()

    if not 1 <= args.items_per_page <= 50:
        parser.error("--items-per-page deve ser entre 1 e 50")

    products = scrape_all_products(args.query, args.max_pages, args.items_per_page)
    if not products:
        print("\n Nenhum produto coletado.")
        sys.exit(1)

    saved = save_to_csv(products, args.output or build_default_filename(args.query))
    print(f"\n{'─' * 50}")
    print(f" {len(products)} produtos salvos em: {saved}")
    print(f"{'─' * 50}\n")


if __name__ == "__main__":
    main()
