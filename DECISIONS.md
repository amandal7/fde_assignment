# Design Decisions & Trade-offs

## 1. What I Built
- **FY27 Q1 Executive & Regional Control Tower (`/`):** Front-page Q1 summary (1 Apr – 30 Jun 2026, matching Kestrel's April–March FY) with region-level filtering for Regional Managers and worst-first ranking across regions, warehouses, and outlets.
- **Dual Fill-Rate Reconciliation:** Reports **Case Fill Rate** (`85.88%`, Ops commitment) alongside **Each Fill Rate** (`85.63%`, Modern Trade billing), normalizing mixed `CASE`/`EACH` rows via `order_lines.case_pack_at_order`.
- **Data Hygiene Layer & Audit Strip:** Excludes `100` `DELETED` (`is_deleted = 1`), `CLOSED`, and `TEST`/`MIGRATION` outlets; normalizes `900` negative `returns_credit_notes` rows (`KP-2402`) using `ABS()`; uses `order_lines.line_value_inr` instead of order headers (`KP-2301`).
- **4-City Competitor Price Gap (`app/prices.py`):** Parses `1,137` listings across all 4 cities (`Mumbai`, `Delhi NCR`, `Bengaluru`, `Chennai`) handling both pagination schemes (`city/*/page/*.html` and `city/*/index*.html`) and all three price DOM formats (`.sellingPrice`, `.amt`, and Bengaluru's `data-price-paise` attribute), while respecting `robots.txt` (`Disallow: /internal/` and `/admin/`).
- **Zero-Hallucination Ask-Anything (`app/ask.py`):** Routes plain-English operational questions to parameterized read-only SQL queries and exposes both the computed table and the exact SQL executed.

## 2. What I Deliberately Did Not Build (and Why)
- **Live `partner_api` Freight Ingestion:** The mock carrier billing API (`localhost:8088`) requires walking ~41,500 cursor-paginated records in paise with injected `429`/`503` faults and UTC-to-IST conversion. Rather than shipping a fragile runtime dependency or half-reconciled carrier numbers, I prioritized trustworthy core SQL metrics and documented the ingestion design below.
- **Open-Meteo Weather & Nager.Date Holiday APIs:** Optional external APIs add network failure modes without resolving Kestrel's core internal reporting discrepancies.
- **Free-Form LLM SQL Generation / RAG:** Tabular reconciliation fails when LLMs estimate numbers; deterministic SQL templates eliminate numeric hallucination and remove any API-key setup barrier for evaluators.

## 3. Assumptions Where Brief Was Ambiguous
- **OTIF Definition:** Defined strictly as `delay_minutes <= 0`, `returned_cases = 0`, and `order_status = 'DELIVERED'` (`26.91%` in Q1).
- **Minimum Order Threshold for Worst Outlets:** Filtered to outlets with `>= 3` Q1 orders so a single cancelled/short order does not distort rankings.
- **SKU Matching Threshold:** Required same-category match plus `>= 60%` normalized token overlap between BazaarPulse listing titles and Kestrel `brand + product_name + pack_size` to avoid cross-category false comparisons.

## 4. What I Would Do Next (With Two More Weeks)
1. **Materialized Staging Tables:** Build an idempotent ingestion job (DuckDB/SQLite) pulling `partner_api` invoices with `Retry-After` exponential backoff, paise-to-INR conversion, and IST alignment for true freight cost per delivered case.
2. **Outlet Deduplication & City Canonicalization:** Resolve ownership-transfer duplicates (`KP-2211`) and city spelling variants (`KP-2288`) via a lookup mapping table.
3. **LLM Intent Fallback + Evaluation Suite:** Add an optional local/API LLM layer strictly for mapping unseen phrasings onto whitelisted read-only SQL views, backed by a 50-question golden test suite.

## 5. What Breaks First in Production (At 100x Scale: ~82M Rows)
- **On-the-Fly SQLite Aggregations & HTML Parsing:** Scanning 50M+ `order_lines` per page load and parsing HTML in-process (`@lru_cache`) will spike p95 latency and memory. Fix: pre-aggregate daily/quarterly KPI tables via scheduled batch jobs and move operational reads to Postgres/ClickHouse with composite indexes on `(order_date, region_id, outlet_id)`.
- **Keyword Routing Coverage:** Unseen natural-language phrasings hit the fallback message until new query patterns are added.

