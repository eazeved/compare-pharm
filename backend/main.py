"""
Pharma Search API — FastAPI backend v4
4 farmácias · Cache SQLite · Background refresh
"""

import hashlib
import html
import json
import logging
import random
import re
import unicodedata
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, Float, Index, Integer, String, Text, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from concurrent.futures import ThreadPoolExecutor, as_completed

# ─── Logging ─────────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ─── DB setup ────────────────────────────────────────────────────────────────

DB_PATH   = "/data/pharma.db"
DB_URL    = f"sqlite:///{DB_PATH}"
CACHE_TTL = timedelta(hours=2)

engine = create_engine(DB_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine)

class Base(DeclarativeBase): pass

class SearchCache(Base):
    """One row per query. Stores serialised results + fetch timestamp."""
    __tablename__ = "search_cache"
    id            = Column(Integer, primary_key=True, autoincrement=True)
    query         = Column(String(512), nullable=False, unique=True, index=True)
    fetched_at    = Column(DateTime(timezone=True), nullable=False)
    results_json  = Column(Text, nullable=False)           # CompareResponse JSON
    total_panvel      = Column(Integer, default=0)
    total_paguemenos  = Column(Integer, default=0)
    total_precopopular= Column(Integer, default=0)
    total_saojoao     = Column(Integer, default=0)
    total_matched     = Column(Integer, default=0)

class ProductHistory(Base):
    """Price history per product + store, linked to a query."""
    __tablename__ = "product_history"
    id            = Column(Integer, primary_key=True, autoincrement=True)
    query         = Column(String(512), nullable=False, index=True)
    recorded_at   = Column(DateTime(timezone=True), nullable=False)
    store         = Column(String(64), nullable=False)
    name          = Column(String(512))
    brand         = Column(String(256))
    presentation  = Column(String(256))
    original_price= Column(Float, nullable=True)
    deal_price    = Column(Float, nullable=True)
    discount_pct  = Column(Float, nullable=True)
    product_url   = Column(String(1024))
    __table_args__ = (Index("ix_ph_query_store", "query", "store"),)

Base.metadata.create_all(engine)

# ─── App ─────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Pharma API started. DB: %s", DB_PATH)
    yield

