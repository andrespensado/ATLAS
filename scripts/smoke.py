"""Prueba manual reproducible con el proveedor LLM configurado en la API."""

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


CASES = Path(__file__).resolve().parent.parent / "evaluation" / "mvp0_cases.json"


def check_case(case: dict, answer: dict) -> tuple[bool, str]:
    status = answer.get("status")
    if status != case["expected_status"]:
        return False, f"estado={status!r}; esperado={case['expected_status']!r}"
    if status == "clarify":
        return (bool(answer.get("message")) and answer.get("sql") is None,
                "aclaración recibida" if answer.get("message") else "aclaración sin mensaje")
    rows = answer.get("rows")
    if not isinstance(rows, list) or len(rows) != 1 or len(rows[0]) != 1:
        return False, "se esperaba una única celda de resultado"
    value = next(iter(rows[0].values()))
    try:
        actual = Decimal(str(value))
        expected = Decimal(case["expected_value"])
    except (InvalidOperation, TypeError):
        return False, f"valor no numérico: {value!r}"
    return actual == expected, f"valor={actual}; esperado={expected}"


def run(base_url: str, timeout: int) -> int:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    passed = 0
    for case in cases:
        payload = json.dumps({"question": case["question"]}, ensure_ascii=False).encode("utf-8")
        request = Request(base_url.rstrip("/") + "/questions", data=payload,
                          headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
        try:
            with urlopen(request, timeout=timeout) as response:
                answer = json.load(response)
            okay, detail = check_case(case, answer)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            okay, detail = False, f"error de API: {type(exc).__name__}"
        print(f"{'OK' if okay else 'FALLO'} {case['id']} [{case['category']}]: {detail}")
        passed += int(okay)
    print(f"Resultado: {passed}/{len(cases)} casos correctos")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()
    sys.exit(run(args.base_url, args.timeout))
