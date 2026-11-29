"""Extracts question intent without choosing columns or writing SQL."""
from src.agent.planner import clean_text, parse_json
from src.agent.schema import schema_for_prompt

MAX_INTENT_ATTEMPTS = 2
TIME_GRAINS = {"day", "week", "month", "quarter", "year"}

SYSTEM = """You are the Intent Agent for a company data assistant.
Restate what the user wants as a small JSON object. Do not write SQL and do not invent table or column names.
Use the user's own business terms for measures, dimensions, and filters. Treat the available schema as context,
not permission to expose hidden fields. If the request has a material ambiguity, ask a short question with 2 to 4
complete answer options. Do not ask merely because a column uses a different name; the Query Plan Agent will map it.

Return exactly one JSON object with this shape:
{"summary":"short intent","measures":["requested measure"],"dimensions":["requested grouping"],
 "filters":["requested restriction"],"time_grain":"day|week|month|quarter|year or null",
 "time_range":"requested period or null","comparison":true,
 "nested_ranking":{"primary_dimension":"first ranking level","secondary_dimension":"ranking within the first","measure":"ranked measure","primary_order":"desc or asc","secondary_order":"desc or asc"} or null,
 "clarification":null}

When a request ranks a group and then asks for a second ranking within that winning group, set
nested_ranking. Record both dimensions, the measure, and each ranking direction. For independent
comparisons of two dimensions, leave nested_ranking null.

For ambiguity, set clarification to {"question":"...","options":["...","..."]}.
For a request that the visible schema clearly cannot answer, you may return {"cannot":"short reason"}.
"""


def _text_list(value, field: str, limit: int = 8) -> list[str] | None:
    if not isinstance(value, list) or len(value) > limit:
        return None
    if not all(isinstance(item, str) and item.strip() for item in value):
        return None
    return [clean_text(item, 120) for item in value]


def _clarification(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    question = clean_text(value.get("question", ""), 200)
    raw_options = value.get("options")
    if not isinstance(raw_options, list):
        return None
    options = [clean_text(option, 120) for option in raw_options if isinstance(option, str) and option.strip()]
    if question and 2 <= len(options) <= 4:
        return {"status": "ask", "question": question, "options": options}
    return None


def _validate_intent(obj: dict) -> tuple[dict | None, list[str]]:
    if "cannot" in obj:
        return {"status": "cannot", "reason": clean_text(obj["cannot"], 200)}, []
    if "ask" in obj:
        ask = _clarification(obj["ask"])
        if ask:
            return ask, []
        return None, ["An ask reply needs a question and 2 to 4 options."]

    summary = obj.get("summary")
    measures = _text_list(obj.get("measures"), "measures")
    dimensions = _text_list(obj.get("dimensions"), "dimensions")
    filters = _text_list(obj.get("filters"), "filters")
    grain = obj.get("time_grain")
    time_range = obj.get("time_range")
    comparison = obj.get("comparison")
    nested = obj.get("nested_ranking")
    errors = []
    if not isinstance(summary, str) or not summary.strip():
        errors.append("summary must be a short string.")
    if measures is None:
        errors.append("measures must be a list of requested measures.")
    if dimensions is None:
        errors.append("dimensions must be a list of requested groupings.")
    if filters is None:
        errors.append("filters must be a list of requested restrictions.")
    if grain is not None and (not isinstance(grain, str) or grain.lower() not in TIME_GRAINS):
        errors.append("time_grain must be day, week, month, quarter, year, or null.")
    if time_range is not None and not isinstance(time_range, str):
        errors.append("time_range must be a string or null.")
    if not isinstance(comparison, bool):
        errors.append("comparison must be true or false.")
    if nested is not None:
        nested_keys = {"primary_dimension", "secondary_dimension", "measure"}
        order_keys = {"primary_order", "secondary_order"}
        if (not isinstance(nested, dict) or not nested_keys <= set(nested)
                or set(nested) - nested_keys - order_keys
                or not all(isinstance(nested.get(key), str) and nested[key].strip() for key in nested_keys)):
            errors.append("nested_ranking must name primary_dimension, secondary_dimension, and measure, or be null.")
        else:
            if any(nested.get(key, "desc") not in {"asc", "desc"} for key in order_keys):
                errors.append("nested_ranking orders must be asc or desc.")
            else:
                nested = {key: clean_text(nested[key], 120) for key in nested_keys}
                nested.update({key: nested.get(key, "desc") for key in order_keys})

    clarification = obj.get("clarification")
    if clarification:
        ask = _clarification(clarification)
        if ask:
            return ask, []
        errors.append("clarification needs a question and 2 to 4 options.")
    if errors:
        return None, errors

    return {
        "summary": clean_text(summary, 300),
        "measures": measures,
        "dimensions": dimensions,
        "filters": filters,
        "time_grain": grain.lower() if grain else None,
        "time_range": clean_text(time_range, 120) if time_range else None,
        "comparison": comparison,
        "nested_ranking": nested,
    }, []


def extract_intent(provider, question: str, schema: dict) -> dict:
    system = SYSTEM + "\nAvailable data:\n" + schema_for_prompt(schema)
    messages = [{"role": "user", "content": "Question: " + question}]
    errors = []
    for attempt in range(1, MAX_INTENT_ATTEMPTS + 1):
        reply = provider.complete(system, messages, json_mode=True)
        try:
            obj = parse_json(reply)
        except ValueError:
            obj = None
            errors = ["Reply with exactly one JSON object matching the requested shape."]
        if obj is not None:
            result, errors = _validate_intent(obj)
            if result:
                if result.get("status") in {"ask", "cannot"}:
                    result["attempts"] = attempt
                    return result
                return {"status": "ok", "intent": result, "attempts": attempt}
        if attempt < MAX_INTENT_ATTEMPTS:
            messages.extend([
                {"role": "assistant", "content": str(reply)[:2000]},
                {"role": "user", "content": "Your intent JSON was invalid: " + " ".join(errors)
                 + " Return a corrected JSON object only."},
            ])
    return {
        "status": "error",
        "message": "I could not interpret that question clearly. Please rephrase it.",
        "attempts": MAX_INTENT_ATTEMPTS,
        "errors": errors,
    }