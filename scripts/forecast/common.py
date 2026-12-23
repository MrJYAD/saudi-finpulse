"""Shared helpers for the R2 forecast module (A7, revised by A7v2).

Paths, target construction, calendar feature builders (monthly + weekly, all derived from
the deterministic calendar so they are known in advance), metrics and COVID/outlier masks.

v2 changes (A7v2, 2026-12-23; details in work-logs/A7v2-forecast.md):
  * inputs come from `series_v2.parquet`; stacked weekly schemes use only `is_canonical` rows;
  * sector splice: seam-year ratio (time-appropriate) instead of the 17-month bridge (AUDIT-B D2);
    Restaurants harmonised as W3 Restaurants & Cafes + Bakeries & Pastries (= the W1 category);
  * guard against the portal pseudo-city 'Total' (it is a national aggregate, never a city);
  * per-series flagged outliers (Hotels Feb-2019 source spike, AUDIT-B D13) masked like COVID;
  * calendar: payday from `payday_rule` (Burj 5th in 2016-10..2017-12), weekend-shift flag only
    where the 27th rule applies (AUDIT-C D-C7), post-Eid / pre-Adha from announced dates,
    observed National/Founding Day, K-12 school breaks, official gov/bank Eid windows.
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
SERIES_FILE = MACRO / "series_v2.parquet"   # AUDIT-B: same values as series.parquet + is_canonical etc.

# --------------------------------------------------------------------------- #
# Series ids
# --------------------------------------------------------------------------- #
NATIONAL_M = "sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m"
NATIONAL_M_CNT = "sama_bull_30c__total_points_of_sale_transactions_number_of_transactions__count_k__m"
ATM_M = "sama_bull_30a__cash_withdrawals_total__value_sar_mn__m"
ATM_M_CNT = "sama_bull_30a__no_of_transactions_total__count_k__m"
ECOM_M = "sama_bull_30c__e_commerce_transactions_using_mada_cards_sales__value_sar_mn__m"
WEEKLY_TOTAL = {  # scheme -> id; stacked with is_canonical (latest scheme wins on the 6 overlap weeks)
    "W1": "sama_pos_w__W1__total__val",
    "W2": "sama_pos_w__W2__total__val",
    "W3": "sama_pos_w__W3__total__val",
}
PORTAL_PREFIX = "sama_pos_m__city_x_sector__"
PORTAL_NATIONAL_NODE = "total"   # portal pseudo-city 'Total' = national aggregate (AUDIT-B D4)
NATIONAL_M_EXT = PORTAL_PREFIX + "total__total__val"   # portal 'Total' x 'Total' (= bulletin to 0.0005)

# Harmonised sectors. hist = 2016-2023 portal history grid (W1 scheme); w12 = weekly W1/W2 slug
# (bridge only); w3 = portal 2024+ slugs on the national node (summed) ; w3w = weekly W3 slugs.
SECTORS = {
    "Food & Beverages": dict(hist="beverage_food", w12="beverage_food", w3=["food_beverages"], w3w=["food_beverages"]),
    # W1 'Restaurants & Cafes' contains bakeries; W3 splits them out (W3 Restaurants / W1 = 0.86,
    # (W3 Restaurants + W3 Bakeries) / W1 = 1.001, sd 1.2%) -> harmonised category, no ratio needed.
    "Restaurants, Cafes & Bakeries": dict(hist="restaurants_caf_s", w12="restaurants_caf_s",
                                          w3=["restaurants_caf_s", "bakeries_pastries"],
                                          w3w=["restaurants_caf_s", "bakeries_pastries"]),
    "Apparel": dict(hist="clothing_footwear", w12="clothing_footwear", w3=["apparel_clothing_accessories"],
                    w3w=["apparel_clothing_accessories"]),
    "Transportation": dict(hist="transportation", w12="transportation", w3=["transportation"], w3w=["transportation"]),
    "Health": dict(hist="health", w12="health", w3=["health"], w3w=["health"]),
    "Furniture": dict(hist="furniture", w12="furniture", w3=["furniture_home_supplies"], w3w=["furniture_home_supplies"]),
    "Construction": dict(hist="construction_building_materials", w12="construction_building_materials",
                         w3=["construction_building_materials"], w3w=["construction_building_materials"]),
    "Jewelry": dict(hist="jewelry", w12="jewelry", w3=["jewelry"], w3w=["jewelry"]),
    "Recreation & Culture": dict(hist="recreation_culture", w12="recreation_culture", w3=["recreation_culture"],
                                 w3w=["recreation_culture"]),
    "Hotels": dict(hist="hotels", w12="hotels", w3=["hotels"], w3w=["hotels"]),
}
V1_SECTOR_NAME = {"Restaurants, Cafes & Bakeries": "Restaurants & Cafes"}  # for v1-v2 comparisons
# Top-10 cities present in BOTH the 2016-2023 history grid and the 2024+ portal grid
CITIES = ["Riyadh", "Jeddah", "Dammam", "Makkah", "Al-Madinah", "Buraidah", "Tabuk", "Hail", "Abha", "Jazan"]

# Flagged source outliers (masked exactly like the COVID pulse: NaN in SARIMAX, rows excluded in
# direct models, pairs excluded from the MASE scale, dummy in the elasticity regressions).
OUTLIERS = {
    "sector:Hotels": {pd.Timestamp("2019-02-01"): "AUDIT-B D13: source value spike 1,144.9 vs 685.2 (Jan) / 586.4 (Mar) "
                                                   "SAR mn; average ticket 1,247 vs ~650 SAR with a normal transaction count"},
}
# Reported but NOT treated (judgment; see work log): Hotels May-2018 (Ramadan month, ticket 2,009 SAR).

# --------------------------------------------------------------------------- #
# Protocol constants
# --------------------------------------------------------------------------- #
TRAIN_START_M = pd.Timestamp("2016-01-01")       # GATE1 recommendation; aligns with sector/city panel
FIRST_ORIGIN_M = pd.Timestamp("2021-12-01")      # plan: initial train ..2021-12
EMBARGO = 1                                      # periods skipped between origin and h=1
H_M = [1, 2, 3]
H_W = list(range(1, 9))
HOLDOUT_M = 12
HOLDOUT_W = 52
COVID_PULSE = pd.date_range("2020-03-01", "2020-06-01", freq="MS")  # lockdown Mar-May + VAT pull-forward Jun
WEEKLY_TRAIN_START = pd.Timestamp("2020-08-02")  # weekly data start inside reopening + VAT spike; excluded
SPLICE_SEAM = pd.Timestamp("2024-01-01")         # hist grid (W1, ..2023-12) -> portal grid (W3, 2024-01..)


def pulse_for(target_id: str) -> pd.DatetimeIndex:
    """COVID pulse months + the target's flagged outliers (monthly targets only)."""
    extra = list(OUTLIERS.get(target_id, {}).keys())
    return pd.DatetimeIndex(sorted(set(COVID_PULSE) | set(extra)))


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
_SERIES = None


