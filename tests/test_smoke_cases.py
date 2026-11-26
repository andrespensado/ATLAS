import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from scripts.smoke import check_case


def test_smoke_cases_are_well_formed():
    path = Path(__file__).resolve().parent.parent / "evaluation" / "mvp0_cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    assert len(cases) == 12
    assert len({case["id"] for case in cases}) == len(cases)
    assert {case["expected_status"] for case in cases} == {"ok", "clarify"}
    assert all(case["question"] and case["category"] for case in cases)
    assert all(case.get("gold_sql") for case in cases if case["expected_status"] == "ok")


def test_smoke_compare_scalar_and_clarification():
    case = {"expected_status": "ok", "expected_value": "240.00"}
    assert check_case(case, {"status": "ok", "rows": [{"sum_1": "240.0"}]})[0]
    assert not check_case(case, {"status": "ok", "rows": [{"sum_1": "170.0"}]})[0]
    assert check_case({"expected_status": "clarify"},
                      {"status": "clarify", "message": "¿Qué criterio?", "sql": None})[0]


def test_gold_answers_match_demo_database(pg_engine):
    path = Path(__file__).resolve().parent.parent / "evaluation" / "mvp0_cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    with pg_engine.connect() as connection:
        for case in cases:
            if case["expected_status"] != "ok":
                continue
            actual = connection.execute(text(case["gold_sql"])).scalar_one()
            assert Decimal(str(actual)) == Decimal(case["expected_value"]), case["id"]
