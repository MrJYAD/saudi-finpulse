"""Shared helpers for the R2 forecast module (agent A7).

Paths, target construction, calendar feature builders (monthly + weekly, all
derived from the deterministic A3 calendar so they are known in advance),
metrics, and the COVID handling switches.
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

R = Path(__file__).resolve().parents[2]
MACRO = R / "data" / "processed" / "macro"
CAL = R / "data" / "processed" / "calendar"
OUT = R / "data" / "processed" / "forecast"
FIG = R / "reports" / "figures" / "forecast"
OUT.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)

SEED = 7

# --------------------------------------------------------------------------- #
# Series ids
# --------------------------------------------------------------------------- #
NATIONAL_M = "sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m"
NATIONAL_M_CNT = "sama_bull_30c__total_points_of_sale_transactions_number_of_transactions__count_k__m"
ATM_M = "sama_bull_30a__cash_withdrawals_total__value_sar_mn__m"
ATM_M_CNT = "sama_bull_30a__no_of_transactions_total__count_k__m"
ECOM_M = "sama_bull_30c__e_commerce_transactions_using_mada_cards_sales__value_sar_mn__m"
WEEKLY_TOTAL = {  # scheme -> id; latest scheme wins on overlapping weeks
    "W1": "sama_pos_w__W1__total__val",
    "W2": "sama_pos_w__W2__total__val",
    "W3": "sama_pos_w__W3__total__val",
}

# Harmonised sector: (hist W1 series, portal W3 series on city='Total', W3/W1 splice ratio from sector_map.csv)
SECTOR_MAP_COL = "ratio_bulletin30e_W3_to_weekly_W1W2_2024_01_to_2025_05"
SECTORS = {
    "Food & Beverages": ("sama_pos_m__hist_sector__beverage_food__val", "sama_pos_m__city_x_sector__total__food_beverages__val", "Beverage & Food"),
    "Restaurants & Cafes": ("sama_pos_m__hist_sector__restaurants_caf_s__val", "sama_pos_m__city_x_sector__total__restaurants_caf_s__val", "Restaurants & Caf"),
    "Apparel": ("sama_pos_m__hist_sector__clothing_footwear__val", "sama_pos_m__city_x_sector__total__apparel_clothing_accessories__val", "Clothing & Footwear"),
    "Transportation": ("sama_pos_m__hist_sector__transportation__val", "sama_pos_m__city_x_sector__total__transportation__val", "Transportation"),
    "Health": ("sama_pos_m__hist_sector__health__val", "sama_pos_m__city_x_sector__total__health__val", "Health"),
    "Furniture": ("sama_pos_m__hist_sector__furniture__val", "sama_pos_m__city_x_sector__total__furniture_home_supplies__val", "Furniture"),
    "Construction": ("sama_pos_m__hist_sector__construction_building_materials__val", "sama_pos_m__city_x_sector__total__construction_building_materials__val", "Construction & Building Materials"),
    "Jewelry": ("sama_pos_m__hist_sector__jewelry__val", "sama_pos_m__city_x_sector__total__jewelry__val", "Jewelry"),
    "Recreation & Culture": ("sama_pos_m__hist_sector__recreation_culture__val", "sama_pos_m__city_x_sector__total__recreation_culture__val", "Recreation & Culture"),
    "Hotels": ("sama_pos_m__hist_sector__hotels__val", "sama_pos_m__city_x_sector__total__hotels__val", "Hotels"),
}
# Top-10 cities present in BOTH the 2016-2023 history grid and the 2024+ portal grid
CITIES = ["Riyadh", "Jeddah", "Dammam", "Makkah", "Al-Madinah", "Buraidah", "Tabuk", "Hail", "Abha", "Jazan"]

# --------------------------------------------------------------------------- #
# Protocol constants
# --------------------------------------------------------------------------- #
TRAIN_START_M = pd.Timestamp("2016-01-01")       # GATE1 recommendation; aligns with sector/city panel
FIRST_ORIGIN_M = pd.Timestamp("2021-12-01")      # plan: initial train 2015-01..2021-12
EMBARGO = 1                                      # periods skipped between origin and h=1
H_M = [1, 2, 3]
H_W = list(range(1, 9))
HOLDOUT_M = 12
HOLDOUT_W = 52
COVID_PULSE = pd.date_range("2020-03-01", "2020-06-01", freq="MS")  # lockdown Mar-May + VAT pull-forward/reopening Jun
WEEKLY_TRAIN_START = pd.Timestamp("2020-08-02")  # weekly data start inside reopening + VAT spike; excluded


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
_SERIES = None


def series_df() -> pd.DataFrame:
    global _SERIES
    if _SERIES is None:
        _SERIES = pd.read_parquet(MACRO / "series.parquet")
    return _SERIES


def get(series_id: str) -> pd.Series:
    s = series_df()
    x = s[s.series_id == series_id].set_index("period_start")["value"].sort_index()
    if x.empty:
        raise KeyError(series_id)
    x.index = pd.DatetimeIndex(x.index).as_unit("ns")
    x.name = series_id
    return x


def sector_ratio(w1_label: str) -> float:
    sm = pd.read_csv(MACRO / "sector_map.csv")
    r = sm[(sm.scheme == "W1") & (sm.source == "weekly PDF") & sm.std_sector.str.startswith(w1_label)][SECTOR_MAP_COL]
    return float(r.dropna().iloc[0])


NATIONAL_M_EXT = "sama_pos_m__city_x_sector__total__total__val"  # portal city 'Total' (= bulletin to 0.0005)


def national_monthly(extend: bool = True) -> pd.Series:
    """Bulletin 30c national POS value; optionally extended by one month (2026-11) with the
    portal city-'Total' node, which equals the bulletin to <0.0005 SAR mn where they overlap
    (GATE1 review)."""
    y = get(NATIONAL_M)
    if extend:
        e = get(NATIONAL_M_EXT)
        ov = e.index.intersection(y.index)
        assert (e[ov] - y[ov]).abs().max() < 0.01, "portal Total != bulletin on overlap"
        y = pd.concat([y, e[e.index > y.index.max()]])
    y.name = NATIONAL_M
    return y.asfreq("MS")


def weekly_stitched_table() -> pd.DataFrame:
    """All weekly national-total rows of the three report schemes with an `is_canonical` flag.
    W1/W2 share 3 weeks (identical) and W2/W3 share 3 weeks (diff <= 0.002 SAR mn): the
    latest scheme (= latest-vintage report) is canonical, so every Sun-Sat week appears once."""
    rows = []
    for rank, sch in enumerate(["W1", "W2", "W3"]):
        x = get(WEEKLY_TOTAL[sch])
        rows.append(pd.DataFrame({"week_start": x.index, "scheme": sch, "scheme_rank": rank,
                                  "series_id": WEEKLY_TOTAL[sch], "value_sar_mn": x.values}))
    t = pd.concat(rows, ignore_index=True)
    t["is_canonical"] = t.groupby("week_start").scheme_rank.transform("max") == t.scheme_rank
    c = t[t.is_canonical].sort_values("week_start")
    assert c.week_start.is_unique, "duplicate canonical weeks"
    assert (c.week_start.dt.dayofweek == 6).all(), "weeks must start on Sunday"
    assert (c.week_start.diff().dropna() == pd.Timedelta(days=7)).all(), "gap in weekly series"
    assert len(c) == 345, f"expected 345 contiguous weeks, got {len(c)}"
    return t.drop(columns="scheme_rank")


def weekly_total() -> pd.Series:
    t = weekly_stitched_table()
    c = t[t.is_canonical].set_index("week_start")["value_sar_mn"].sort_index()
    c.index = pd.DatetimeIndex(c.index).as_unit("ns")
    c.name = "sama_pos_w__stitched__total__val"
    return c.asfreq("7D")


def sector_monthly(name: str) -> tuple[pd.Series, dict]:
    hist_id, w3_id, w1_label = SECTORS[name]
    ratio = sector_ratio(w1_label)
    h = get(hist_id) * ratio
    p = get(w3_id)
    y = pd.concat([h[h.index < p.index.min()], p]).asfreq("MS")
    return y, {"hist_id": hist_id, "w3_id": w3_id, "splice_ratio_w3_over_w1": ratio}


def city_monthly(city: str) -> tuple[pd.Series, dict]:
    key = city.lower().replace("-", "_").replace("'", "_")
    hist_id = f"sama_pos_m__hist_city__{key}__val"
    w3_id = f"sama_pos_m__city_x_sector__{key}__total__val"
    h, p = get(hist_id), get(w3_id)
    y = pd.concat([h[h.index < p.index.min()], p]).asfreq("MS")
    return y, {"hist_id": hist_id, "w3_id": w3_id, "splice_ratio_w3_over_w1": 1.0}


# --------------------------------------------------------------------------- #
# Calendar features (deterministic => known in advance)
# --------------------------------------------------------------------------- #
_DAILY = None


def cal_daily() -> pd.DataFrame:
    """A3 daily calendar plus mutually exclusive Hijri day categories."""
    global _DAILY
    if _DAILY is not None:
        return _DAILY
    d = pd.read_parquet(CAL / "cal_daily.parquet")
    d["date"] = pd.to_datetime(d["date"]).astype("datetime64[ns]")
    eid_f = d.is_eid_fitr_holiday
    eid_a = d.is_eid_adha_holiday
    last10 = d.last_10_nights_ramadan & ~eid_f
    ram_main = d.is_ramadan & ~d.last_10_nights_ramadan & ~eid_f
    post_eid = (d.hijri_month == 10) & d.hijri_day.between(5, 14) & ~eid_f
    pre_adha = (d.hijri_month == 12) & d.hijri_day.between(1, 8) & ~eid_a
    payday = np.where(d.payday_regime == "gregorian_27th", d.is_gov_payday, d.is_gov_payday_hijri_approx)
    d = d.assign(
        c_ram_main=ram_main.astype(int), c_last10=last10.astype(int), c_eid_fitr=eid_f.astype(int),
        c_post_eid=post_eid.astype(int), c_pre_adha=pre_adha.astype(int), c_eid_adha=eid_a.astype(int),
        c_payday=payday.astype(int), c_weekend=d.is_weekend_ksa.astype(int),
        c_school=d.is_back_to_school_week.astype(int),
        c_natday=d.is_national_day.astype(int), c_founding=d.is_founding_day.astype(int),
        c_payday_shift=d.payday_weekend_shift.astype(int),
    )
    # days on/after the (last) pay date of the Gregorian month = "flush" days inside the month
    d["ym"] = d.date.dt.to_period("M")
    cum = d.groupby("ym").c_payday.cumsum()
    d["c_post_payday"] = (cum > 0).astype(int)
    # salary-to-month-end days (payday regime aware; Hijri-regime approximation before 2016-10)
    _DAILY = d
    return d


HIJRI_COLS = ["c_ram_main", "c_last10", "c_eid_fitr", "c_post_eid", "c_pre_adha", "c_eid_adha"]
PAYDAY_COLS_M = ["n_paydays", "post_payday_share", "payday_shift", "school_share"]
GREG_COLS_M = ["weekend_share", "days_in_month", "founding_in_month"]


def cal_monthly_features() -> pd.DataFrame:
    """Monthly calendar features. Event features are *shares of days in the month*,
    so a log-linear coefficient ~ per-day uplift of event days vs normal days."""
    d = cal_daily()
    g = d.groupby(d.date.dt.to_period("M"))
    f = pd.DataFrame({
        "days_in_month": g.size(),
        "weekend_share": g.c_weekend.mean(),
        "founding_in_month": g.c_founding.max(),
        "n_paydays": g.c_payday.sum(),
        "post_payday_share": g.c_post_payday.mean(),
        "payday_shift": g.c_payday_shift.max(),
        "school_share": g.c_school.mean(),
    })
    for c in HIJRI_COLS:
        f[c.replace("c_", "") + "_share"] = g[c].mean()
    f.index = f.index.to_timestamp().astype("datetime64[ns]")
    f.index.name = "month_start"
    f["month"] = f.index.month
    f["ramadan_eid_month"] = ((f.ram_main_share + f.last10_share + f.eid_fitr_share + f.eid_adha_share) > 0).astype(int)
    return f


def feature_groups_m() -> dict[str, list[str]]:
    hij = [c.replace("c_", "") + "_share" for c in HIJRI_COLS]
    return {"gregorian": GREG_COLS_M, "hijri": hij, "payday": PAYDAY_COLS_M}


ABLATIONS = {
    "A0_none": [],
    "A1_gregorian": ["gregorian"],
    "A2_+hijri": ["gregorian", "hijri"],
    "A3_+payday": ["gregorian", "hijri", "payday"],
}


def ablation_cols_m(level: str) -> list[str]:
    g = feature_groups_m()
    return [c for grp in ABLATIONS[level] for c in g[grp]]


def cal_weekly_features(week_starts: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    """Sunday-Saturday weeks (SAMA weekly POS definition, A2). Counts of days."""
    d = cal_daily().copy()
    # week start = Sunday on/before date (dayofweek: Mon=0 .. Sun=6)
    d["week_start"] = d.date - pd.to_timedelta((d.date.dt.dayofweek + 1) % 7, unit="D")
    g = d.groupby("week_start")
    f = pd.DataFrame({
        "n_days": g.size(),
        "has_payday": g.c_payday.max(),
        "salary_window_days": g.is_salary_window.sum(),
        "school_days": g.c_school.sum(),
        "natday": g.c_natday.max(),
        "founding": g.c_founding.max(),
    })
    for c in HIJRI_COLS:
        f[c.replace("c_", "") + "_days"] = g[c].sum()
    f = f[f.n_days == 7]
    f["post_payday_week"] = f.has_payday.shift(1).fillna(0)
    doy = (f.index + pd.Timedelta(days=3)).dayofyear.values
    for k in range(1, 5):
        f[f"sin{k}"] = np.sin(2 * np.pi * k * doy / 365.25)
        f[f"cos{k}"] = np.cos(2 * np.pi * k * doy / 365.25)
    f.index = f.index.astype("datetime64[ns]")
    f["ramadan_eid_week"] = ((f.ram_main_days + f.last10_days + f.eid_fitr_days + f.eid_adha_days) > 0).astype(int)
    if week_starts is not None:
        f = f.reindex(week_starts)
    return f


def feature_groups_w() -> dict[str, list[str]]:
    return {
        "gregorian": [f"{t}{k}" for k in range(1, 5) for t in ("sin", "cos")] + ["natday", "founding"],
        "hijri": [c.replace("c_", "") + "_days" for c in HIJRI_COLS],
        "payday": ["has_payday", "post_payday_week", "salary_window_days", "school_days"],
    }


def ablation_cols_w(level: str) -> list[str]:
    g = feature_groups_w()
    return [c for grp in ABLATIONS[level] for c in g[grp]]


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def mase_scale(y: pd.Series, m: int, exclude: pd.DatetimeIndex | None = None) -> float:
    """In-sample seasonal-naive MAE on the training window (pairs touching `exclude` dropped)."""
    y = y.dropna()
    d = (y - y.shift(m)).dropna()
    if exclude is not None and len(exclude):
        lagged = d.index - (pd.DateOffset(months=m) if m == 12 else pd.Timedelta(weeks=m))
        bad = d.index.isin(exclude) | pd.DatetimeIndex(lagged).isin(exclude)
        d = d[~bad]
    return float(d.abs().mean())


def pinball(y, q, tau):
    e = y - q
    return np.maximum(tau * e, (tau - 1) * e)


def point_metrics(y, p50, p10, p90, scale) -> dict:
    return {
        "abs_err": abs(y - p50),
        "mase": abs(y - p50) / scale,
        "smape": 200 * abs(y - p50) / (abs(y) + abs(p50)),
        "pinball10": pinball(y, p10, 0.1) / scale,
        "pinball50": pinball(y, p50, 0.5) / scale,
        "pinball90": pinball(y, p90, 0.9) / scale,
        "cover80": float(p10 <= y <= p90),
        "width80_pct": 100 * (p90 - p10) / y,
    }
