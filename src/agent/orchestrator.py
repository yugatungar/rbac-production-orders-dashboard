"""Coordinates intent, query planning, deterministic execution, and guarded SQL fallback."""
import pandas as pd

from src.agent.agent import _fail, _log, _year_question
from src.agent.compiler import MAX_GROUPS, compile_spec, distinct_values
from src.agent.intent import extract_intent
from src.agent.llm import MAX_QUESTION_CHARS, LLMError, check_rate
from src.agent.planner import plan
from src.agent.presenter import normalize
from src.agent.schema import build_schema
from src.db import run_query


def _sql_fallback(user: dict, question: str, provider, schema: dict, attempts: int) -> dict:
    from src.agent.sql_agents import _run

    result = _run(user, question, provider, schema)
    result["attempts"] = int(result.get("attempts", 0)) + attempts
    return result


def answer_multi(user: dict, question: str, provider, schema: dict | None = None) -> dict:
    """Use Intent and Query Plan LLMs, with guarded SQL only as a bounded fallback."""
    q = " ".join((question or "").split())
    if not q:
        return _fail("Type a question first.")
    if len(q) > MAX_QUESTION_CHARS:
        result = _fail(f"Please keep the question under {MAX_QUESTION_CHARS} characters.")
        _log(user, q, result)
        return result

    try:
        check_rate(user["username"])
        schema = schema or build_schema(user)
        if not schema:
            result = _fail("No tables are available to your role.")
        else:
            intent_result = extract_intent(provider, q, schema)
            attempts = int(intent_result.get("attempts", 0))
            if intent_result["status"] == "ask":
                result = intent_result
            elif intent_result["status"] == "cannot":
                result = intent_result
            elif intent_result["status"] != "ok":
                result = _sql_fallback(user, q, provider, schema, attempts)
            else:
                distinct = lambda table, column: distinct_values(user, table, column, schema)
                plan_result = plan(provider, q, schema, distinct, intent=intent_result["intent"])
                attempts += int(plan_result.get("attempts", 0))
                if plan_result["status"] == "error":
                    if intent_result["intent"].get("nested_ranking"):
                        result = _fail(
                            "I understood this as a ranking within a winning group, but could not map both levels safely. Please rephrase the groups or measure."
                        )
                        result["attempts"] = attempts
                    else:
                        result = _sql_fallback(user, q, provider, schema, attempts)
                elif plan_result["status"] != "ok":
                    result = {**plan_result, "attempts": attempts}
                else:
                    clarification = _year_question(user, q, plan_result["spec"], schema)
                    if clarification:
                        result = {"status": "ask", **clarification, "attempts": attempts}
                    else:
                        sql, params, info = compile_spec(user, plan_result["spec"], schema)
                        data = run_query(sql, params)
                        for measure in info["measures"]:
                            data[measure] = pd.to_numeric(data[measure], errors="coerce")
                        if plan_result["spec"].get("ratio") and len(info["measures"]) == 2:
                            numerator, denominator = info["measures"]
                            data["RATE_PCT"] = data[numerator] / data[denominator].where(data[denominator] != 0) * 100
                            info = {**info, "raw": [numerator, denominator], "measures": ["RATE_PCT"]}
                        top = plan_result["spec"].get("top")
                        if top and info["measures"]:
                            data = data.sort_values(
                                info["measures"][0], ascending=(top["order"] == "asc"), na_position="last"
                            ).head(top["n"]).reset_index(drop=True)
                        request = plan_result["spec"]
                        requested_columns = []
                        requested_columns.extend(request.get("group_by") or [])
                        if request.get("chart") != "Table" and request.get("x"):
                            requested_columns.append(request["x"])
                        for item in request.get("measures") or []:
                            if item.get("column"):
                                requested_columns.append(item["column"])
                        requested_columns.extend(item["column"] for item in request.get("filters") or [])
                        requested_columns.extend(item["column"] for item in request.get("date_filters") or [])
                        requested_columns = list(dict.fromkeys(requested_columns))
                        result = {
                            "status": "ok",
                            "attempts": attempts,
                            "df": normalize(data),
                            "sql": sql,
                            "notes": plan_result.get("notes", []),
                            "receipt": {
                                "tables": [request["table"]],
                                "columns_used": requested_columns,
                                "columns_allowed": len(schema[request["table"]]["columns"]),
                                "row_filter": user.get("row_scope") != "ALL",
                                "limit_added": True,
                                "row_cap": MAX_GROUPS,
                                "fixes": [],
                                "rejected": [],
                            },
                            "spec": {"mode": "structured", "request": request},
                            "info": info,
                        }
    except LLMError as exc:
        result = _fail(str(exc), detail=str(exc))
    except Exception as exc:
        result = _fail(
            "Something went wrong while answering. Please try again.",
            detail=f"{type(exc).__name__}: {exc}",
        )
    _log(user, q, result)
    return result