"""Evaluate real-model intent and planning against a small safe question set.

Run explicitly with the configured provider. This makes model calls but never executes SQL.
"""
from src.agent.intent import extract_intent
from src.agent.llm import get_provider
from src.agent.planner import plan
from src.agent.schema import build_schema


CASES = [
    {
        "name": "multi-measure plant comparison",
        "question": "Compare total quantity planned and quantity built by plant.",
        "expected": {
            "chart": "Bar", "x": "PLANT",
            "measures": {"QTY_PLANNED", "QTY_BUILT"},
        },
    },
    {
        "name": "monthly planned and built trend",
        "question": "Show a month-wise trend of quantity planned and quantity built.",
        "expected": {
            "chart": "Line", "x": "TARGET_DATE", "bucket": "Month",
            "measures": {"QTY_PLANNED", "QTY_BUILT"},
        },
    },
    {
        "name": "dependent plant then engine ranking",
        "question": "Which plant has the highest defect count, and which engine model has the highest defect count in that plant?",
        "expected": {
            "nested_rank": {"primary": "PLANT", "secondary": "ENGINE_MODEL"},
            "measure": "DEFECT_COUNT",
        },
    },
]


def _check(actual: dict, expected: dict) -> list[str]:
    problems = []
    for key in ("chart", "x", "bucket"):
        if key in expected and actual.get(key) != expected[key]:
            problems.append(f"{key}: expected {expected[key]}, got {actual.get(key)}")
    if "measures" in expected:
        got = {item.get("column") for item in actual.get("measures", [])}
        if got != expected["measures"]:
            problems.append(f"measures: expected {sorted(expected['measures'])}, got {sorted(map(str, got))}")
    if "nested_rank" in expected:
        rank = actual.get("nested_rank") or {}
        for key, value in expected["nested_rank"].items():
            if rank.get(key) != value:
                problems.append(f"nested_rank.{key}: expected {value}, got {rank.get(key)}")
        measures = actual.get("measures", [])
        if len(measures) != 1 or measures[0].get("column") != expected["measure"]:
            problems.append(f"measure: expected {expected['measure']}, got {measures}")
    return problems


def main() -> int:
    user = {"username": "agent_evaluation", "role": "ADMIN", "row_scope": "ALL"}
    schema = build_schema(user)
    if not schema:
        print("No role-visible tables are available; evaluation skipped.")
        return 2
    provider = get_provider()
    passed = 0
    total = len(CASES)

    for case in CASES:
        intent_result = extract_intent(provider, case["question"], schema)
        if intent_result["status"] != "ok":
            print(f"FAIL {case['name']}: intent returned {intent_result['status']}: "
                  f"{intent_result.get('question') or intent_result.get('reason') or intent_result.get('message')}")
            continue

        intent = intent_result["intent"]
        plan_result = plan(provider, case["question"], schema, lambda _table, _column: [], intent=intent)
        if plan_result["status"] != "ok":
            print(f"FAIL {case['name']}: plan returned {plan_result['status']}: "
                  f"{plan_result.get('question') or plan_result.get('reason') or plan_result.get('errors')}")
            continue

        problems = _check(plan_result["spec"], case["expected"])
        if problems:
            print(f"FAIL {case['name']}: " + "; ".join(problems))
        else:
            passed += 1
            print(f"PASS {case['name']}")

    print(f"\nModel evaluation: {passed}/{total} passed. No SQL was executed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())