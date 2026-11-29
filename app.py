import streamlit as st

from src.auth import current_user, login_page, logout

st.set_page_config(page_title="Cummins Dashboard", page_icon=":bar_chart:", layout="wide")

user = current_user()
if not user:
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"],
        [data-testid="stSidebarCollapsedControl"] {
            display: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.navigation(
        [st.Page(login_page, title="Sign in", url_path="login")],
        position="hidden",
    ).run()
    st.stop()

PAGE_ORDER = ["Executive", "Analysis", "Charts", "Ask", "Data", "Admin"]
CHART_RELATED_PAGES = {"Executive", "Analysis", "Charts", "Admin"}


def _coming_soon(title: str):
    def render():
        st.header(title)
        st.info("This page is built in a later step.")
    render.__name__ = f"page_{title.lower()}"
    return render


def _build_page(name: str):
    if name == "Data":
        return st.Page("views/data.py", title="Data", url_path="data", icon=":material/table_view:")
    if name == "Executive":
        return st.Page("views/executive.py", title="Executive", url_path="executive", icon=":material/space_dashboard:")
    if name == "Charts":
        return st.Page("views/charts.py", title="Charts", url_path="charts", icon=":material/monitoring:")
    if name == "Ask":
        return st.Page("views/ask.py", title="Ask your data", url_path="ask", icon=":material/psychology:")
    if name == "Admin":
        return st.Page("views/admin.py", title="Admin", url_path="admin", icon=":material/admin_panel_settings:")
    icon = ":material/query_stats:"
    return st.Page(_coming_soon(name), title=name, url_path=name.lower(), icon=icon)


allowed_names = set(user["pages"])
if user["role"] == "ADMIN":
    allowed_names.add("Admin")
if allowed_names & CHART_RELATED_PAGES:
    allowed_names.add("Charts")
    allowed_names.add("Ask")
pages = [_build_page(n) for n in PAGE_ORDER if n in allowed_names]
if not pages:
    st.error("No pages are assigned to your role. Contact an administrator.")
    st.stop()

with st.sidebar:
    st.markdown(
        '<div class="brand-lockup"><div class="brand-mark">C</div>'
        '<div><div class="brand-name">Cummins</div><div class="brand-context">DATA OPERATIONS</div></div></div>',
        unsafe_allow_html=True,
    )
    st.subheader(user["display_name"])
    st.caption(f"Role: {user['role']}")
    if st.button("Sign out"):
        logout()
        st.rerun()

st.navigation(pages).run()
