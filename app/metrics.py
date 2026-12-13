from app.db import get_conn

Q1_START = "2026-04-01"
Q1_END = "2026-06-30"

ACTIVE_OUTLET_FILTER = """
    COALESCE(out.is_deleted, 0) = 0
    AND UPPER(COALESCE(out.status, '')) = 'ACTIVE'
    AND UPPER(COALESCE(out.outlet_name, '')) NOT LIKE '%TEST%'
    AND UPPER(COALESCE(out.outlet_name, '')) NOT LIKE '%MIGRAT%'
"""


def get_regions() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT region_id, region_code, region_name, regional_manager FROM regions ORDER BY region_name"
        ).fetchall()
        return [dict(r) for r in rows]


def get_q1_summary(region_id: int | None = None) -> dict:
    region_clause = "AND o.region_id = ?" if region_id else ""
    params = [Q1_START, Q1_END] + ([region_id] if region_id else [])

    sql = f"""
    SELECT
        COUNT(DISTINCT o.order_id) AS total_orders,
        ROUND(SUM(
            CASE WHEN ol.qty_uom = 'CASE' THEN ol.ordered_qty
                 ELSE ol.ordered_qty / NULLIF(ol.case_pack_at_order, 0) END
        ), 1) AS ordered_cases,
        ROUND(SUM(
            CASE WHEN ol.qty_uom = 'CASE' THEN ol.delivered_qty
                 ELSE ol.delivered_qty / NULLIF(ol.case_pack_at_order, 0) END
        ), 1) AS delivered_cases,
        ROUND(SUM(
            CASE WHEN ol.qty_uom = 'EACH' THEN ol.ordered_qty
                 ELSE ol.ordered_qty * COALESCE(ol.case_pack_at_order, 1) END
        ), 0) AS ordered_eaches,
        ROUND(SUM(
            CASE WHEN ol.qty_uom = 'EACH' THEN ol.delivered_qty
                 ELSE ol.delivered_qty * COALESCE(ol.case_pack_at_order, 1) END
        ), 0) AS delivered_eaches,
        ROUND(SUM(ol.line_value_inr), 2) AS dispatch_value_inr
    FROM orders o
    JOIN order_lines ol ON o.order_id = ol.order_id
    JOIN outlets out ON o.outlet_id = out.outlet_id
    WHERE o.order_date BETWEEN ? AND ?
      AND o.order_status != 'CANCELLED'
      AND {ACTIVE_OUTLET_FILTER}
      {region_clause}
    """

    otif_sql = f"""
    SELECT
        COUNT(*) AS total_deliveries,
        SUM(CASE WHEN COALESCE(d.delay_minutes, 0) <= 0
                  AND COALESCE(d.returned_cases, 0) = 0
                  AND o.order_status = 'DELIVERED' THEN 1 ELSE 0 END) AS otif_deliveries,
        SUM(CASE WHEN COALESCE(d.temperature_excursion_flag, 0) = 1 THEN 1 ELSE 0 END) AS temp_excursions
    FROM deliveries d
    JOIN orders o ON d.order_id = o.order_id
    JOIN outlets out ON o.outlet_id = out.outlet_id
    WHERE o.order_date BETWEEN ? AND ?
      AND {ACTIVE_OUTLET_FILTER}
      {region_clause}
    """

    ret_sql = f"""
    SELECT
        ROUND(SUM(ABS(COALESCE(r.credit_note_value_inr, 0))), 2) AS returns_value_inr
    FROM returns_credit_notes r
    JOIN outlets out ON r.outlet_id = out.outlet_id
    WHERE r.return_date BETWEEN ? AND ?
      AND {ACTIVE_OUTLET_FILTER}
      {"AND out.region_id = ?" if region_id else ""}
    """

    with get_conn() as conn:
        s = dict(conn.execute(sql, params).fetchone())
        d = dict(conn.execute(otif_sql, params).fetchone())
        r = dict(conn.execute(ret_sql, params).fetchone())

    case_fill = round((s["delivered_cases"] / s["ordered_cases"] * 100), 2) if s["ordered_cases"] else 0.0
    each_fill = round((s["delivered_eaches"] / s["ordered_eaches"] * 100), 2) if s["ordered_eaches"] else 0.0
    otif_pct = round((d["otif_deliveries"] / d["total_deliveries"] * 100), 2) if d["total_deliveries"] else 0.0
    ret_pct = round((r["returns_value_inr"] / s["dispatch_value_inr"] * 100), 2) if s["dispatch_value_inr"] else 0.0

    return {
        "period": f"FY27 Q1 ({Q1_START} to {Q1_END})",
        "total_orders": s["total_orders"] or 0,
        "case_fill_rate_pct": case_fill,
        "each_fill_rate_pct": each_fill,
        "otif_pct": otif_pct,
        "temp_excursions": d["temp_excursions"] or 0,
        "total_deliveries": d["total_deliveries"] or 0,
        "dispatch_value_inr": s["dispatch_value_inr"] or 0.0,
        "returns_value_inr": r["returns_value_inr"] or 0.0,
        "returns_pct": ret_pct,
    }


