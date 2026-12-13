from fastapi.testclient import TestClient
from app.main import app
from app.metrics import get_q1_summary, get_worst_outlets
from app.ask import answer_question

client = TestClient(app)


def test_q1_summary_numbers_are_valid():
    s = get_q1_summary()
    assert s["total_orders"] > 0
    assert 0 < s["case_fill_rate_pct"] <= 100
    assert 0 < s["each_fill_rate_pct"] <= 100
    assert s["case_fill_rate_pct"] != s["each_fill_rate_pct"]
    assert s["returns_value_inr"] > 0


def test_worst_outlets_sorted_ascending():
    rows = get_worst_outlets(limit=5)
    assert len(rows) == 5
    rates = [r["case_fill_pct"] for r in rows]
    assert rates == sorted(rates)


def test_ask_anything_returns_verified_sql():
    res = answer_question("why did fill rate drop in the West last week")
    assert "Bhiwandi" in res["answer"]
    assert res["sql"].upper().startswith("SELECT")
    assert len(res["rows"]) > 0


def test_homepage_renders():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Supply Chain Control Tower" in resp.text