def series_df() -> pd.DataFrame:
    global _SERIES
    if _SERIES is None:
        s = pd.read_parquet(SERIES_FILE, columns=["series_id", "period_start", "value", "is_canonical",
                                                  "may_be_revised", "city", "role"])
        s["period_start"] = pd.DatetimeIndex(s.period_start).as_unit("ns")
        _SERIES = s
    return _SERIES


def get(series_id: str, canonical: bool = False) -> pd.Series:
    """One series by id. canonical=True keeps only is_canonical rows (needed when stacking schemes)."""
    s = series_df()
    x = s[s.series_id == series_id]
    if canonical:
        x = x[x.is_canonical]
    x = x.set_index("period_start")["value"].sort_index()
    if x.empty:
        raise KeyError(series_id)
    if not x.index.is_unique:
        raise ValueError(f"duplicate periods in {series_id}")
    x.index = pd.DatetimeIndex(x.index).as_unit("ns")
    x.name = series_id
    return x


def portal_id(node: str, slug: str) -> str:
    return f"{PORTAL_PREFIX}{node}__{slug}__val"


def _assert_city_node(node: str):
    if node.lower() == PORTAL_NATIONAL_NODE:
        raise ValueError("'Total' is the portal's national pseudo-city, not a city (AUDIT-B D4)")