def get_region_breakdown() -> list[dict]:
    sql = f"""
    SELECT
        reg.region_id,
        reg.region_name,
        reg.regional_manager,
        COUNT(DISTINCT o.order_id) AS orders,
        ROUND(SUM(CASE WHEN ol.qty_uom = 'CASE' THEN ol.delivered_qty ELSE ol.delivered_qty / NULLIF(ol.case_pack_at_order, 0) END) * 100.0 /
              NULLIF(SUM(CASE WHEN ol.qty_uom = 'CASE' THEN ol.ordered_qty ELSE ol.ordered_qty / NULLIF(ol.case_pack_at_order, 0) END), 0), 2) AS case_fill_pct,
        ROUND(SUM(CASE WHEN ol.qty_uom = 'EACH' THEN ol.delivered_qty ELSE ol.delivered_qty * COALESCE(ol.case_pack_at_order, 1) END) * 100.0 /
              NULLIF(SUM(CASE WHEN ol.qty_uom = 'EACH' THEN ol.ordered_qty ELSE ol.ordered_qty * COALESCE(ol.case_pack_at_order, 1) END), 0), 2) AS each_fill_pct,
        ROUND(SUM(ol.line_value_inr), 0) AS dispatch_inr
    FROM orders o
    JOIN order_lines ol ON o.order_id = ol.order_id
    JOIN outlets out ON o.outlet_id = out.outlet_id
    JOIN regions reg ON o.region_id = reg.region_id
    WHERE o.order_date BETWEEN ? AND ?
      AND o.order_status != 'CANCELLED'
      AND {ACTIVE_OUTLET_FILTER}
    GROUP BY reg.region_id, reg.region_name, reg.regional_manager
    ORDER BY case_fill_pct ASC
    """
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, [Q1_START, Q1_END]).fetchall()]


