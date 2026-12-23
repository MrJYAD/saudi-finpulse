"""Common analysis windows for cross-app comparisons (Gate-1 fix R2).

Per-app coverage differs wildly (Play feed truncation, Al Rajhi scrape cap, Apple RSS = latest 500),
so any cross-app trend, rank or mart MUST use filter_common(): Play only, Arabic, usable
(not low-content), within COMMON_WINDOW. ROBUST_WINDOW (13 months) includes all 18 apps
(Vision Bank starts 2025-10-25) and is for robustness checks only.

Apple is used for per-app snapshots only: never for trends, never for cross-app ranks
(Apple windows range from 9 days (barq) to ~37 months (sab); 4 Apple feeds stopped early on an empty RSS page).
See data/processed/reviews/app_coverage.csv (truncation_reason + reason_evidence, AUDIT-A).
Cell-size rule: in COMMON_WINDOW, albilad/anb/bsf/sab/saib/tiqmo/vision_bank have months with <20 usable
reviews -> aggregate those apps quarterly (or pool) before publishing.
"""
import pandas as pd

COMMON_WINDOW = ("2025-03-01", "2026-11-30")
ROBUST_WINDOW = ("2025-11-01", "2026-11-30")
STORE = "play"
LANG = "ar"

def filter_common(df, window=COMMON_WINDOW):
    """Play + lang_flag=='ar' + not is_low_content + review_date within window (inclusive)."""
    d = pd.to_datetime(df["review_date"])
    return df[(df["store"] == STORE) & (df["lang_flag"] == LANG) & (~df["is_low_content"])
              & (d >= pd.Timestamp(window[0])) & (d <= pd.Timestamp(window[1]))]