def portal_city_nodes() -> list[str]:
    """The 61 real city nodes of the portal grid (pseudo-city 'Total' excluded)."""
    s = series_df()
    ids = s.series_id[s.series_id.str.startswith(PORTAL_PREFIX)].unique()
    nodes = sorted({i[len(PORTAL_PREFIX):].split("__")[0] for i in ids})
    out = [n for n in nodes if n != PORTAL_NATIONAL_NODE]
    assert len(out) == len(nodes) - 1, "portal 'Total' node missing or duplicated"
    return out


# Saihat's grid labels Food 'Beverage & Food' (slug beverage_food) while the other 60 cities and the
# 'Total' node use 'Food & Beverages' -> any sum over city nodes must map the alias (found by A7v2).
SLUG_ALIASES = {"food_beverages": ["food_beverages", "beverage_food"]}


def portal_national(slug: str, tol_rel: float = 1e-3) -> pd.Series:
    """National value of a portal sector from the 'Total' node, guarded: it must equal the sum of
    the 61 real city nodes (integer-thousand rounding => tiny differences). Summing nodes *including*
    'Total' would double the nation, which is the trap this guard documents."""
    tot = get(portal_id(PORTAL_NATIONAL_NODE, slug))
    s = series_df()
    aliases = SLUG_ALIASES.get(slug, [slug])
    ids = [portal_id(n, a) for n in portal_city_nodes() for a in aliases]
    c = s[s.series_id.isin(ids)].groupby("period_start").value.sum()
    c.index = pd.DatetimeIndex(c.index).as_unit("ns")
    rel = ((c.reindex(tot.index) - tot) / tot).abs()
    assert rel.max() < tol_rel, f"portal Total node != sum of 61 cities for {slug}: max rel {rel.max():.4%}"
    return tot


def national_monthly(extend: bool = True) -> pd.Series:
    """Bulletin 30c national POS value; optionally extended by one month (2026-11) with the portal
    'Total' x 'Total' node, which equals the bulletin to <0.0005 SAR mn where they overlap."""
    y = get(NATIONAL_M)
    if extend:
        e = portal_national("total")
        ov = e.index.intersection(y.index)
        assert len(ov) >= 12 and (e[ov] - y[ov]).abs().max() < 0.01, "portal Total != bulletin on overlap"
        y = pd.concat([y, e[e.index > y.index.max()]])
    y.name = NATIONAL_M
    return y.asfreq("MS")


def weekly_stitched_table() -> pd.DataFrame:
    """All weekly national-total rows of the three report schemes with series_v2's `is_canonical`
    flag (latest scheme wins on the 6 overlap weeks), plus `may_be_revised`."""
    s = series_df()
    rows = []
    for sch, sid in WEEKLY_TOTAL.items():
        x = s[s.series_id == sid]
        rows.append(pd.DataFrame({"week_start": x.period_start.values, "scheme": sch, "series_id": sid,
                                  "value_sar_mn": x.value.values, "is_canonical": x.is_canonical.values,
                                  "may_be_revised": x.may_be_revised.astype("boolean").values}))
    t = pd.concat(rows, ignore_index=True).sort_values(["week_start", "scheme"]).reset_index(drop=True)
    c = t[t.is_canonical].sort_values("week_start")
    assert c.week_start.is_unique, "duplicate canonical weeks"
    assert (c.week_start.dt.dayofweek == 6).all(), "weeks must start on Sunday"
    assert (c.week_start.diff().dropna() == pd.Timedelta(days=7)).all(), "gap in weekly series"
    assert len(c) >= 345, f"expected >= 345 contiguous weeks, got {len(c)}"
    # cross-check with A7's own rule (latest scheme wins)
    rank = t.scheme.map({"W1": 0, "W2": 1, "W3": 2})
    own = rank == rank.groupby(t.week_start).transform("max")
    assert (own.values == t.is_canonical.values).all(), "series_v2 is_canonical != latest-scheme rule"
    return t


