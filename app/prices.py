import os
import re
from functools import lru_cache
from pathlib import Path
from bs4 import BeautifulSoup
from app.db import get_conn

DEFAULT_SITE_DIR = "/Users/ankushmandal1407/Downloads/FDE_Assignment_Pack_Kestrel_v1.1/bazaarpulse_site"

CITY_LABELS = {
    "mumbai": "Mumbai",
    "delhi": "Delhi NCR",
    "bengaluru": "Bengaluru",
    "chennai": "Chennai",
}

def get_site_dir() -> Path:
    env_dir = os.getenv("BAZAARPULSE_DIR")
    if env_dir and Path(env_dir).exists():
        return Path(env_dir)

    candidates = [
        Path("bazaarpulse_site"),
        Path("../bazaarpulse_site"),
        Path("../FDE_Assignment_Pack_Kestrel_v1.1/bazaarpulse_site"),
        Path.home() / "Downloads/FDE_Assignment_Pack_Kestrel_v1.1/bazaarpulse_site",
    ]
    for p in candidates:
        if p.exists():
            return p

    for pattern in ("*/bazaarpulse_site", "*/*/bazaarpulse_site", "*/*/*/bazaarpulse_site"):
        for found in Path("..").glob(pattern):
            if found.is_dir():
                return found

    return Path("bazaarpulse_site")

def _normalize_tokens(text: str) -> set[str]:
    cleaned = re.sub(r"\b(combo|pack|of|new|offer|fresh|classic|premium|family|best|before|6m|12m)\b", " ", text.lower())
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return {t for t in cleaned.split() if len(t) > 1}

def _extract_price(card) -> float | None:
    paise_el = card.find(attrs={"data-price-paise": True})
    if paise_el and paise_el["data-price-paise"].isdigit():
        return round(int(paise_el["data-price-paise"]) / 100.0, 2)

    el = card.find(class_="sellingPrice") or card.find(class_="amt") or card.find(class_="price")
    if not el:
        return None
    m = re.search(r"([\d,]+(?:\.\d+)?)", el.get_text())
    return float(m.group(1).replace(",", "")) if m else None


@lru_cache(maxsize=1)
def load_competitor_listings() -> list[dict]:
    """Parse city/**/*.html across all 4 cities while respecting robots.txt (no /internal/ or /admin/)."""
    site_dir = get_site_dir()
    city_root = site_dir / "city"
    if not city_root.exists():
        return []

    seen_ids: set[str] = set()
    listings: list[dict] = []

    for html_file in sorted(city_root.rglob("*.html")):
        slug = html_file.relative_to(city_root).parts[0].lower()
        city_name = CITY_LABELS.get(slug, slug.title())

        soup = BeautifulSoup(html_file.read_text(encoding="utf-8", errors="ignore"), "html.parser")
        for card in soup.find_all("div", class_="product-item"):
            lid = card.get("data-listing-id", "")
            if lid and lid in seen_ids:
                continue

            title_el = card.find("strong")
            shelf_price = _extract_price(card)
            if not title_el or shelf_price is None:
                continue

            title = title_el.get_text(strip=True)
            muted_divs = [d.get_text(" ", strip=True) for d in card.find_all("div", class_="muted")]
            meta_line = muted_divs[0] if len(muted_divs) > 0 else ""
            stock_line = muted_divs[1] if len(muted_divs) > 1 else ""

            meta_parts = [p.strip() for p in meta_line.split("·")]
            retailer = meta_parts[0] if len(meta_parts) > 0 else "Unknown"
            category = meta_parts[2] if len(meta_parts) > 2 else "Unknown"
            in_stock = "in stock" in stock_line.lower()

            if lid:
                seen_ids.add(lid)

            listings.append({
                "listing_id": lid,
                "title": title,
                "tokens": _normalize_tokens(title),
                "city": city_name,
                "category": category,
                "retailer": retailer,
                "shelf_price": shelf_price,
                "in_stock": in_stock,
            })

    return listings

def get_price_comparison(city: str | None = None, limit: int = 12) -> dict:
    listings = load_competitor_listings()
    if not listings:
        return {"cities": [], "rows": [], "summary": {"total_listings_parsed": 0, "matched_records": 0}}

    with get_conn() as conn:
        skus = [dict(r) for r in conn.execute("""
            SELECT product_id, sku_code, product_name, brand, category,
                   pack_size_value, pack_size_uom, mrp_inr, list_price_inr
            FROM products
            WHERE UPPER(COALESCE(status, '')) = 'ACTIVE'
        """).fetchall()]

    sku_index = []
    for s in skus:
        full_label = f"{s['brand']} {s['product_name']} {int(s['pack_size_value'])}{s['pack_size_uom']}"
        sku_index.append((s, _normalize_tokens(full_label)))

    matched = []
    for item in listings:
        if city and item["city"].lower() != city.lower():
            continue
        best_sku = None
        best_score = 0.0
        for s, s_tokens in sku_index:
            if not s_tokens or s["category"].lower() != item["category"].lower():
                continue
            overlap = len(item["tokens"] & s_tokens) / len(s_tokens)
            if overlap > best_score:
                best_score = overlap
                best_sku = s

        if best_sku and best_score >= 0.6:
            gap_inr = round(best_sku["mrp_inr"] - item["shelf_price"], 2)
            gap_pct = round((gap_inr / best_sku["mrp_inr"]) * 100, 1) if best_sku["mrp_inr"] else 0.0
            matched.append({
                "city": item["city"],
                "category": best_sku["category"],
                "sku_code": best_sku["sku_code"],
                "kestrel_product": best_sku["product_name"],
                "competitor_title": item["title"],
                "retailer": item["retailer"],
                "kestrel_mrp": best_sku["mrp_inr"],
                "competitor_price": item["shelf_price"],
                "gap_inr": gap_inr,
                "gap_pct": gap_pct,
                "in_stock": item["in_stock"],
            })

    matched.sort(key=lambda x: x["gap_pct"], reverse=True)
    cities = sorted({x["city"] for x in listings})

    if city:
        display_rows = matched[:limit]
    else:
        display_rows = []
        per_city: dict[str, int] = {}
        for row in matched:
            c = row["city"]
            if per_city.get(c, 0) < 3:
                display_rows.append(row)
                per_city[c] = per_city.get(c, 0) + 1

    return {
        "cities": cities,
        "summary": {
            "total_listings_parsed": len(listings),
            "matched_records": len(matched),
        },
        "rows": display_rows,
    }
