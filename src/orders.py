import json
import uuid
from datetime import date

import pandas as pd

from src.access import editable_columns, viewable_columns
from src.db import run_query, run_transaction

ORDER_ID = "ORDER_ID"
VERSION = "ORDER_VERSION"
EDITABLE_FIELDS = {
    "ENGINE_MODEL", "PLANT", "STATUS", "QTY_PLANNED", "QTY_BUILT",
    "DEFECT_COUNT", "TARGET_DATE", "OWNER", "REMARKS",
}
STATUSES = ("PLANNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED")


class OrderWriteError(ValueError):
    pass


def _identifier(value: str) -> str:
    if value not in EDITABLE_FIELDS:
        raise OrderWriteError(f"{value} cannot be edited in the dashboard.")
    return value


def get_order(order_id: str, user: dict) -> dict | None:
    columns = viewable_columns(user["role"])
    if VERSION not in columns:
        columns = columns + [VERSION]
    select = ", ".join(f'"{c}"' for c in columns)
    sql = f"SELECT {select} FROM PRODUCTION_ORDERS WHERE \"ORDER_ID\" = %(id)s"
    params = {"id": order_id}
    if user.get("row_scope") != "ALL":
        sql += ' AND "OWNER" = %(owner)s'
        params["owner"] = user["username"]
    df = run_query(sql, params)
    if df.empty:
        return None
    row = df.iloc[0].to_dict()
    row[VERSION] = int(row.get(VERSION, 0))
    return row


def list_order_history(order_id: str, user: dict) -> pd.DataFrame:
    if get_order(order_id, user) is None:
        return pd.DataFrame()
    return run_query(
        "SELECT CHANGED_AT, CHANGED_BY, COLUMN_NAME, OLD_VALUE, NEW_VALUE, REASON "
        "FROM ORDER_CHANGE_HISTORY WHERE ORDER_ID = %(id)s ORDER BY CHANGED_AT DESC, CHANGE_ID DESC",
        {"id": order_id},
    )


def normalize_changes(changes: dict, current: dict, user: dict) -> dict:
    allowed = set(editable_columns(user["role"])) & EDITABLE_FIELDS
    normalized = {}
    for raw_name, raw_value in changes.items():
        name = _identifier(raw_name)
        if name not in allowed:
            raise OrderWriteError(f"Your role cannot edit {name.replace('_', ' ').lower()}.")
        if raw_value is None or str(raw_value).strip() == "" and name != "REMARKS":
            raise OrderWriteError(f"{name.replace('_', ' ').lower()} is required.")
        if name == "STATUS":
            value = str(raw_value).strip().upper()
            if value not in STATUSES:
                raise OrderWriteError(f"Status must be one of: {', '.join(STATUSES)}.")
        elif name in {"QTY_PLANNED", "QTY_BUILT", "DEFECT_COUNT"}:
            try:
                value = int(raw_value)
            except (TypeError, ValueError) as exc:
                raise OrderWriteError(f"{name.replace('_', ' ').lower()} must be a whole number.") from exc
            if value < 0:
                raise OrderWriteError(f"{name.replace('_', ' ').lower()} cannot be negative.")
            if name in {"QTY_BUILT", "DEFECT_COUNT"} and "QTY_PLANNED" in changes:
                planned = normalized.get("QTY_PLANNED", current.get("QTY_PLANNED"))
                if planned is not None and value > int(planned) and name == "QTY_BUILT":
                    raise OrderWriteError("Built quantity cannot exceed planned quantity.")
        elif name == "TARGET_DATE":
            try:
                value = date.fromisoformat(str(raw_value)[:10])
            except ValueError as exc:
                raise OrderWriteError("Target date must be a valid YYYY-MM-DD date.") from exc
        else:
            value = str(raw_value).strip()
        old_text = str(current.get(name, "") or "")
        if name == "TARGET_DATE":
            old_text = old_text[:10]
            new_text = str(value)[:10]
        else:
            new_text = str(value)
        if old_text.strip() != new_text.strip():
            normalized[name] = value
    return normalized


