import html

import streamlit as st


def apply_enterprise_theme() -> None:
    st.html(
        """
        <style>
        :root {
            --canvas: #f5f6f7;
            --surface: #ffffff;
            --ink: #20252b;
            --muted: #68717b;
            --line: #e3e6e9;
            --accent: #c8102e;
            --accent-soft: #fff0f2;
            --green: #18794e;
            --green-soft: #eaf6ef;
            --gold: #966300;
            --gold-soft: #fff5dc;
        }
        html, body, [class*="css"] {
            font-family: "Aptos", "Segoe UI Variable", "Segoe UI", sans-serif;
            letter-spacing: 0;
        }
        [data-testid="stAppViewContainer"] { background: var(--canvas); }
        [data-testid="stHeader"] { background: rgba(245, 246, 247, .92); }
        [data-testid="stMain"] > div { padding-top: 2rem; }
        [data-testid="stMainBlockContainer"] {
            max-width: 1540px;
            padding: 1.5rem 2.4rem 4rem;
        }
        [data-testid="stSidebar"] {
            background: #171b20;
            border-right: 1px solid #292e34;
        }
        [data-testid="stSidebar"] > div:first-child { padding-top: 1.15rem; }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { color: #d7dbe0; }
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color: #9aa2ab; }
        [data-testid="stSidebar"] [data-testid="stNavigation"] a {
            border-radius: 6px;
            color: #c5cbd2;
            font-size: .92rem;
            min-height: 2.55rem;
            transition: background .16s ease, color .16s ease;
        }
        [data-testid="stSidebar"] [data-testid="stNavigation"] a:hover {
            background: #252b32;
            color: #fff;
        }
        [data-testid="stSidebar"] [data-testid="stNavigation"] a[aria-current="page"] {
            color: #fff;
            background: #30363e;
            box-shadow: inset 2px 0 0 var(--accent);
        }
        .brand-lockup {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 0 0 1.3rem;
            border-bottom: 1px solid #30363e;
            margin-bottom: 1rem;
        }
        .brand-mark {
            display: grid;
            width: 30px;
            height: 30px;
            place-items: center;
            border-radius: 5px;
            background: var(--accent);
            color: white;
            font-weight: 750;
            font-size: .85rem;
        }
        .brand-name { color: #f5f6f7; font-weight: 650; font-size: .92rem; }
        .brand-context { color: #929ba5; font-size: .72rem; margin-top: 2px; }
        .page-heading { margin: 0 0 1.4rem; }
        .page-eyebrow {
            color: var(--accent);
            font-size: .72rem;
            font-weight: 700;
            text-transform: uppercase;
            margin-bottom: .45rem;
        }
        .page-heading h1 {
            color: var(--ink);
            font-size: 1.8rem;
            font-weight: 690;
            line-height: 1.15;
            margin: 0;
        }
        .page-heading p {
            color: var(--muted);
            font-size: .94rem;
            margin: .55rem 0 0;
        }
        [data-testid="stMetric"] {
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 7px;
            padding: 1rem 1.1rem;
            box-shadow: 0 1px 2px rgba(20, 27, 35, .035);
            min-height: 112px;
        }
        [data-testid="stMetricLabel"] { color: var(--muted); font-size: .82rem; }
        [data-testid="stMetricValue"] { color: var(--ink); font-size: 1.65rem; font-weight: 680; }
        [data-testid="stMetricDelta"] { font-size: .78rem; }
        [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"] { gap: 1rem; }
        [data-testid="stDataFrame"] {
            border: 1px solid var(--line);
            border-radius: 7px;
            overflow: hidden;
            background: var(--surface);
        }
        [data-testid="stDataFrame"] iframe { border-radius: 7px; }
        [data-testid="stForm"] {
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 7px;
            padding: 1.15rem;
        }
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-testid="stSelectbox"] [role="combobox"],
        [data-testid="stMultiSelect"] [role="combobox"] {
            border-radius: 5px;
            background: #fff;
        }
        [data-testid="stButton"] button,
        [data-testid="stFormSubmitButton"] button {
            border-radius: 5px;
            font-weight: 600;
            transition: transform .14s ease, box-shadow .14s ease, border-color .14s ease;
        }
        [data-testid="stButton"] button:hover,
        [data-testid="stFormSubmitButton"] button:hover {
            transform: translateY(-1px);
            box-shadow: 0 3px 9px rgba(20, 27, 35, .1);
        }
        [data-testid="stTabs"] [role="tab"] { font-weight: 600; }
        [data-testid="stAlert"] { border-radius: 6px; }
        [data-testid="stPlotlyChart"], [data-testid="stArrowVegaLiteChart"] {
            background: #fff;
            border: 1px solid var(--line);
            border-radius: 7px;
            padding: .35rem;
        }
        @media (max-width: 800px) {
            [data-testid="stMainBlockContainer"] { padding: 1.2rem 1rem 3rem; }
            [data-testid="stMetric"] { min-height: 96px; padding: .8rem; }
            [data-testid="stMetricValue"] { font-size: 1.35rem; }
            .page-heading h1 { font-size: 1.55rem; }
        }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { scroll-behavior: auto !important; transition-duration: .01ms !important; }
        }
        </style>
        """
    )


def page_heading(eyebrow: str, title: str, description: str = "") -> None:
    eyebrow_text = html.escape(eyebrow)
    title_text = html.escape(title)
    description_html = f"<p>{html.escape(description)}</p>" if description else ""
    st.markdown(
        f'<div class="page-heading"><div class="page-eyebrow">{eyebrow_text}</div>'
        f"<h1>{title_text}</h1>{description_html}</div>",
        unsafe_allow_html=True,
    )