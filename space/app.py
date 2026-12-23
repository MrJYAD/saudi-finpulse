"""Saudi FinPulse: Streamlit Space.

Reads only the precomputed Parquet tables in ./data (exported by scripts/export_space_data.py).
No model runs here, no DuckDB file is opened, and no review text, user name, review ID or law text is shipped.
"""
from __future__ import annotations

import streamlit as st

from fp import masthead, tab_bridge, tab_churn, tab_method, tab_pos, ui

st.set_page_config(
    page_title="Saudi FinPulse · النبض المالي",
    page_icon=":material/monitoring:",
    layout="wide",
    initial_sidebar_state="collapsed",
    menu_items={"About": "Saudi FinPulse: aggregates from app reviews and SAMA point-of-sale data. No review text is shipped."},
)

ui.inject_css()
masthead.render()

TABS = ["Churn radar", "POS engine", "Peak-load bridge", "Methodology and laws"]
churn, pos, bridge, method = st.tabs(TABS, key="tab", bind="query-params")

with churn:
    if churn.open:
        tab_churn.render()
with pos:
    if pos.open:
        tab_pos.render()
with bridge:
    if bridge.open:
        tab_bridge.render()
with method:
    if method.open:
        tab_method.render()

st.html(
    '<footer class="fp-foot">Saudi FinPulse · aggregates only: no review text, user names, review IDs or law text · '
    'labels are predictions of a fine-tuned Arabic language model trained on labels from an agentic system (checked '
    'against 200 human-verified test reviews, AI answers pre-filled) · not legal or investment advice · '
    'data exported by scripts/export_space_data.py</footer>'
)
