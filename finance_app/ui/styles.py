"""A restrained light theme with responsive, accessible components."""
import streamlit as st

CUSTOM_CSS = """
<style>
.stApp { background: #f5f7fb; color: #17243b; }
.block-container { max-width: 1280px; padding-top: 2.3rem; padding-bottom: 3rem; }
[data-testid="stSidebar"] { background: #fff; border-right: 1px solid #e2e8f0; }
h1, h2, h3 { color: #17243b; letter-spacing: -.025em; }
h1 { font-size: 2.2rem !important; font-weight: 700 !important; }
[data-testid="stMetric"], [data-testid="stVerticalBlockBorderWrapper"] > div { border-radius: 12px; }
[data-testid="stMetric"] { background: white; padding: 1rem; }
[data-testid="stMetricValue"] { font-size: clamp(1.15rem, 1.9vw, 1.8rem); font-variant-numeric: tabular-nums; }
[data-testid="stForm"] { background: #fff; border: 1px solid #dfe5ee; border-radius: 12px; padding: 1.2rem; }
[data-testid="stSidebar"] [data-testid="stForm"] { border: 0; padding: 0; }
button, input, select { min-height: 2.6rem; }
button:focus-visible, input:focus-visible { outline: 3px solid #0f766e !important; outline-offset: 3px; }
.progress-card { background: #fff; border: 1px solid #dfe5ee; border-radius: 12px; padding: 1.1rem 1.2rem; margin: .75rem 0; }
.progress-header, .progress-footer { display:flex; justify-content:space-between; gap:1rem; flex-wrap:wrap; }
.progress-header { margin-bottom:.65rem; }
.progress-name { font-size:1rem; font-weight:600; color:#17243b; }
.progress-meta, .progress-footer { color:#526176; font-size:.9rem; }
.progress-track { height:8px; border-radius:10px; background:#e8edf4; overflow:hidden; margin-bottom:.65rem; }
.progress-fill { height:100%; border-radius:10px; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { color:#526176; font-size:.9rem; }
[data-testid="stSidebar"] [data-testid="stRadio"] label { padding:.25rem 0; }
[data-testid="stMetric"] { box-shadow: 0 1px 2px rgba(23,36,59,.05); border-top: 3px solid #cbd5e1 !important; }
[data-testid="stMetricLabel"] p { color:#526176; font-weight:600; text-transform:uppercase; letter-spacing:.04em; font-size:.78rem; }
.st-key-kpi_income [data-testid="stMetric"] { border-top-color:#10b981 !important; }
.st-key-kpi_expenses [data-testid="stMetric"] { border-top-color:#f43f5e !important; }
.st-key-kpi_net [data-testid="stMetric"] { border-top-color:#0ea5e9 !important; }
.st-key-kpi_rate [data-testid="stMetric"] { border-top-color:#8b5cf6 !important; }
.insight-card { background:#fff; border:1px solid #dfe5ee; border-left:4px solid #0ea5e9; border-radius:12px; padding:.85rem 1rem; height:100%; }
.insight-success { border-left-color:#10b981; } .insight-warning { border-left-color:#f59e0b; }
.insight-danger { border-left-color:#f43f5e; } .insight-info { border-left-color:#0ea5e9; }
.insight-title { font-weight:600; color:#17243b; margin-bottom:.25rem; }
.insight-detail { color:#526176; font-size:.88rem; }
.goal-badge { display:inline-block; margin-left:.4rem; padding:.05rem .5rem; border-radius:999px; font-size:.72rem; font-weight:600; vertical-align:middle; background:#e0f2fe; color:#0369a1; }
.goal-completed { background:#d1fae5; color:#047857; } .goal-overdue { background:#ffe4e6; color:#be123c; }
.user-card { background:#f1f5f9; border-radius:10px; padding:.7rem .85rem; margin:.25rem 0 .5rem; }
.user-card .name { font-weight:600; color:#17243b; } .user-card .meta { color:#526176; font-size:.82rem; }
@media (max-width: 760px) {
 .block-container { padding:1.25rem 1rem 2rem; }
 [data-testid="stHorizontalBlock"] { flex-wrap:wrap; }
 [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width:min(100%, 280px); flex:1 1 280px; }
 h1 { font-size:1.8rem !important; }
}
</style>
"""


def inject_custom_css():
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