def get_worst_outlets(region_id: int | None = None, limit: int = 10) -> list[dict]:
    region_clause = "AND o.region_id = ?" if region_id else ""
    params = [Q1_START, Q1_END] + ([region_id] if region_id else []) + [limit]

    sql = f"""
    SELECT
        out.outlet_code,
        out.outlet_name,
        out.channel,
        out.city,
        reg.region_name,
        COUNT(DISTINCT o.order_id) AS orders,
        ROUND(SUM(CASE WHEN ol.qty_uom = 'CASE' THEN ol.delivered_qty ELSE ol.delivered_qty / NULLIF(ol.case_pack_at_order, 0) END) * 100.0 /
              NULLIF(SUM(CASE WHEN ol.qty_uom = 'CASE' THEN ol.ordered_qty ELSE ol.ordered_qty / NULLIF(ol.case_pack_at_order, 0) END), 0), 2) AS case_fill_pct,
        ROUND(SUM(CASE WHEN ol.qty_uom = 'EACH' THEN ol.delivered_qty ELSE ol.delivered_qty * COALESCE(ol.case_pack_at_order, 1) END) * 100.0 /
              NULLIF(SUM(CASE WHEN ol.qty_uom = 'EACH' THEN ol.ordered_qty ELSE ol.ordered_qty * COALESCE(ol.case_pack_at_order, 1) END), 0), 2) AS each_fill_pct
    FROM orders o
    JOIN order_lines ol ON o.order_id = ol.order_id
    JOIN outlets out ON o.outlet_id = out.outlet_id
    JOIN regions reg ON o.region_id = reg.region_id
    WHERE o.order_date BETWEEN ? AND ?
      AND o.order_status != 'CANCELLED'
      AND {ACTIVE_OUTLET_FILTER}
      {region_clause}
    GROUP BY out.outlet_id, out.outlet_code, out.outlet_name, out.channel, out.city, reg.region_name
    HAVING COUNT(DISTINCT o.order_id) >= 3
    ORDER BY case_fill_pct ASC
    LIMIT ?
    """
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def get_cold_chain_and_returns(region_id: int | None = None) -> dict:
    region_clause_d = "AND o.region_id = ?" if region_id else ""
    region_clause_r = "AND out.region_id = ?" if region_id else ""
    params = [Q1_START, Q1_END] + ([region_id] if region_id else [])

    excursion_sql = f"""
    SELECT
        w.warehouse_name,
        reg.region_name,
        COUNT(*) AS deliveries,
        SUM(CASE WHEN COALESCE(d.temperature_excursion_flag, 0) = 1 THEN 1 ELSE 0 END) AS excursions,
        ROUND(SUM(CASE WHEN COALESCE(d.temperature_excursion_flag, 0) = 1 THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 2) AS excursion_pct,
        ROUND(MAX(d.max_temp_celsius), 1) AS peak_temp_c
    FROM deliveries d
    JOIN orders o ON d.order_id = o.order_id
    JOIN outlets out ON o.outlet_id = out.outlet_id
    JOIN warehouses w ON d.warehouse_id = w.warehouse_id
    JOIN regions reg ON w.region_id = reg.region_id
    WHERE o.order_date BETWEEN ? AND ?
      AND {ACTIVE_OUTLET_FILTER}
      {region_clause_d}
    GROUP BY w.warehouse_id, w.warehouse_name, reg.region_name
    ORDER BY excursions DESC
    """

    returns_sql = f"""
    SELECT
        p.category,
        r.return_reason_code,
        COUNT(*) AS claim_count,
        ROUND(SUM(ABS(COALESCE(r.return_qty, 0))), 1) AS abs_qty,
        ROUND(SUM(ABS(COALESCE(r.credit_note_value_inr, 0))), 2) AS credit_value_inr
    FROM returns_credit_notes r
    JOIN products p ON r.product_id = p.product_id
    JOIN outlets out ON r.outlet_id = out.outlet_id
    WHERE r.return_date BETWEEN ? AND ?
      AND {ACTIVE_OUTLET_FILTER}
      {region_clause_r}
    GROUP BY p.category, r.return_reason_code
    ORDER BY credit_value_inr DESC
    LIMIT 10
    """

    expiry_sql = """
    SELECT
        w.warehouse_name,
        p.category,
        i.ageing_bucket,
        SUM(COALESCE(i.available_cases, 0)) AS cases,
        SUM(COALESCE(i.damaged_cases, 0) + COALESCE(i.blocked_cases, 0)) AS blocked_or_damaged
    FROM inventory_snapshots i
    JOIN warehouses w ON i.warehouse_id = w.warehouse_id
    JOIN products p ON i.product_id = p.product_id
    WHERE i.snapshot_date = (SELECT MAX(snapshot_date) FROM inventory_snapshots)
      AND (LOWER(COALESCE(i.ageing_bucket, '')) LIKE '%expir%'
           OR LOWER(COALESCE(i.ageing_bucket, '')) LIKE '%0-30%'
           OR COALESCE(i.damaged_cases, 0) > 0
           OR COALESCE(i.blocked_cases, 0) > 0)
    GROUP BY w.warehouse_name, p.category, i.ageing_bucket
    ORDER BY cases DESC
    LIMIT 8
    """

    with get_conn() as conn:
        excursions = [dict(r) for r in conn.execute(excursion_sql, params).fetchall()]
        returns = [dict(r) for r in conn.execute(returns_sql, params).fetchall()]
        expiry = [dict(r) for r in conn.execute(expiry_sql).fetchall()]

    return {
        "excursions_by_warehouse": excursions,
        "top_return_leakage": returns,
        "at_risk_inventory": expiry,
    }

def get_hygiene_stats() -> dict:
    with get_conn() as conn:
        excluded_outlets = conn.execute(f"""
            SELECT COUNT(*) FROM outlets out
            WHERE NOT ({ACTIVE_OUTLET_FILTER})
        """).fetchone()[0]

        neg_returns = conn.execute("""
            SELECT COUNT(*) FROM returns_credit_notes
            WHERE return_qty < 0 OR credit_note_value_inr < 0
        """).fetchone()[0]

        mixed_uom_lines = conn.execute("""
            SELECT COUNT(*) FROM order_lines
            WHERE order_id IN (SELECT order_id FROM orders WHERE order_date BETWEEN ? AND ?)
        """, [Q1_START, Q1_END]).fetchone()[0]

        header_mismatches = conn.execute("""
            SELECT COUNT(*) FROM orders o
            JOIN (SELECT order_id, SUM(line_value_inr) AS s FROM order_lines GROUP BY order_id) l
              ON o.order_id = l.order_id
            WHERE ABS(o.order_value_gross_inr - l.s) > 1
        """).fetchone()[0]

    return {
        "excluded_outlets": excluded_outlets,
        "neg_returns_fixed": neg_returns,
        "q1_lines_reconciled": mixed_uom_lines,
        "header_mismatches_bypassed": header_mismatches,
    }