app = FastAPI(title="Pharma Price Compare API", version="4.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])

# ─── Helpers ─────────────────────────────────────────────────────────────────

def _safe_float(v) -> Optional[float]:
    if v is None or v == "": return None
    try:    return float(str(v).replace(",", "."))
    except: return None

def _strip_html(t: str) -> str:
    if not t: return ""
    t = re.sub(r"<[^>]+>", " ", html.unescape(t))
    return re.sub(r"\s+", " ", t).strip()

def _normalize_key(text: str) -> str:
    if not text: return ""
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.lower()
    text = re.sub(r"[®™°]", "", text)
    text = re.sub(r"(\d+)\s*(mg|mcg|g|ml|ui|ufc|bi|tri|un|cp|cps|comp|cap|caps|comprimido|capsula)", r"\1\2", text)
    text = re.sub(r"\b(com|e|de|da|do|das|dos|em|para|por|kit|caixa|blister|frasco|bisnaga|tubo|sache|sachê|pote|envelope|unidade|unidades|display|cada|adulto|infantil)\b", " ", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return " ".join(sorted(text.split()))

def _safe_path_segment(query: str) -> str:
    """
    Sanitizes a search query into a URL-safe path segment for VTEX IS endpoints
    that 500 on spaces in the path (e.g. Preço Popular).
    The actual search is driven by the query= param; the path is routing only.
    """
    stopwords = {"de", "da", "do", "das", "dos", "e", "a", "o", "as", "os",
                 "em", "para", "com", "di"}
    tokens = re.sub(r"[^\w\s]", " ", query.lower()).split()
    significant = [t for t in tokens if t not in stopwords] or tokens[:1]
    return "-".join(significant[:5])

def _best_price(p: Optional[dict]) -> Optional[float]:
    if not p: return None
    v = p.get("deal_price") or p.get("original_price")
    return v if v and v > 0 else None

def _token_sim(a: str, b: str) -> float:
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb: return 0.0
    return len(sa & sb) / len(sa | sb)

def _spf(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}

def _now() -> datetime:
    return datetime.now(timezone.utc)

# ─── Panvel ──────────────────────────────────────────────────────────────────

_PV_BASE_H = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36", "Accept-Language": "pt-BR,pt;q=0.9"}
_PV_API_H  = {**_PV_BASE_H, "Accept": "application/json, text/plain, */*", "Content-Type": "application/json",
              "Origin": "https://www.panvel.com", "app-token": "ZYkPuDaVJEiD", "client-ip": "1", "search-new": "A", "source": "desktop"}

def _pv_extract(item: dict) -> dict:
    pd = item.get("price") or {}; dd = pd.get("discount") or {}
    name = str(item.get("name", "")).strip(); brand = str(item.get("brandName", "")).strip(); pres = str(item.get("presentationTitle", "")).strip()
    orig = _safe_float(pd.get("originalPrice")); deal = _safe_float(pd.get("dealPrice")); disc = _safe_float(dd.get("percentage"))
    return {"store": "Panvel", "name": name, "brand": brand, "presentation": pres,
            "original_price": orig, "deal_price": deal, "price_per_unit": _safe_float(pd.get("pricePerUnit")),
            "discount_percentage": disc, "image_url": str(item.get("image", "")), "product_url": str(item.get("link", "")),
            "availability": "Disponível" if not item.get("redirectToItemDetailPage", False) else "Consultar",
            "_match_key": _normalize_key(f"{name} {brand} {pres}")}

def fetch_panvel(query: str, per_page: int = 48) -> list[dict]:
    s = requests.Session()
    try: s.get("https://www.panvel.com/", headers=_PV_BASE_H, timeout=10)
    except: pass
    h = {**_PV_API_H, "Referer": f"https://www.panvel.com/panvel/buscarProduto.do?termoPesquisa={query}",
         "finger-print": hashlib.md5(str(random.random()).encode()).hexdigest(),
         "user-id": str(random.randint(1_000_000, 9_999_999)), "sessionid": str(uuid.uuid4())}
    r = s.post("https://www.panvel.com/api/v3/search", headers=h, params={"type": "CSR", "uf": "-"},
               json={"term": query, "itemsPerPage": per_page, "currentPage": 1, "assortment": "mais relevantes",
                     "filters": [], "searchOffers": False, "searchType": "term"}, timeout=30)
    r.raise_for_status()
    data = r.json()
    if "items" not in data: raise ValueError("Unexpected Panvel response")
    return [_pv_extract(i) for i in data.get("items", [])]

# ─── VTEX generic extractor (Pague Menos, Preço Popular, São João) ───────────

def _vtex_extract(product: dict, store_name: str, base_url: str) -> dict:
    name  = product.get("productName", "").strip()
    brand = product.get("brand", "").strip()
    items = product.get("items", [])
    image_url = pres = ""; price = list_price = avail_qty = 0
    if items:
        item = items[0]; sku_name = item.get("nameComplete", "") or item.get("name", "")
        imgs = item.get("images", [])
        if imgs:
            raw = imgs[0].get("imageUrl", "")
            if raw.startswith("//"): raw = "https:" + raw
            image_url = re.sub(r"\?v=\d+$", "", raw)
        sellers = item.get("sellers", [])
        if sellers:
            offer = sellers[0].get("commertialOffer", {})
            price = _safe_float(offer.get("Price")) or 0
            list_price = _safe_float(offer.get("ListPrice")) or 0
            avail_qty = offer.get("AvailableQuantity", 0)
        m = re.search(r"(\d+\s*(?:mg|mcg|g|ml|ui).*)", sku_name, re.IGNORECASE)
        pres = m.group(1).strip() if m else sku_name
    link = product.get("link", "") or f"/{product.get('linkText', '')}/p"
    product_url = link if link.startswith("http") else f"{base_url}{link}"
    has_deal = price and list_price and price > 0 and list_price > price
    disc = round((1 - price / list_price) * 100, 1) if has_deal else None
    return {"store": store_name, "name": name, "brand": brand, "presentation": pres,
            "original_price": list_price if list_price > 0 else (price if price > 0 else None),
            "deal_price": price if has_deal else None, "price_per_unit": None,
            "discount_percentage": disc, "image_url": image_url, "product_url": product_url,
            "availability": "Disponível" if avail_qty and avail_qty > 0 else "Indisponível",
            "_match_key": _normalize_key(f"{name} {brand} {pres}")}

# ─── Pague Menos ─────────────────────────────────────────────────────────────

_PM_BASE   = "https://www.paguemenos.com.br"
_PM_SEARCH = f"{_PM_BASE}/api/io/_v/api/intelligent-search/product_search/"
_PM_H      = {"User-Agent": _PV_BASE_H["User-Agent"], "Accept": "application/json", "Accept-Language": "pt-BR,pt;q=0.9", "Referer": f"{_PM_BASE}/"}

def fetch_paguemenos(query: str, per_page: int = 50) -> list[dict]:
    s = requests.Session()
    try: s.get(_PM_BASE, headers=_PM_H, timeout=10)
    except: pass
    r = s.get(f"{_PM_SEARCH}{query}", headers=_PM_H, params={"page": 1, "count": per_page, "locale": "pt-BR", "query": query}, timeout=30)
    r.raise_for_status(); data = r.json()
    if "products" not in data: raise ValueError("Unexpected Pague Menos response")
    return [_vtex_extract(p, "Pague Menos", _PM_BASE) for p in data.get("products", [])]

# ─── Preço Popular ────────────────────────────────────────────────────────────

_PP_BASE   = "https://www.precopopular.com.br"
_PP_SEARCH = f"{_PP_BASE}/api/intelligent-search/product_search"
_PP_H      = {"User-Agent": _PV_BASE_H["User-Agent"], "Accept": "application/json", "Accept-Language": "pt-BR,pt;q=0.9", "Referer": f"{_PP_BASE}/"}

def fetch_precopopular(query: str, per_page: int = 50) -> list[dict]:
    s = requests.Session()
    try: s.get(_PP_BASE, headers=_PP_H, timeout=10)
    except: pass
    # Path segment must NOT contain spaces — Preço Popular's VTEX router returns 500
    # The full query goes in the query= param which drives the actual search
    r = s.get(
        f"{_PP_SEARCH}/{_safe_path_segment(query)}",
        headers=_PP_H,
        params={"page": 1, "count": per_page, "locale": "pt-BR", "query": query},
        timeout=30,
    )
    r.raise_for_status(); data = r.json()
    if "products" not in data: raise ValueError("Unexpected Preço Popular response")
    return [_vtex_extract(p, "Preço Popular", _PP_BASE) for p in data.get("products", [])]

# ─── São João ─────────────────────────────────────────────────────────────────

_SJ_BASE   = "https://www.saojoaofarmacias.com.br"
_SJ_SEARCH = f"{_SJ_BASE}/api/io/_v/api/intelligent-search/product_search"

# Full browser navigation headers — required to pass WAF on homepage/search page visits
_SJ_NAV_H = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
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

# XHR headers for the actual API call — must use same session/cookies from nav phase
_SJ_API_H = {
    "User-Agent": _SJ_NAV_H["User-Agent"],
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": f"{_SJ_BASE}/",
    "Origin": _SJ_BASE,
    "Connection": "keep-alive",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}

def fetch_saojoao(query: str, per_page: int = 48) -> list[dict]:
    """
    Fetches São João products with a two-step session bootstrap.

    IMPORTANT: São João's WAF (Cloudflare) blocks requests from datacenter/cloud IPs
    with "Host not in allowlist". Without a successful homepage visit to collect
    session cookies, the VTEX IS API ignores the search term and returns shelf
    default products (completely unrelated results).

    This function probes the homepage first. If the WAF blocks it (403/empty cookies),
    we raise a clear error instead of returning misleading results.
    """
    s = requests.Session()
    encoded_query = requests.utils.quote(query)

    # Step 1: probe homepage — abort only on explicit 403 WAF block
    try:
        probe = s.get(_SJ_BASE, headers=_SJ_NAV_H, timeout=15)
        if probe.status_code == 403:
            raise ValueError(
                "São João WAF bloqueou a requisição (403). "
                "Verifique se o container tem acesso externo ou tente novamente."
            )
    except requests.RequestException as e:
        raise ValueError(f"São João inacessível durante inicialização de sessão: {e}")

    # Step 2: visit search page to activate VTEX IS session context for this query
    try:
        s.get(f"{_SJ_BASE}/busca/{encoded_query}", headers=_SJ_NAV_H, timeout=15)
    except Exception as e:
        log.debug("SJ search page warmup failed (non-fatal): %s", e)

    log.debug("SJ session cookies after bootstrap: %s", list(s.cookies.keys()))

    # Step 3: API call with warmed session — query in both path and param
    r = s.get(
        f"{_SJ_SEARCH}/{encoded_query}",
        headers=_SJ_API_H,
        params={
            "page":     1,
            "count":    per_page,
            "locale":   "pt-BR",
            "query":    query,
            "sort":     "score:desc",
            "operator": "and",
        },
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    if "products" not in data:
        raise ValueError("Unexpected São João response structure")

    products = data.get("products", [])
    log.info("SJ returned %d products for '%s' (recordsFiltered=%s)", len(products), query, data.get("recordsFiltered"))
    return [_vtex_extract(p, "São João", _SJ_BASE) for p in products]

# ─── Fetch all stores ─────────────────────────────────────────────────────────

STORE_FETCHERS = {
    "panvel":       lambda q, pp: fetch_panvel(q, min(pp, 48)),
    "paguemenos":   lambda q, pp: fetch_paguemenos(q, pp),
    "precopopular": lambda q, pp: fetch_precopopular(q, pp),
    "saojoao":      lambda q, pp: fetch_saojoao(q, min(pp, 48)),
}

def fetch_all_stores(query: str, per_page: int = 48, stores: list[str] | None = None) -> tuple[dict[str, list[dict]], dict[str, str]]:
    active  = {k: fn for k, fn in STORE_FETCHERS.items() if not stores or k in stores}
    results = {k: [] for k in STORE_FETCHERS}
    errors: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=max(len(active), 1)) as ex:
        futures = {ex.submit(fn, query, per_page): name for name, fn in active.items()}
        for fut in as_completed(futures):
            name = futures[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                msg = str(e)
                if "WAF blocked" in msg or "Host not in allowlist" in msg:
                    msg = "Bloqueado pelo WAF (IP de datacenter). Funciona apenas em IP residencial."
                errors[name] = msg
                log.warning("Store %s failed: %s", name, e)
    if errors:
        log.warning("Fetch errors: %s", errors)
    return results, errors

# ─── Matching engine (N-way) ──────────────────────────────────────────────────

def _find_best(candidate: dict, pool: list[dict], used: set, threshold: float):
    best_score, best_item, best_idx = 0.0, None, -1
    for idx, item in enumerate(pool):
        if idx in used: continue
        score = _token_sim(candidate["_match_key"], item["_match_key"])
        if score > best_score: best_score, best_item, best_idx = score, item, idx
    return (best_item, best_idx, best_score) if best_score >= threshold else (None, -1, 0.0)

def match_products_nway(store_results: dict[str, list[dict]], threshold: float = 0.55) -> list[dict]:
    """
    N-way matching: âncora na Panvel; para lojas sem produto Panvel correspondente,
    tenta cruzar entre si também.
    """
    stores = list(store_results.keys())
    used   = {k: set() for k in stores}
    groups = []

    anchor = "panvel"
    others = [k for k in stores if k != anchor]

    for pv in store_results.get(anchor, []):
        group = {anchor: pv}
        scores = []
        for other in others:
            item, idx, score = _find_best(pv, store_results[other], used[other], threshold)
            if item: used[other].add(idx)
            group[other] = item
            scores.append(score)

        prices = {k: _best_price(v) for k, v in group.items() if v}
        valid  = {k: v for k, v in prices.items() if v}
        cheapest    = min(valid, key=valid.get) if len(valid) > 1 else None
        most_exp    = max(valid, key=valid.get) if len(valid) > 1 else None
        saving      = round(valid[most_exp] - valid[cheapest], 2) if cheapest and most_exp and cheapest != most_exp else None
        has_any_match = any(group.get(o) for o in others)

        groups.append({
            "type": "match" if has_any_match else "anchor_only",
            **group,
            "cheaper": cheapest, "saving": saving,
            "match_score": round(max(scores) if scores else 0.0, 2),
        })

    # Unmatched products from non-anchor stores — try to cross-match among themselves
    remaining = {k: [(i, p) for i, p in enumerate(store_results[k]) if i not in used[k]] for k in others}
    processed_remaining: set[tuple] = set()

    for k, items in remaining.items():
        for idx, prod in items:
            if (k, idx) in processed_remaining: continue
            processed_remaining.add((k, idx))
            group = {sk: None for sk in stores}
            group[k] = prod
            for other in others:
                if other == k: continue
                other_pool = [p for i2, p in remaining[other] if (other, i2) not in processed_remaining]
                item, _, score = _find_best(prod, other_pool, set(), threshold)
                if item:
                    # mark used
                    for i2, p2 in remaining[other]:
                        if p2 is item:
                            processed_remaining.add((other, i2))
                            break
                    group[other] = item

            prices = {sk: _best_price(v) for sk, v in group.items() if v}
            valid  = {sk: v for sk, v in prices.items() if v}
            cheapest = min(valid, key=valid.get) if len(valid) > 1 else None
            most_exp = max(valid, key=valid.get) if len(valid) > 1 else None
            saving   = round(valid[most_exp] - valid[cheapest], 2) if cheapest and most_exp and cheapest != most_exp else None
            has_match = sum(1 for v in group.values() if v) > 1

            groups.append({
                "type": "match" if has_match else f"{k}_only",
                **group,
                "cheaper": cheapest, "saving": saving, "match_score": 0.0,
            })

    return groups

# ─── DB cache helpers ─────────────────────────────────────────────────────────

def _cache_key(query: str, stores: list[str] | None = None) -> str:
    q = query.lower().strip()
    if stores:
        return f"{q}|stores:{','.join(sorted(stores))}"
    return q

def _cache_get(db: Session, query: str, stores: list[str] | None = None) -> Optional[SearchCache]:
    return db.query(SearchCache).filter(SearchCache.query == _cache_key(query, stores)).first()

def _cache_is_fresh(row: SearchCache) -> bool:
    age = _now() - row.fetched_at.replace(tzinfo=timezone.utc)
    return age < CACHE_TTL

def _cache_save(db: Session, query: str, response_data: dict, store_totals: dict, stores: list[str] | None = None):
    q = _cache_key(query, stores)
    row = db.query(SearchCache).filter(SearchCache.query == q).first()  # q is already the cache key
    now = _now()
    if row:
        row.fetched_at    = now
        row.results_json  = json.dumps(response_data)
        row.total_panvel       = store_totals.get("panvel", 0)
        row.total_paguemenos   = store_totals.get("paguemenos", 0)
        row.total_precopopular = store_totals.get("precopopular", 0)
        row.total_saojoao      = store_totals.get("saojoao", 0)
        row.total_matched      = response_data.get("total_matched", 0)
    else:
        row = SearchCache(
            query=q, fetched_at=now,
            results_json=json.dumps(response_data),
            total_panvel=store_totals.get("panvel", 0),
            total_paguemenos=store_totals.get("paguemenos", 0),
            total_precopopular=store_totals.get("precopopular", 0),
            total_saojoao=store_totals.get("saojoao", 0),
            total_matched=response_data.get("total_matched", 0),
        )
        db.add(row)
    db.commit()

def _history_save(db: Session, query: str, store_results: dict[str, list[dict]]):
    """Appends a price snapshot for each product found."""
    now = _now()
    for store_key, products in store_results.items():
        for p in products:
            db.add(ProductHistory(
                query=query.lower().strip(), recorded_at=now,
                store=p.get("store", store_key),
                name=p.get("name"), brand=p.get("brand"), presentation=p.get("presentation"),
                original_price=p.get("original_price"), deal_price=p.get("deal_price"),
                discount_pct=p.get("discount_percentage"), product_url=p.get("product_url"),
            ))
    db.commit()

# ─── Core response builder ────────────────────────────────────────────────────

def build_compare_response(query: str, store_results: dict[str, list[dict]], store_errors: dict[str, str] | None = None) -> dict:
    groups = match_products_nway(store_results)

    def sp(d):
        if not d: return None
        return {k: v for k, v in d.items() if not k.startswith("_")}

    results = []
    for g in groups:
        results.append({
            "type":         g["type"],
            "match_score":  g.get("match_score"),
            "panvel":       sp(g.get("panvel")),
            "paguemenos":   sp(g.get("paguemenos")),
            "precopopular": sp(g.get("precopopular")),
            "saojoao":      sp(g.get("saojoao")),
            "cheaper":      g.get("cheaper"),
            "saving":       g.get("saving"),
        })

    return {
        "query":              query,
        "total_panvel":       len(store_results.get("panvel", [])),
        "total_paguemenos":   len(store_results.get("paguemenos", [])),
        "total_precopopular": len(store_results.get("precopopular", [])),
        "total_saojoao":      len(store_results.get("saojoao", [])),
        "total_matched":      sum(1 for g in groups if g["type"] == "match"),
        "results":            results,
        "fetched_at":         _now().isoformat(),
        "from_cache":         False,
        "store_errors":       store_errors or {},
    }

def background_refresh(query: str, per_page: int, stores: list[str] | None = None):
    """Runs in background thread: re-fetches selected stores and updates cache."""
    log.info("[BG] Refreshing cache for '%s' stores=%s", query, stores)
    try:
        store_results, _ = fetch_all_stores(query, per_page, stores)
        if not any(store_results.values()):
            log.warning("[BG] No results for '%s', skipping cache update", query)
            return
        response = build_compare_response(query, store_results)
        db = SessionLocal()
        try:
            _cache_save(db, query, response, {k: len(v) for k, v in store_results.items()}, stores)  # bg
            _history_save(db, query, store_results)
        finally:
            db.close()
        log.info("[BG] Cache refreshed for '%s' — %d groups", query, len(response["results"]))
    except Exception as e:
        log.error("[BG] Refresh failed for '%s': %s", query, e)

# ─── Models ──────────────────────────────────────────────────────────────────

class StoreProduct(BaseModel):
    store: str
    name: str
    brand: str
    presentation: str
    original_price: Optional[float] = None
    deal_price: Optional[float] = None
    price_per_unit: Optional[float] = None
    discount_percentage: Optional[float] = None
    image_url: str
    product_url: str
    availability: str

class MatchedGroup(BaseModel):
    type: str
    match_score: Optional[float] = None
    panvel: Optional[StoreProduct] = None
    paguemenos: Optional[StoreProduct] = None
    precopopular: Optional[StoreProduct] = None
    saojoao: Optional[StoreProduct] = None
    cheaper: Optional[str] = None
    saving: Optional[float] = None

class CompareResponse(BaseModel):
    query: str
    total_panvel: int
    total_paguemenos: int
    total_precopopular: int
    total_saojoao: int
    total_matched: int
    results: list[MatchedGroup]
    fetched_at: str
    from_cache: bool
    store_errors: dict[str, str] = {}

class CacheEntry(BaseModel):
    query: str
    fetched_at: str
    total_matched: int
    total_panvel: int
    total_paguemenos: int
    total_precopopular: int
    total_saojoao: int
    is_fresh: bool

class SingleStoreResponse(BaseModel):
    query: str; store: str; total: int; products: list[StoreProduct]

# ─── Routes ──────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "db": "ok"}
    finally:
        db.close()

@app.get("/compare", response_model=CompareResponse)
def compare(
    background_tasks: BackgroundTasks,
    q: str = Query(..., min_length=1),
    per_page: int = Query(48, ge=8, le=50),
    force_refresh: bool = Query(False, description="Ignora cache e busca ao vivo"),
    stores: Optional[str] = Query(None, description="Lojas separadas por vírgula: panvel,paguemenos,precopopular,saojoao"),
):
    """
    Compara preços nas farmácias selecionadas.
    - stores=None → todas as 4 lojas (padrão)
    - stores=panvel,saojoao → apenas Panvel e São João
    Cache é separado por combinação de query + lojas selecionadas.
    """
    VALID_STORES = set(STORE_FETCHERS.keys())
    selected: list[str] | None = None
    if stores:
        selected = [s.strip() for s in stores.split(",") if s.strip() in VALID_STORES]
        if not selected:
            raise HTTPException(status_code=400, detail=f"No valid stores. Valid: {sorted(VALID_STORES)}")
        if set(selected) == VALID_STORES:
            selected = None  # all selected = same as default

    db = SessionLocal()
    try:
        cached = _cache_get(db, q, selected)

        if cached and not force_refresh:
            is_fresh = _cache_is_fresh(cached)
            data = json.loads(cached.results_json)
            data["from_cache"] = True
            data["fetched_at"] = cached.fetched_at.isoformat()

            if not is_fresh:
                log.info("Cache stale for '%s' stores=%s — serving stale + refresh", q, selected)
                background_tasks.add_task(background_refresh, q, per_page, selected)

            data.setdefault("store_errors", {})
            return CompareResponse(**data)

        log.info("Cache miss for '%s' stores=%s — fetching live", q, selected)
        store_results, store_errors = fetch_all_stores(q, per_page, selected)
        if not any(store_results.values()):
            raise HTTPException(status_code=502, detail=f"All stores failed: {store_errors}")

        response_data = build_compare_response(q, store_results, store_errors)
        _cache_save(db, q, response_data, {k: len(v) for k, v in store_results.items()}, selected)
        _history_save(db, q, store_results)

        return CompareResponse(**response_data)

    finally:
        db.close()


@app.get("/cache", response_model=list[CacheEntry])
def list_cache():
    """Lista todas as pesquisas em cache e seu status."""
    db = SessionLocal()
    try:
        rows = db.query(SearchCache).order_by(SearchCache.fetched_at.desc()).all()
        return [CacheEntry(
            query=r.query,
            fetched_at=r.fetched_at.isoformat(),
            total_matched=r.total_matched,
            total_panvel=r.total_panvel,
            total_paguemenos=r.total_paguemenos,
            total_precopopular=r.total_precopopular,
            total_saojoao=r.total_saojoao,
            is_fresh=_cache_is_fresh(r),
        ) for r in rows]
    finally:
        db.close()


@app.delete("/cache/{query}")
def delete_cache(query: str):
    """Remove uma entrada específica do cache."""
    db = SessionLocal()
    try:
        row = _cache_get(db, query)
        if not row:
            raise HTTPException(status_code=404, detail="Query not in cache")
        db.delete(row)
        db.commit()
        return {"deleted": query}
    finally:
        db.close()


@app.get("/history/{query}")
def price_history(query: str, limit: int = Query(500, ge=1, le=2000)):
    """Retorna histórico de preços para uma query."""
    db = SessionLocal()
    try:
        rows = (db.query(ProductHistory)
                .filter(ProductHistory.query == query.lower().strip())
                .order_by(ProductHistory.recorded_at.desc())
                .limit(limit).all())
        return [{"recorded_at": r.recorded_at.isoformat(), "store": r.store, "name": r.name,
                 "brand": r.brand, "original_price": r.original_price, "deal_price": r.deal_price,
                 "discount_pct": r.discount_pct} for r in rows]
    finally:
        db.close()


@app.get("/search/panvel", response_model=SingleStoreResponse)
def search_panvel(q: str = Query(..., min_length=1), per_page: int = Query(48, enum=[16, 24, 48])):
    try: products = fetch_panvel(q, per_page)
    except Exception as e: raise HTTPException(502, detail=f"Panvel: {e}")
    return SingleStoreResponse(query=q, store="Panvel", total=len(products),
        products=[StoreProduct(**_spf(p)) for p in products])

@app.get("/search/paguemenos", response_model=SingleStoreResponse)
def search_paguemenos(q: str = Query(..., min_length=1), per_page: int = Query(48, ge=8, le=50)):
    try: products = fetch_paguemenos(q, per_page)
    except Exception as e: raise HTTPException(502, detail=f"Pague Menos: {e}")
    return SingleStoreResponse(query=q, store="Pague Menos", total=len(products),
        products=[StoreProduct(**_spf(p)) for p in products])

@app.get("/search/precopopular", response_model=SingleStoreResponse)
def search_precopopular(q: str = Query(..., min_length=1), per_page: int = Query(50, ge=8, le=50)):
    try: products = fetch_precopopular(q, per_page)
    except Exception as e: raise HTTPException(502, detail=f"Preço Popular: {e}")
    return SingleStoreResponse(query=q, store="Preço Popular", total=len(products),
        products=[StoreProduct(**_spf(p)) for p in products])

@app.get("/search/saojoao", response_model=SingleStoreResponse)
def search_saojoao(q: str = Query(..., min_length=1), per_page: int = Query(48, ge=8, le=50)):
    try: products = fetch_saojoao(q, per_page)
    except Exception as e: raise HTTPException(502, detail=f"São João: {e}")
    return SingleStoreResponse(query=q, store="São João", total=len(products),
        products=[StoreProduct(**_spf(p)) for p in products])
