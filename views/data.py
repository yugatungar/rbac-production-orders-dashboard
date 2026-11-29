import pandas as pd
import streamlit as st

from src.access import editable_columns
from src.auth import require_login
from src.config import MAX_ROWS, ORDER_COLUMNS
from src.datasets import datasets_for_role, fetch_table, list_datasets
from src.repository import fetch_orders
from src.ui import page_heading

user = require_login()

page_heading("Data workspace", "Data tables", "Browse the tables and fields available to your role.")

try:
    allowed_tables = datasets_for_role(user["role"])
    datasets = list_datasets()
except Exception as exc:
    st.error(f"Could not load tables for your role: {exc}")
    st.stop()

datasets = datasets[datasets["TABLE_NAME"].isin(allowed_tables)]
if datasets.empty:
    if user["role"] == "ADMIN":
        st.warning("No data tables are registered yet.")
        st.caption("Register an existing Snowflake table or complete the sample-orders setup, then grant roles access.")
        st.page_link("views/admin.py", label="Open table registration", icon=":material/admin_panel_settings:")
    else:
        st.info("No tables are assigned to your role. Ask an administrator to grant table and column access.")
    st.stop()

display_names = dict(zip(datasets["TABLE_NAME"], datasets["DISPLAY_NAME"]))
table = st.selectbox("Table", list(display_names), format_func=display_names.get, key="data_table")
is_orders = table == "PRODUCTION_ORDERS"

try:
    df = fetch_orders(user) if is_orders else fetch_table(user, table)
except Exception as exc:
    st.error(f"Could not load {display_names[table]}: {exc}")
    st.stop()

visible = list(df.columns)
hidden = [c for c in ORDER_COLUMNS if c not in visible] if is_orders else []
scope_text = "all rows" if user["row_scope"] == "ALL" else "your permitted rows"
st.caption(f"{display_names[table]} · {table} · {len(df):,} rows · {len(visible)} visible columns · {scope_text}")

if df.empty and not visible:
    st.warning("Your role has no column access configured for this table.")
    st.stop()

c1, c2, c3 = st.columns(3)
c1.metric("Rows shown", f"{len(df):,}")
if is_orders and {"QTY_PLANNED", "QTY_BUILT"} <= set(visible) and df["QTY_PLANNED"].sum() > 0:
    c2.metric("Built vs planned", f"{df['QTY_BUILT'].sum() / df['QTY_PLANNED'].sum():.0%}")
c3.metric("Columns visible", f"{len(visible)}")

st.markdown("### Table preview")
search_col, status_col, count_col = st.columns([2, 1, 1])
query = search_col.text_input("Search rows", placeholder="Search visible columns", key=f"data_search_{table}")
status_values = sorted(df["STATUS"].dropna().astype(str).unique()) if "STATUS" in visible else []
status_filter = "All statuses"
if status_values:
    status_filter = status_col.selectbox("Status", ["All statuses"] + status_values, key=f"data_status_{table}")

display_df = df
if status_values and status_filter != "All statuses":
    display_df = display_df[display_df["STATUS"].astype(str) == status_filter]
if query.strip():
    matches = display_df.astype(str).apply(
        lambda column: column.str.contains(query.strip(), case=False, na=False, regex=False)
    ).any(axis=1)
    display_df = display_df[matches]
count_col.caption(f"{len(display_df):,} matching rows")
st.dataframe(display_df, hide_index=True, use_container_width=True, height=520)

if len(df) >= MAX_ROWS:
    st.caption(f"The preview is limited to the first {MAX_ROWS:,} rows. Refine your query or ask an administrator about a smaller dataset view.")

if hidden:
    st.caption("Hidden for your role: " + ", ".join(hidden))

editable = editable_columns(user["role"]) if is_orders else []
if is_orders and "ORDER_ID" in visible and editable:
    st.divider()
    st.subheader("Edit an order")
    st.caption("Changes require a reason and are protected by optimistic locking and complete audit history.")
    order_ids = df["ORDER_ID"].astype(str).tolist()
    selected = st.selectbox("Order", order_ids)
    from src.orders import OrderWriteError, get_order, impact_preview, list_order_history, update_order

    snapshot_key = f"edit_snapshot_{selected}"
    if snapshot_key not in st.session_state:
        st.session_state[snapshot_key] = get_order(selected, user)

    refresh_latest = st.button("Refresh latest order", key=f"refresh_{selected}")
    if refresh_latest:
        st.session_state[snapshot_key] = get_order(selected, user)
        st.rerun()

    order = st.session_state[snapshot_key]
    if order:
        st.caption(f"Editing snapshot version {order['ORDER_VERSION']}. Refresh before retrying if another user changes this order.")
        edit_fields = [c for c in editable if c in ORDER_COLUMNS and c != "ORDER_ID"]
        changes = {}
        with st.form(f"edit_order_{selected}"): 
            cols = st.columns(2)
            for index, column in enumerate(edit_fields):
                current = order.get(column)
                label = column.replace("_", " ").title()
                container = cols[index % 2]
                if column == "STATUS":
                    value = container.selectbox(label, ["PLANNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"],
                                                index=max(0, ["PLANNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"].index(str(current))
                                                        if str(current) in ["PLANNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"] else 0))
                elif column == "TARGET_DATE":
                    from datetime import date
                    try:
                        default_date = date.fromisoformat(str(current)[:10])
                    except ValueError:
                        default_date = date.today()
                    value = container.date_input(label, value=default_date)
                elif column in {"QTY_PLANNED", "QTY_BUILT", "DEFECT_COUNT"}:
                    value = container.number_input(label, min_value=0, step=1, value=int(current or 0))
                elif column == "REMARKS":
                    value = container.text_area(label, value="" if pd.isna(current) else str(current))
                else:
                    value = container.text_input(label, value="" if pd.isna(current) else str(current))
                changes[column] = value

            reason = st.text_area("Reason for change", placeholder="Explain what is changing and why")
            submitted = st.form_submit_button("Review and save change", type="primary")

        preview_changes = {k: v for k, v in changes.items()
                           if str(order.get(k, "")).strip()[:10] != str(v).strip()[:10]}
        if preview_changes:
            impact = impact_preview(order, preview_changes)
            st.markdown("**Change impact analysis**")
            st.warning(f"Risk: {impact['risk']}")
            for item in impact["items"]:
                st.markdown(f"- {item['summary']}")

        if submitted:
            try:
                result = update_order(selected, int(order["ORDER_VERSION"]), changes, reason, user)
                st.success(f"Order saved at version {result['version']}.")
                st.session_state.pop(snapshot_key, None)
                st.cache_data.clear()
                st.rerun()
            except OrderWriteError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Save failed: {exc}")

        with st.expander("Change history"):
            history = list_order_history(selected, user)
            if history.empty:
                st.caption("No changes have been recorded through the dashboard.")
            else:
                st.dataframe(history, hide_index=True, use_container_width=True)
    else:
        st.warning("This order is unavailable or outside your permitted rows.")