def weekly_total() -> pd.Series:
    t = weekly_stitched_table()
    c = t[t.is_canonical].set_index("week_start")["value_sar_mn"].sort_index()
    c.index = pd.DatetimeIndex(c.index).as_unit("ns")
    c.name = "sama_pos_w__stitched__total__val"
    return c.asfreq("7D")


def weekly_preliminary_weeks() -> list[pd.Timestamp]:
    t = weekly_stitched_table()
    return sorted(t[t.is_canonical & t.may_be_revised.fillna(False)].week_start.tolist())


def weekly_canonical(slugs_w12: list[str] | str, slugs_w3: list[str]) -> tuple[pd.Series, str]:
    """Weekly sector/city series stacked over W1/W2/W3 using canonical rows only. W3 may be a sum of
    several slugs (harmonised Restaurants). Asserts contiguous unique Sunday weeks."""
    if isinstance(slugs_w12, str):
        slugs_w12 = [slugs_w12]
    parts = []
    for sch, slugs in (("W1", slugs_w12), ("W2", slugs_w12), ("W3", slugs_w3)):
        xs = [get(f"sama_pos_w__{sch}__{g}__val", canonical=True) for g in slugs]  # KeyError if missing
        x = pd.concat(xs, axis=1)
        assert x.notna().all(axis=None), f"misaligned weeks in {sch} {slugs}"
        parts.append(x.sum(axis=1))
    y = pd.concat(parts).sort_index()
    assert y.index.is_unique, "overlapping canonical weeks"
    assert (y.index.to_series().diff().dropna() == pd.Timedelta(days=7)).all(), "gap in weekly series"
    ids = " + ".join(f"sama_pos_w__{s}__{g}__val" for s, gs in (("W1", slugs_w12), ("W2", slugs_w12), ("W3", slugs_w3))
                     for g in gs) + " (canonical rows)"
    return y.asfreq("7D"), ids


# --------------------------------------------------------------------------- #
# Sector splice (AUDIT-B D2): seam-year ratio
# --------------------------------------------------------------------------- #
def day_weighted_monthly(wk: pd.Series) -> pd.Series:
    """Weekly (Sun-Sat) values -> calendar months by day weighting; complete months only."""
    idx = np.repeat(wk.index.values, 7) + np.tile(np.arange(7), len(wk)) * np.timedelta64(1, "D")
    v = np.repeat(wk.values / 7.0, 7)
    df = pd.DataFrame({"m": pd.DatetimeIndex(idx).to_period("M").to_timestamp(), "v": v})
    g = df.groupby("m").v.agg(["sum", "size"])
    days = pd.DatetimeIndex(g.index).days_in_month
    out = g["sum"][g["size"].values == days]
    out.index = pd.DatetimeIndex(out.index).as_unit("ns")
    return out


def sector_w12_weekly(slug: str) -> pd.Series:
    """Weekly W1/W2-scheme series (both schemes share the sector scheme; W2 wins on the 3 identical
    overlap weeks). Non-canonical W2 rows after 2025-06-22 are kept: the bridge needs the W1/W2 scheme."""
    w1, w2 = get(f"sama_pos_w__W1__{slug}__val"), get(f"sama_pos_w__W2__{slug}__val")
    w = pd.concat([w1[~w1.index.isin(w2.index)], w2]).sort_index()
    assert w.index.is_unique and (w.index.to_series().diff().dropna() == pd.Timedelta(days=7)).all()
    return w


def _gmean(x: pd.Series) -> float:
    return float(np.exp(np.log(x.dropna()).mean()))


SPLICE_METHODS = ("seam_year", "q1_2024", "jan_feb_2024", "a7_bridge17")


