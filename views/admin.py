import pandas as pd
import streamlit as st

from src import adminstore as store
from src.agent.schema import column_kinds
from src.auth import require_login
from src.config import load_settings

user = require_login()
settings = load_settings()
if user["role"] != store.ADMIN_ROLE:
    st.error("Only administrators can open this page.")
    st.stop()

st.header("Admin: tables and access")
st.caption(
    "Register tables, then decide which roles can open them and which columns each role may view or edit. "
    "Every change is written to the change log."
)

flash = st.session_state.pop("adm_flash", None)
if flash:
    st.success(flash)

tab_users, tab_access, tab_log = st.tabs(["Users", "Tables and access", "Change log"])

with tab_users:
    st.subheader("Register a person")
    st.caption("Create an account and assign a role. A one-time temporary password is generated; the person must replace it at first sign-in.")
    try:
        account_roles = store.available_roles()
        accounts = store.users()
    except Exception as e:
        st.error(f"Could not load user accounts or roles: {e}")
        account_roles = []
        accounts = pd.DataFrame()

    if not account_roles:
        st.info("No roles are configured in APP_ROLES yet.")
    else:
        form_version = st.session_state.get("adm_user_form_version", 0)
        with st.form(f"adm_create_user_{form_version}"):
            username = st.text_input("Username", key=f"adm_user_name_{form_version}")
            display_name = st.text_input("Display name", key=f"adm_user_display_{form_version}")
            role = st.selectbox("Role", account_roles, key=f"adm_user_role_{form_version}")
            submitted = st.form_submit_button("Register user", type="primary")
        if submitted:
            try:
                temporary_password = store.register_user(user["username"], username, display_name, role)
                st.success(f"Registered {username.strip().lower()} with role {role}.")
                st.warning("Copy this temporary password now and deliver it through a secure channel. It will not be shown again.")
                st.code(temporary_password)
                st.session_state["adm_user_form_version"] = form_version + 1
                accounts = store.users()
            except Exception as e:
                st.error(f"Could not register the user: {e}")

    st.subheader("Registered users")
    if accounts.empty:
        st.info("No user accounts found.")
    else:
        st.dataframe(
            accounts.rename(columns={
                "USERNAME": "Username", "DISPLAY_NAME": "Display name", "ROLE_NAME": "Role",
                "IS_ACTIVE": "Active", "PASSWORD_RESET_REQUIRED": "Password reset required",
                "CREATED_AT": "Created", "LAST_LOGIN": "Last login",
            }),
            hide_index=True,
        )

