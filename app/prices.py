import os
import re
from functools import lru_cache
from pathlib import Path
from bs4 import BeautifulSoup
from app.db import get_conn

DEFAULT_SITE_DIR = "/Users/ankushmandal1407/Downloads/FDE_Assignment_Pack_Kestrel_v1.1/bazaarpulse_site"


def get_site_dir() -> Path:
    env_dir = os.getenv("BAZAARPULSE_DIR")
    if env_dir:
        return Path(env_dir)
    if Path("bazaarpulse_site").exists():
        return Path("bazaarpulse_site")
    return Path(DEFAULT_SITE_DIR)


def _normalize_tokens(text: str) -> set[str]:
    cleaned = re.sub(r"\b(combo|pack|new|offer|fresh|classic|premium)\b", " ", text.lower())
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return {t for t in cleaned.split() if len(t) > 1}


@lru_cache(maxsize=1)
def load_competitor_listings() -> list[dict]:
    """Parse product/*.html respecting robots.txt (never reading /internal/ or /admin/)."""
    site_dir = get_site_dir()
    product_dir = site_dir / "product"
    if not product_dir.exists():
        return []

    listings = []
    for html_file in sorted(product_dir.glob("*.html")):
        soup = BeautifulSoup(html_file.read_text(encoding="utf-8", errors="ignore"), "html.parser")
        h2 = soup.find("h2")
        price_el = soup.find("span", class_="price")
        if not h2 or not price_el:
            continue

        title = h2.get_text(strip=True)
        price_match = re.search(r"([\d,.]+)", price_el.get_text())
        if not price_match:
            continue
        shelf_price = float(price_match.group(1).replace(",", ""))

        muted_texts = [p.get_text(" ", strip=True) for p in soup.find_all("p", class_="muted")]
        breadcrumb = muted_texts[0] if len(muted_texts) > 0 else ""
        meta_line = muted_texts[1] if len(muted_texts) > 1 else ""
        mrp_line = muted_texts[2] if len(muted_texts) > 2 else ""

        parts = [p.strip() for p in breadcrumb.split("/")]
        city = parts[1] if len(parts) > 1 else "Unknown"
        category = parts[2] if len(parts) > 2 else "Unknown"

        ret_match = re.search(r"Retailer:\s*([^·]+)", meta_line)
        retailer = ret_match.group(1).strip() if ret_match else "Unknown"
        in_stock = "out of stock" not in mrp_line.lower()

        listings.append({
            "listing_id": html_file.stem,
            "title": title,
            "tokens": _normalize_tokens(title),
            "city": city,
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
        # Show top 3 price gaps per city so all tracked cities appear together
        display_rows = []
        per_city_count: dict[str, int] = {}
        for row in matched:
            c = row["city"]
            if per_city_count.get(c, 0) < 3:
                display_rows.append(row)
                per_city_count[c] = per_city_count.get(c, 0) + 1

                
    return {
        "cities": cities,
        "summary": {
            "total_listings_parsed": len(listings),
            "matched_records": len(matched),
        },
        "rows": display_rows,
    }