def sector_bridge(name: str) -> dict:
    """Bridge factors that put the 2016-2023 W1-scheme history on the 2024+ W3 scale.

    factor = r1 x r2 with the continuous weekly W1/W2 series as the common reference:
      r1(m) = W3 portal (national node) / weekly-W1W2 day-weighted, months 2024-01..2025-05
      r2(m) = weekly-W1W2 day-weighted / hist grid, months 2020-06..2023-12
    Methods (all geometric means):
      seam_year   (chosen)  r1 over 2024-01..2024-12  x  r2 over 2023-01..2023-12
      q1_2024               r1 over 2024-01..2024-03  x  r2 over 2023
      jan_feb_2024          r1 over 2024-01..2024-02  x  r2 over 2023
      a7_bridge17 (v1)      arithmetic mean of r1 over 2024-01..2025-05 (sector_map.csv), r2 ignored
    """
    sp = SECTORS[name]
    m = day_weighted_monthly(sector_w12_weekly(sp["w12"]))
    w3 = sum(portal_national(g) for g in sp["w3"])
    h = get(f"sama_pos_m__hist_sector__{sp['hist']}__val")
    r1 = (w3 / m).dropna()
    r1 = r1[r1.index <= pd.Timestamp("2025-05-01")]
    r2 = (m / h).dropna()
    r2_23 = _gmean(r2[r2.index.year == 2023])
    f = {
        "seam_year": _gmean(r1[r1.index.year == 2024]) * r2_23,
        "q1_2024": _gmean(r1[r1.index <= pd.Timestamp("2024-03-01")]) * r2_23,
        "jan_feb_2024": _gmean(r1[r1.index <= pd.Timestamp("2024-02-01")]) * r2_23,
        "a7_bridge17": float(r1.mean()),
    }
    sd = float(np.log(r1[r1.index.year == 2024]).std())
    return dict(factors=f, r1=r1, r2=r2, r2_2023=r2_23, r1_2024_logsd=sd,
                r1_2024_se_pct=100 * sd / np.sqrt(12), r1_slope_per_yr=float(12 * np.polyfit(
                    (r1.index.year - 2024) * 12 + r1.index.month - 1, r1.values, 1)[0]))


SPLICE_METHOD = "seam_year"
_BRIDGE_CACHE: dict = {}


def sector_monthly(name: str, method: str | None = None) -> tuple[pd.Series, dict]:
    method = method or SPLICE_METHOD
    sp = SECTORS[name]
    key = name
    if key not in _BRIDGE_CACHE:
        _BRIDGE_CACHE[key] = sector_bridge(name)
    b = _BRIDGE_CACHE[key]
    ratio = b["factors"][method]
    hist_id = f"sama_pos_m__hist_sector__{sp['hist']}__val"
    h = get(hist_id) * ratio
    p = sum(portal_national(g) for g in sp["w3"])
    assert p.index.min() == SPLICE_SEAM and h.index.max() < SPLICE_SEAM
    y = pd.concat([h[h.index < p.index.min()], p]).asfreq("MS")
    w3_ids = " + ".join(portal_id(PORTAL_NATIONAL_NODE, g) for g in sp["w3"])
    return y, {"hist_id": hist_id, "w3_id": w3_ids, "splice_ratio_w3_over_w1": ratio, "splice_method": method,
               "splice_factors": b["factors"], "r1_2024_se_pct": b["r1_2024_se_pct"]}


def city_monthly(city: str) -> tuple[pd.Series, dict]:
    """City history (2016-2023) + portal grid (2024+), joined without a ratio: the weekly bridge
    gives seam factors of 1.000 +/- noise for cities (AUDIT-B P-7; re-checked in splice.py)."""
    key = city.lower().replace("-", "_").replace("'", "_")
    _assert_city_node(key)
    hist_id = f"sama_pos_m__hist_city__{key}__val"
    w3_id = portal_id(key, "total")
    h, p = get(hist_id), get(w3_id)
    y = pd.concat([h[h.index < p.index.min()], p]).asfreq("MS")
    return y, {"hist_id": hist_id, "w3_id": w3_id, "splice_ratio_w3_over_w1": 1.0, "splice_method": "none (ratio 1)"}


# --------------------------------------------------------------------------- #
# Calendar features (deterministic => known in advance)
# --------------------------------------------------------------------------- #
_DAILY = None


def _block_starts(flag: pd.Series, dates: pd.Series) -> pd.DatetimeIndex:
    f = flag.astype(bool).values
    start = f & ~np.r_[False, f[:-1]]
    return pd.DatetimeIndex(dates.values[start])