with tab_access:
    # ---------- Registered tables ----------
    tables = store.registered_tables()
    st.subheader("Registered tables")
    if tables.empty:
        st.info("No tables are registered yet.")
    else:
        st.dataframe(
            tables.rename(columns={"TABLE_NAME": "Table", "DISPLAY_NAME": "Display name", "OWNER_COLUMN": "Owner column"}),
            hide_index=True,
        )

    # ---------- Add a table ----------
    st.subheader("Add a table")
    st.caption(
        "The app can only read tables that its Snowflake role (APP_ROLE) has been granted SELECT on. "
        "A new table starts visible to ADMIN only. You open it up below."
    )
    with st.expander("Browse database for data tables"):
        database = st.text_input("Database", value=settings.database or "APP_DB", key="adm_browse_database")
        st.caption("App access, user, and audit tables are hidden. Only tables visible to the app's Snowflake role are listed.")
        if st.button("Find data tables", key="adm_browse"):
            try:
                found = store.browse_database(database)
                st.session_state["adm_browse_result"] = (store.normalise(database), found)
            except Exception as e:
                st.error(f"Could not browse this database: {e}")

        browse_result = st.session_state.get("adm_browse_result")
        if browse_result and browse_result[0] == store.normalise(database):
            found = browse_result[1]
            if not found:
                st.info("No business tables are visible in this database. Check the database name, or ask your Snowflake admin to grant the app role access to the data schema and tables.")
            else:
                picked = st.selectbox("Tables found", found, key=f"adm_browse_pick_{store.normalise(database)}")
                if st.button("Use selected table", key="adm_use_browse_pick"):
                    st.session_state["adm_new_name"] = picked
                    st.rerun()

    new_name = st.text_input("Table name (DATABASE.SCHEMA.TABLE)", key="adm_new_name", placeholder="APP_DB.PUBLIC.MY_TABLE")
    if st.button("Check table", key="adm_check_btn"):
        name = store.normalise(new_name)
        st.session_state.pop("adm_check", None)
        try:
            cols = store.table_columns(name)
            st.session_state["adm_check"] = {"name": name, "columns": cols}
        except Exception as e:
            st.error(f"Could not read that table: {e}. If it exists, ask a Snowflake admin to grant SELECT on it to APP_ROLE.")

    chk = st.session_state.get("adm_check")
    if chk:
        if chk["name"] in set(tables["TABLE_NAME"]):
            st.info("This table is already registered. Use Edit access below.")
        else:
            st.success(f"Found {len(chk['columns'])} columns: " + ", ".join(chk["columns"]))
            display = st.text_input(
                "Display name", value=chk["name"].split(".")[-1].replace("_", " ").title(), key=f"adm_nd_{chk['name']}"
            )
            owner_pick = st.selectbox(
                "Column holding the owner's username (used by own-rows-only roles)",
                ["(none)"] + chk["columns"],
                key=f"adm_no_{chk['name']}",
            )
            if st.button("Register table", key="adm_register"):
                try:
                    store.register_table(
                        user["username"], chk["name"], display.strip() or chk["name"],
                        None if owner_pick == "(none)" else owner_pick, chk["columns"], store.known_roles(),
                    )
                    st.cache_data.clear()
                    st.session_state.pop("adm_check", None)
                    st.session_state["adm_flash"] = f"{chk['name']} registered. It is visible to ADMIN only until you open it up."
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not register the table: {e}")

    # ---------- Edit access ----------
    st.subheader("Edit access")
    if tables.empty:
        st.info("Register a table above before editing its access. New tables are restricted to ADMIN until you grant roles access.")
        st.stop()

    version = st.session_state.get("adm_ver", 0)
    sel = st.selectbox("Table", list(tables["TABLE_NAME"]), key="adm_sel")
    row = tables[tables["TABLE_NAME"] == sel].iloc[0]

    try:
        columns = store.table_columns(sel)
    except Exception as e:
        st.error(f"The app cannot read {sel} right now: {e}")
        st.stop()

    roles = store.known_roles()
    rules = store.current_rules(sel)
    open_now = store.open_roles(sel)

    display_edit = st.text_input("Display name", value=row["DISPLAY_NAME"] or sel, key=f"adm_disp_{sel}_{version}")
    owner_options = ["(none)"] + columns
    owner_index = owner_options.index(row["OWNER_COLUMN"]) if row["OWNER_COLUMN"] in columns else 0
    owner_edit = st.selectbox(
        "Owner column (own-rows-only roles see only rows where this equals their username; with none, they see nothing)",
        owner_options, index=owner_index, key=f"adm_owner_{sel}_{version}",
    )
    open_pick = st.multiselect(
        "Roles that can open this table", roles,
        default=[r for r in roles if r in open_now or r == store.ADMIN_ROLE],
        key=f"adm_open_{sel}_{version}",
    )

    def _grid(flag: int) -> pd.DataFrame:
        return pd.DataFrame(
            {r: [rules.get((c, r), (False, False))[flag] for c in columns] for r in roles},
            index=columns,
        )

    st.markdown("**Can view** (ADMIN always sees every column)")
    view_df = st.data_editor(_grid(0), key=f"adm_view_{sel}_{version}", disabled=[store.ADMIN_ROLE])
    st.markdown("**Can edit** (a role must be able to view a column before it can edit it)")
    edit_df = st.data_editor(_grid(1), key=f"adm_edit_{sel}_{version}")

    if st.button("Save access for this table", type="primary", key=f"adm_save_{sel}"):
        view = {(c, r): bool(view_df.loc[c, r]) for c in columns for r in roles}
        edit = {(c, r): bool(edit_df.loc[c, r]) for c in columns for r in roles}
        bad = sorted({f"{r}: {c}" for (c, r), e in edit.items() if e and not (view[(c, r)] or r == store.ADMIN_ROLE)})
        hidden_but_open = [r for r in roles if r not in open_pick and r != store.ADMIN_ROLE
                           and any(view[(c, r)] for c in columns)]
        if bad:
            st.error("These roles can edit a column they cannot view. Tick View first: " + "; ".join(bad))
        else:
            try:
                summary = store.save_access(
                    user["username"], sel, display_edit.strip() or sel,
                    None if owner_edit == "(none)" else owner_edit,
                    columns, roles, view, edit, open_pick,
                )
                st.cache_data.clear()
                st.session_state["adm_ver"] = version + 1
                msg = f"Saved. {summary}"
                if hidden_but_open:
                    msg += (" Note: " + ", ".join(hidden_but_open) +
                            " have column access but cannot open the table, so they will not see it.")
                st.session_state["adm_flash"] = msg
                st.rerun()
            except Exception as e:
                st.error(f"Could not save: {e}. If this says insufficient privileges, the app role needs write access "
                         "to the access tables. If it failed part-way, the table may be closed to everyone except "
                         "ADMIN; saving again fixes it.")

    with st.expander("AI column descriptions"):
        st.caption("Describe business meaning, units, valid values, or date semantics. Saved descriptions are sent to the AI "
                   "only for roles allowed to view that column. Do not include secrets or personal data.")
        descs = store.column_descriptions(sel)
        desc_df = st.data_editor(
            pd.DataFrame({"Description": [descs.get(c) or "" for c in columns]}, index=columns),
            key=f"adm_desc_{sel}_{version}",
        )
        if st.button("Save descriptions", key=f"adm_desc_save_{sel}"):
            try:
                new = {c: ("" if pd.isna(desc_df.loc[c, "Description"]) else str(desc_df.loc[c, "Description"])).strip()
                       for c in columns}
                n = store.save_descriptions(user["username"], sel, columns, new)
                st.session_state["adm_flash"] = f"Saved. {n} description(s) changed."
                st.rerun()
            except Exception as e:
                st.error(f"Could not save descriptions: {e}")

    with st.expander("Business metrics for AI and charts"):
        st.caption("Configure reusable ratios or differences from numeric columns. Metrics are shown to the AI "
                   "only when your role can view both source columns. Arbitrary SQL formulas are not accepted.")
        try:
            metric_rows = store.table_metrics(sel)
            numeric_columns = [c for c, kind in column_kinds(sel).items() if kind == "number"]
        except Exception as e:
            st.error(f"Could not load metric definitions: {e}")
            metric_rows = pd.DataFrame(columns=["METRIC_ID", "LABEL", "KIND", "COL_A", "COL_B", "VALUE_FORMAT"])
            numeric_columns = []

        if not metric_rows.empty:
            st.dataframe(
                metric_rows.rename(columns={
                    "LABEL": "Metric", "KIND": "Type", "COL_A": "First column",
                    "COL_B": "Second column", "VALUE_FORMAT": "Format",
                }).drop(columns=["METRIC_ID"]),
                hide_index=True,
                use_container_width=True,
            )

        if len(numeric_columns) < 2:
            st.info("A ratio or difference needs at least two numeric columns in this table.")
        else:
            metric_options = ["(new metric)"] + metric_rows["METRIC_ID"].astype(str).tolist()
            metric_labels = dict(zip(metric_rows.get("METRIC_ID", []), metric_rows.get("LABEL", [])))
            chosen_metric = st.selectbox(
                "Metric definition",
                metric_options,
                format_func=lambda value: "Create a new metric" if value == "(new metric)" else str(metric_labels.get(value, value)),
                key=f"adm_metric_pick_{sel}_{version}",
            )
            current_rows = metric_rows[metric_rows["METRIC_ID"].astype(str) == chosen_metric]
            current_metric = current_rows.iloc[0] if not current_rows.empty else None
            default_a = str(current_metric["COL_A"]) if current_metric is not None else numeric_columns[0]
            default_b = str(current_metric["COL_B"]) if current_metric is not None else numeric_columns[min(1, len(numeric_columns) - 1)]
            default_kind = str(current_metric["KIND"]).upper() if current_metric is not None else "RATIO"
            default_format = str(current_metric["VALUE_FORMAT"]).upper() if current_metric is not None else "NUMBER"
            with st.form(f"adm_metric_form_{sel}_{chosen_metric}_{version}"):
                metric_label = st.text_input(
                    "Metric name", value=str(current_metric["LABEL"]) if current_metric is not None else "",
                )
                metric_kind = st.selectbox("Definition", ["RATIO", "DIFFERENCE"],
                                           index=0 if default_kind == "RATIO" else 1)
                metric_a = st.selectbox("First numeric column", numeric_columns,
                                        index=numeric_columns.index(default_a) if default_a in numeric_columns else 0)
                metric_b = st.selectbox("Second numeric column", numeric_columns,
                                        index=numeric_columns.index(default_b) if default_b in numeric_columns else 0)
                metric_format = st.selectbox("Display format", ["NUMBER", "PERCENT"],
                                             index=1 if default_format == "PERCENT" else 0)
                saved_metric = st.form_submit_button("Save metric", type="primary")
            if saved_metric:
                try:
                    store.save_metric(
                        user["username"], sel,
                        None if chosen_metric == "(new metric)" else chosen_metric,
                        metric_label, metric_kind, metric_a, metric_b, metric_format,
                    )
                    st.cache_data.clear()
                    st.session_state["adm_flash"] = f"Metric '{metric_label.strip()}' saved for {sel}."
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not save the metric: {e}")
            if current_metric is not None:
                delete_confirm = st.checkbox("Confirm deleting this metric", key=f"adm_metric_delete_confirm_{sel}_{chosen_metric}")
                if st.button("Delete metric", disabled=not delete_confirm, key=f"adm_metric_delete_{sel}_{chosen_metric}"):
                    try:
                        store.delete_metric(user["username"], sel, chosen_metric)
                        st.cache_data.clear()
                        st.session_state["adm_flash"] = f"Metric '{current_metric['LABEL']}' deleted from {sel}."
                        st.rerun()
                    except Exception as e:
                        st.error(f"Could not delete the metric: {e}")

    with st.expander("Remove this table from the app"):
        if sel == store.PROTECTED_TABLE:
            st.caption("This table is used by the Data and Executive pages and cannot be removed.")
        else:
            st.caption("This removes the table, its access rules and its metrics from the app. The Snowflake table is not touched.")
            confirm = st.checkbox(f"Yes, remove {sel} from the app", key=f"adm_rm_ok_{sel}")
            if st.button("Remove table", disabled=not confirm, key=f"adm_rm_{sel}"):
                try:
                    store.unregister_table(user["username"], sel)
                    st.cache_data.clear()
                    st.session_state["adm_flash"] = f"{sel} removed from the app."
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not remove it: {e}")

with tab_log:
    st.subheader("Change log")
    try:
        log = store.recent_changes(50)
        if log.empty:
            st.info("No changes recorded yet.")
        else:
            st.dataframe(log, hide_index=True)
    except Exception as e:
        st.error(f"Could not read the change log: {e}. Has the ADMIN_CHANGE_LOG table been created?")