def impact_preview(order: dict, changes: dict) -> dict:
    impact = []
    risk_score = 0
    if "TARGET_DATE" in changes:
        old = str(order.get("TARGET_DATE", ""))[:10]
        impact.append({"field": "TARGET_DATE", "summary": f"Target date changes from {old or 'not set'} to {str(changes['TARGET_DATE'])[:10]}."})
        try:
            delta = (date.fromisoformat(str(changes["TARGET_DATE"])) - date.fromisoformat(old)).days
            if abs(delta) >= 14:
                risk_score += 2
                impact.append({"field": "TARGET_DATE", "summary": f"Schedule moves by {delta:+d} days; delivery planning may need review."})
        except ValueError:
            pass
    if "PLANT" in changes:
        risk_score += 2
        impact.append({"field": "PLANT", "summary": f"Production moves from {order.get('PLANT') or 'not set'} to {changes['PLANT']}; capacity must be checked at the new plant."})
    if "ENGINE_MODEL" in changes:
        risk_score += 1
        impact.append({"field": "ENGINE_MODEL", "summary": "Engine model changes; engineering compatibility and tooling should be confirmed."})
    if "QTY_PLANNED" in changes:
        old = float(order.get("QTY_PLANNED") or 0)
        new = float(changes["QTY_PLANNED"])
        change = new - old
        impact.append({"field": "QTY_PLANNED", "summary": f"Planned quantity changes by {change:+,.0f} units."})
        if old:
            if abs(change / old) >= 0.10:
                risk_score += 2
        elif new:
            risk_score += 1
    if "QTY_BUILT" in changes or "STATUS" in changes:
        impact.append({"field": "PROGRESS", "summary": "Progress status and actual production are changing together; completion reporting will be affected."})
    return {
        "risk": "HIGH" if risk_score >= 4 else "MEDIUM" if risk_score >= 2 else "LOW",
        "risk_score": risk_score,
        "items": impact or [{"field": "OTHER", "summary": "No schedule, capacity, model, or quantity impact detected."}],
    }


def update_order(order_id: str, expected_version: int, changes: dict, reason: str, user: dict) -> dict:
    reason = reason.strip()
    if len(reason) < 10:
        raise OrderWriteError("Provide a specific reason of at least 10 characters.")
    current = get_order(order_id, user)
    if current is None:
        raise OrderWriteError("The order is unavailable or outside your permitted rows.")
    if int(current.get(VERSION, 0)) != int(expected_version):
        raise OrderWriteError("This order changed after you opened it. Refresh before saving.")
    normalized = normalize_changes(changes, current, user)
    if not normalized:
        raise OrderWriteError("No changes were made.")

    assignments = []
    params = {"id": order_id, "version": expected_version}
    for index, (name, value) in enumerate(normalized.items(), start=1):
        key = f"v{index}"
        assignments.append(f'"{name}" = %({key})s')
        params[key] = value
    statements = [
        (f"UPDATE PRODUCTION_ORDERS SET {', '.join(assignments)}, UPDATED_AT = CURRENT_TIMESTAMP(), "
         f"ORDER_VERSION = ORDER_VERSION + 1 WHERE ORDER_ID = %(id)s AND ORDER_VERSION = %(version)s",
         params)
    ]
    impact = impact_preview(current, normalized)
    request_id = str(uuid.uuid4())
    statements.append((
        "INSERT INTO ORDER_CHANGE_REQUESTS "
        "(REQUEST_ID, ORDER_ID, ORDER_VERSION, REQUESTED_BY, REQUESTED_ROLE, STATUS, REASON, IMPACT_JSON) "
        "VALUES (%(request)s, %(id)s, %(new_version)s, %(by)s, %(role)s, 'APPLIED', %(reason)s, %(impact)s)",
        {"request": request_id, "id": order_id, "new_version": expected_version + 1,
         "by": user["username"], "role": user["role"], "reason": reason,
         "impact": json.dumps(impact)}
    ))
    for index, (name, value) in enumerate(normalized.items(), start=1):
        key_old, key_new = f"old{index}", f"new{index}"
        statements.append((
            "INSERT INTO ORDER_CHANGE_HISTORY "
            "(ORDER_ID, COLUMN_NAME, OLD_VALUE, NEW_VALUE, OLD_VERSION, NEW_VERSION, CHANGED_BY, CHANGED_ROLE, REASON) "
            "VALUES (%(id)s, %(column)s, %({0})s, %({1})s, %(old_version)s, %(new_version)s, %(by)s, %(role)s, %(reason)s)".format(key_old, key_new),
            {"id": order_id, "column": name, key_old: str(current.get(name, "") or "")[:400],
             key_new: str(value)[:400], "old_version": expected_version, "new_version": expected_version + 1,
             "by": user["username"], "role": user["role"], "reason": reason}
        ))
        statements.append((
            "INSERT INTO ORDER_CHANGE_REQUEST_FIELDS (REQUEST_ID, COLUMN_NAME, OLD_VALUE, NEW_VALUE) "
            "VALUES (%(request)s, %(column)s, %({0})s, %({1})s)".format(key_old, key_new),
            {"request": request_id, "column": name, key_old: str(current.get(name, "") or "")[:400], key_new: str(value)[:400]}
        ))

    try:
        affected = run_transaction(statements)
    except RuntimeError as exc:
        if str(exc) == "STALE_ORDER_VERSION":
            raise OrderWriteError("This order changed after you opened it. Refresh before saving.") from exc
        raise
    if affected != 1:
        raise OrderWriteError("This order changed after you opened it. Refresh before saving.")
    return {"order_id": order_id, "version": expected_version + 1, "impact": impact}