def cal_daily() -> pd.DataFrame:
    """Calendar plus mutually exclusive day categories.

    Hijri (as v1): Eid windows = generic rule windows (Eid > last-10 > rest of Ramadan); post-Eid =
    Shawwal 5-14 and pre-Adha = Dhu al-Hijjah 1-8, now counted from the *announced* 1 Shawwal / 1 DhH
    (v1 used Umm al-Qura hijri_day, off by one day in 2015, 2016 and 2018).
    Payday: rule in force (`payday_rule`); weekend-shift flag only under the 27th rule.
    New in v2: observed National/Founding Day, K-12 breaks (non-summer and summer; Eid and ND/FD days
    excluded so categories stay exclusive), official gov-only and bank Eid days beyond the generic window.
    """
    global _DAILY
    if _DAILY is not None:
        return _DAILY
    d = pd.read_parquet(CAL / "cal_daily.parquet")
    d["date"] = pd.to_datetime(d["date"]).astype("datetime64[ns]")
    d = d.sort_values("date").reset_index(drop=True)
    eid_f = d.is_eid_fitr_holiday
    eid_a = d.is_eid_adha_holiday
    eid = eid_f | eid_a
    last10 = d.last_10_nights_ramadan & ~eid_f
    ram_main = d.is_ramadan & ~d.last_10_nights_ramadan & ~eid_f
    # announced anchors: 1 Shawwal = day after the last announced Ramadan day; 1 DhH = first day of
    # the announced first-10 block
    ram_end = pd.DatetimeIndex(d.date[d.is_ramadan & ~d.is_ramadan.shift(-1, fill_value=False)].values)
    shawwal1 = ram_end + pd.Timedelta(days=1)
    dhh1 = _block_starts(d.is_dhul_hijjah_first10, d.date)
    post_eid = pd.Series(False, index=d.index)
    for s1 in shawwal1:
        post_eid |= d.date.between(s1 + pd.Timedelta(days=4), s1 + pd.Timedelta(days=13))
    pre_adha = pd.Series(False, index=d.index)
    for s1 in dhh1:
        pre_adha |= d.date.between(s1, s1 + pd.Timedelta(days=7))
    post_eid &= ~eid_f
    pre_adha &= ~eid_a
    payday = np.where(d.payday_rule == "hijri_25th_approx", d.is_gov_payday_hijri_approx, d.is_gov_payday)
    payday_shift = d.payday_weekend_shift & (d.payday_rule == "gregorian_27th")
    ndfd_obs = d.is_national_day_observed | d.is_founding_day_observed
    ndfd_any = ndfd_obs | d.is_national_day | d.is_founding_day
    summer = d.school_break_name.eq("summer_break").fillna(False)
    school_break = d.is_school_break & ~summer & ~eid & ~ndfd_obs
    summer_break = summer & ~eid
    gov_eid = d.is_eid_fitr_holiday_gov | d.is_eid_adha_holiday_gov
    bank_extra = d.is_bank_holiday & ~eid & ~ndfd_any
    gov_only = gov_eid & ~eid & ~d.is_bank_holiday
    d = d.assign(
        c_ram_main=ram_main.astype(int), c_last10=last10.astype(int), c_eid_fitr=eid_f.astype(int),
        c_post_eid=post_eid.astype(int), c_pre_adha=pre_adha.astype(int), c_eid_adha=eid_a.astype(int),
        c_payday=np.asarray(payday).astype(int), c_weekend=d.is_weekend_ksa.astype(int),
        c_school=d.is_back_to_school_week.astype(int),
        c_natday=d.is_national_day.astype(int), c_founding=d.is_founding_day.astype(int),
        c_natday_obs=d.is_national_day_observed.astype(int), c_founding_obs=d.is_founding_day_observed.astype(int),
        c_payday_shift=payday_shift.astype(int),
        c_school_break=school_break.astype(int), c_summer_break=summer_break.astype(int),
        c_bank_extra=bank_extra.astype(int), c_gov_only_extra=gov_only.astype(int),
    )
    # days on/after the (first) pay date of the Gregorian month = "flush" days inside the month
    d["ym"] = d.date.dt.to_period("M")
    cum = d.groupby("ym").c_payday.cumsum()
    d["c_post_payday"] = (cum > 0).astype(int)
    _DAILY = d
    return d


