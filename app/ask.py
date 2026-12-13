import re
from app.db import get_conn
from app.metrics import Q1_START, Q1_END, ACTIVE_OUTLET_FILTER


def answer_question(question: str) -> dict:
    q = question.strip().lower()
    if not q:
        return {"answer": "Please ask a question about fill rate, OTIF, cold chain, returns, routes, or discontinued SKUs.", "sql": "", "rows": []}

    # 1. Why did fill rate drop in a region / last week?
    if "fill" in q or "drop" in q or "short" in q:
        region_filter = ""
        region_label = "all regions"
        for reg in ["west", "north", "south", "east", "central"]:
            if reg in q:
                region_filter = f"AND UPPER(reg.region_name) LIKE '%{reg.upper()}%'"
                region_label = reg.title()
                break

        time_clause = "o.order_date BETWEEN '2026-06-24' AND '2026-06-30'" if "last week" in q else f"o.order_date BETWEEN '{Q1_START}' AND '{Q1_END}'"
        period_label = "last week of Q1 (24–30 Jun 2026)" if "last week" in q else f"FY27 Q1 ({Q1_START} to {Q1_END})"

        sql = f"""
        SELECT
            w.warehouse_name,
            COALESCE(ol.short_reason_code, 'UNSPECIFIED') AS short_reason,
            COUNT(*) AS short_lines,
            ROUND(SUM(CASE WHEN ol.qty_uom = 'CASE' THEN (ol.ordered_qty - ol.delivered_qty)
                           ELSE (ol.ordered_qty - ol.delivered_qty) / NULLIF(ol.case_pack_at_order, 0) END), 1) AS cases_short,
            ROUND(SUM(CASE WHEN ol.qty_uom = 'EACH' THEN (ol.ordered_qty - ol.delivered_qty)
                           ELSE (ol.ordered_qty - ol.delivered_qty) * COALESCE(ol.case_pack_at_order, 1) END), 0) AS eaches_short
        FROM orders o
        JOIN order_lines ol ON o.order_id = ol.order_id
        JOIN outlets out ON o.outlet_id = out.outlet_id
        JOIN regions reg ON o.region_id = reg.region_id
        JOIN warehouses w ON o.warehouse_id = w.warehouse_id
        WHERE {time_clause}
          AND o.order_status != 'CANCELLED'
          AND ol.delivered_qty < ol.ordered_qty
          AND {ACTIVE_OUTLET_FILTER}
          {region_filter}
        GROUP BY w.warehouse_name, short_reason
        ORDER BY cases_short DESC
        LIMIT 8
        """
        with get_conn() as conn:
            rows = [dict(r) for r in conn.execute(sql).fetchall()]

        top = rows[0] if rows else None
        summary = (
            f"In {region_label} during {period_label}, the biggest fill-rate loss came from "
            f"{top['warehouse_name']} due to {top['short_reason']} ({top['cases_short']} cases / {int(top['eaches_short'])} eaches short)."
            if top else f"No short deliveries found for {region_label} in {period_label}."
        )
        return {"answer": summary, "sql": sql.strip(), "rows": rows}

    # 2. OTIF by region / quarter
    if "otif" in q or "on time" in q or "on-time" in q:
        sql = f"""
        SELECT
            reg.region_name,
            COUNT(*) AS deliveries,
            SUM(CASE WHEN COALESCE(d.delay_minutes, 0) <= 0 AND COALESCE(d.returned_cases, 0) = 0 AND o.order_status = 'DELIVERED' THEN 1 ELSE 0 END) AS otif_count,
            ROUND(SUM(CASE WHEN COALESCE(d.delay_minutes, 0) <= 0 AND COALESCE(d.returned_cases, 0) = 0 AND o.order_status = 'DELIVERED' THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 2) AS otif_pct,
            ROUND(AVG(d.delay_minutes), 1) AS avg_delay_mins
        FROM deliveries d
        JOIN orders o ON d.order_id = o.order_id
        JOIN outlets out ON o.outlet_id = out.outlet_id
        JOIN regions reg ON o.region_id = reg.region_id
        WHERE o.order_date BETWEEN '{Q1_START}' AND '{Q1_END}'
          AND {ACTIVE_OUTLET_FILTER}
        GROUP BY reg.region_name
        ORDER BY otif_pct ASC
        """
        with get_conn() as conn:
            rows = [dict(r) for r in conn.execute(sql).fetchall()]
        worst = rows[0] if rows else None
        summary = (
            f"FY27 Q1 OTIF is lowest in {worst['region_name']} at {worst['otif_pct']}% (avg delay {worst['avg_delay_mins']} mins)."
            if worst else "No OTIF data found."
        )
        return {"answer": summary, "sql": sql.strip(), "rows": rows}

    # 3. Late routes (> 2 hours late on > 10% deliveries)
    if "route" in q or "late" in q or "delay" in q:
        sql = f"""
        SELECT
            rt.route_code,
            rt.route_name,
            reg.region_name,
            COUNT(*) AS total_deliveries,
            SUM(CASE WHEN d.delay_minutes > 120 THEN 1 ELSE 0 END) AS late_over_2h,
            ROUND(SUM(CASE WHEN d.delay_minutes > 120 THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 2) AS late_pct
        FROM deliveries d
        JOIN orders o ON d.order_id = o.order_id
        JOIN outlets out ON o.outlet_id = out.outlet_id
        JOIN routes rt ON d.route_id = rt.route_id
        JOIN regions reg ON rt.region_id = reg.region_id
        WHERE o.order_date BETWEEN '{Q1_START}' AND '{Q1_END}'
          AND {ACTIVE_OUTLET_FILTER}
        GROUP BY rt.route_id, rt.route_code, rt.route_name, reg.region_name
        HAVING COUNT(*) >= 5 AND (SUM(CASE WHEN d.delay_minutes > 120 THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) > 0.10
        ORDER BY late_pct DESC
        LIMIT 10
        """
        with get_conn() as conn:
            rows = [dict(r) for r in conn.execute(sql).fetchall()]
        summary = f"Found {len(rows)} routes in FY27 Q1 where >10% of deliveries were over 2 hours late."
        return {"answer": summary, "sql": sql.strip(), "rows": rows}

    # 4. Cold chain / temperature excursion
    if "temp" in q or "cold" in q or "chill" in q or "excursion" in q:
        sql = """
        SELECT
            SUBSTR(o.order_date, 1, 7) AS month,
            COUNT(*) AS chilled_deliveries,
            SUM(CASE WHEN COALESCE(d.temperature_excursion_flag, 0) = 1 THEN 1 ELSE 0 END) AS excursions,
            ROUND(SUM(CASE WHEN COALESCE(d.temperature_excursion_flag, 0) = 1 THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 2) AS excursions_per_100
        FROM deliveries d
        JOIN orders o ON d.order_id = o.order_id
        JOIN routes rt ON d.route_id = rt.route_id
        WHERE rt.is_reefer = 1
        GROUP BY month
        ORDER BY month DESC
        LIMIT 12
        """
        with get_conn() as conn:
            rows = [dict(r) for r in conn.execute(sql).fetchall()]
        summary = f"Monthly temperature excursions per 100 reefer deliveries across the last {len(rows)} months."
        return {"answer": summary, "sql": sql.strip(), "rows": rows}

    # 5. Returns / credit notes / leakage
    if "return" in q or "credit" in q or "leakage" in q or "money" in q:
        sql = f"""
        SELECT
            p.category,
            r.return_reason_code,
            COUNT(*) AS claims,
            ROUND(SUM(ABS(COALESCE(r.return_qty, 0))), 1) AS abs_units,
            ROUND(SUM(ABS(COALESCE(r.credit_note_value_inr, 0))), 2) AS return_value_inr
        FROM returns_credit_notes r
        JOIN products p ON r.product_id = p.product_id
        JOIN outlets out ON r.outlet_id = out.outlet_id
        WHERE r.return_date BETWEEN '{Q1_START}' AND '{Q1_END}'
          AND {ACTIVE_OUTLET_FILTER}
        GROUP BY p.category, r.return_reason_code
        ORDER BY return_value_inr DESC
        LIMIT 10
        """
        with get_conn() as conn:
            rows = [dict(r) for r in conn.execute(sql).fetchall()]
        top = rows[0] if rows else None
        summary = (
            f"Top return leakage in FY27 Q1 is {top['category']} ({top['return_reason_code']}) worth ₹{top['return_value_inr']:,.2f}."
            if top else "No return records found."
        )
        return {"answer": summary, "sql": sql.strip(), "rows": rows}

    # 6. Discontinued SKUs ordered after discontinuation date
    if "discontinu" in q or "sku" in q:
        sql = f"""
        SELECT
            out.outlet_code,
            out.outlet_name,
            p.sku_code,
            p.product_name,
            p.discontinued_date,
            o.order_date,
            ol.ordered_qty,
            ol.qty_uom
        FROM order_lines ol
        JOIN orders o ON ol.order_id = o.order_id
        JOIN products p ON ol.product_id = p.product_id
        JOIN outlets out ON o.outlet_id = out.outlet_id
        WHERE p.discontinued_date IS NOT NULL
          AND p.discontinued_date != ''
          AND o.order_date > p.discontinued_date
          AND {ACTIVE_OUTLET_FILTER}
        ORDER BY o.order_date DESC
        LIMIT 15
        """
        with get_conn() as conn:
            rows = [dict(r) for r in conn.execute(sql).fetchall()]
        summary = f"Found {len(rows)} recent order lines placed after the SKU's discontinuation date."
        return {"answer": summary, "sql": sql.strip(), "rows": rows}

    # Honest fallback (never hallucinate)
    return {
        "answer": (
            "I don't have a verified SQL template for that exact phrasing yet. "
            "Try asking about: (1) 'why did fill rate drop in the West last week', "
            "(2) 'OTIF by region', (3) 'which routes are late', "
            "(4) 'temperature excursions by month', (5) 'which categories drive returns', "
            "or (6) 'discontinued SKUs ordered'."
        ),
        "sql": "",
        "rows": [],
    }