HIJRI_COLS = ["c_ram_main", "c_last10", "c_eid_fitr", "c_post_eid", "c_pre_adha", "c_eid_adha"]
# Monthly Gregorian group = A7's (Founding Day month dummy). A7v2 first tried the observed National/
# Founding Day share here; it is barely identified monthly (National Day sits in every September, so the
# seasonal terms absorb it) and it made the secondary-panel SARIMAX backtests worse (series beating the
# no-calendar twin 12 -> 9 of 20; Restaurants MASE 0.43 -> 0.62). Observed ND/FD days stay in the weekly
# models (they move between weeks) and as a control in the monthly elasticity regression.
GREG_COLS_M = ["weekend_share", "days_in_month", "founding_in_month"]
PAYDAY_COLS_M = ["n_paydays", "post_payday_share", "payday_shift", "school_share"]
SCHOOL_COLS_M = ["school_break_share", "summer_break_share"]
OFFICIAL_COLS_M = ["gov_only_extra_share", "bank_extra_share"]


def cal_monthly_features() -> pd.DataFrame:
    """Monthly calendar features. Event features are *shares of days in the month*, so a
    log-linear coefficient ~ per-day uplift of event days vs normal days."""
    d = cal_daily()
    g = d.groupby(d.date.dt.to_period("M"))
    f = pd.DataFrame({
        "days_in_month": g.size(),
        "weekend_share": g.c_weekend.mean(),
        "ndfd_obs_share": (g.c_natday_obs.sum() + g.c_founding_obs.sum()) / g.size(),
        "founding_in_month": g.c_founding.max(),
        "n_paydays": g.c_payday.sum(),
        "post_payday_share": g.c_post_payday.mean(),
        "payday_shift": g.c_payday_shift.max(),
        "school_share": g.c_school.mean(),
        "school_break_share": g.c_school_break.mean(),
        "summer_break_share": g.c_summer_break.mean(),
        "gov_only_extra_share": g.c_gov_only_extra.mean(),
        "bank_extra_share": g.c_bank_extra.mean(),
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
    return {"gregorian": GREG_COLS_M, "hijri": hij, "payday": PAYDAY_COLS_M, "school": SCHOOL_COLS_M,
            "official": OFFICIAL_COLS_M}


ABLATIONS = {  # nested; A4 = the required "+school holidays" step; A5 = optional official Eid windows
    "A0_none": [],
    "A1_gregorian": ["gregorian"],
    "A2_+hijri": ["gregorian", "hijri"],
    "A3_+payday": ["gregorian", "hijri", "payday"],
    "A4_+school": ["gregorian", "hijri", "payday", "school"],
    "A5_+official": ["gregorian", "hijri", "payday", "school", "official"],
}
ABLATION_LABEL = {"A0_none": "none", "A1_gregorian": "+Gregorian", "A2_+hijri": "+Hijri/Ramadan",
                  "A3_+payday": "+payday/back-to-school", "A4_+school": "+school holidays",
                  "A5_+official": "+official Eid windows"}


def ablation_cols_m(level: str) -> list[str]:
    g = feature_groups_m()
    return [c for grp in ABLATIONS[level] for c in g[grp]]


def cal_weekly_features(week_starts: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    """Sunday-Saturday weeks (SAMA weekly POS definition). Counts of days."""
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
        "natday_obs": g.c_natday_obs.sum(),
        "founding_obs": g.c_founding_obs.sum(),
        "school_break_days": g.c_school_break.sum(),
        "summer_break_days": g.c_summer_break.sum(),
        "gov_only_extra_days": g.c_gov_only_extra.sum(),
        "bank_extra_days": g.c_bank_extra.sum(),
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
        "gregorian": [f"{t}{k}" for k in range(1, 5) for t in ("sin", "cos")] + ["natday_obs", "founding_obs"],
        "hijri": [c.replace("c_", "") + "_days" for c in HIJRI_COLS],
        "payday": ["has_payday", "post_payday_week", "salary_window_days", "school_days"],
        "school": ["school_break_days", "summer_break_days"],
        "official": ["gov_only_extra_days", "bank_extra_days"],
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
