"""ECharts option builders. JSON only (no JS callbacks); data goes in dataset.source where ECharts allows it.

Mark specs follow the dataviz skill: 2px lines, >= 8px markers with a surface ring, thin CI whiskers,
dashed 1.5px reference lines in secondary ink with a name, hairline grid, one value axis per plot.

Layout is deterministic: label margins are computed here from the label text (calibrated against
IBM Plex Sans Arabic in the browser) and legends are drawn as HTML by ui.echart() from the private
"_legend" key. ECharts would otherwise size them from text measured before the web font loads, which
clips long axis labels and makes legend items overlap.
"""
from __future__ import annotations

import math

import pandas as pd

from . import tokens as T

AXIS_PX = 11.25  # theme axis-label size (0.75rem at baseFontSize 15)

_NARROW = set("iljI.,:;'|!·")
_SEMI = set("()[]ftr-/ ")
_WIDE = set("MW%&@mw")


def _em(ch: str) -> float:
    if ch in _NARROW:
        return 0.25
    if ch in _SEMI:
        return 0.33
    if ch in _WIDE:
        return 0.84
    if ch.isdigit():
        return 0.60
    if ch.isupper():
        return 0.66
    return 0.54


def text_px(s, size: float = AXIS_PX) -> float:
    """Width estimate of a label in px (within -1%..+4% of the browser's measurement)."""
    return sum(_em(c) for c in str(s)) * size


def cat_left(labels, size: float = AXIS_PX, pad: int = 18) -> int:
    """Left grid margin that fits the longest category label plus the axis-label margin."""
    widest = max((text_px(s, size) for s in labels), default=0.0)
    return int(math.ceil(widest * 1.05 + pad))


def rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def legend(label: str, color: str, shape: str = "dot", icon: str = "") -> dict:
    """One HTML legend item. shape: dot, ring, tri, line, dash, band, square, outline."""
    return {"label": label, "color": color, "shape": shape, "icon": icon}


def _finite(*vals) -> bool:
    return all(v is not None and not (isinstance(v, float) and math.isnan(v)) and not pd.isna(v) for v in vals)


def _extent(values, pad: float = 0.04, include_zero: bool = False, floor=None, ceil=None):
    vals = [float(v) for v in values if _finite(v)]
    if not vals:
        return 0.0, 1.0
    lo, hi = min(vals), max(vals)
    if include_zero:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    span = (hi - lo) or abs(hi) or 1.0
    # pad away from the data, but never across zero when zero is the natural edge (shares, MASE, F1)
    lo = lo if (include_zero and lo == 0.0) else lo - span * pad
    hi = hi if (include_zero and hi == 0.0) else hi + span * pad
    if floor is not None:
        lo = max(lo, floor)
    if ceil is not None:
        hi = min(hi, ceil)
    return lo, hi


def nice_ticks(lo: float, hi: float, target: int = 6) -> tuple[float, float, float]:
    """Round an extent out to a 1/2/2.5/5 x 10^k step so the end labels are round numbers."""
    span = hi - lo
    if span <= 0:
        span = abs(hi) or 1.0
    mag = 10 ** math.floor(math.log10(span / target))
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if span / step <= target + 1:
            break
    lo_n = math.floor(lo / step + 1e-9) * step
    hi_n = math.ceil(hi / step - 1e-9) * step
    return round(lo_n, 10), round(hi_n, 10), round(step, 10)


def _value_axis(lo: float, hi: float, *, name: str, fmt: str | None, fixed: bool = False) -> dict:
    ax = {"type": "value", "name": name, "nameLocation": "middle", "nameGap": 26,
          "splitLine": {"lineStyle": {"color": T.GRID}}}
    if fixed:
        ax["min"], ax["max"] = lo, hi
    else:
        ax["min"], ax["max"], ax["interval"] = nice_ticks(lo, hi)
    if fmt:
        ax["axisLabel"] = {"formatter": fmt}
    return ax


def _cat_grid(cats, *, top: int, bottom: int, right: int = 28, size: float = AXIS_PX) -> dict:
    return {"left": cat_left(cats, size), "right": right, "top": top, "bottom": bottom, "outerBoundsMode": "none"}


def _ref_line(x=None, y=None, label: str = "", position: str = "end") -> dict:
    point = {"xAxis": x} if x is not None else {"yAxis": y}
    return {
        "silent": True,
        "symbol": "none",
        "lineStyle": {"type": "dashed", "width": 1.5, "color": T.INK_2},
        "label": {"formatter": label, "position": position, "color": T.INK_2, "fontSize": 11},
        "data": [point],
    }


def _ci_lines(rows: list[tuple], width: float = 2.0, z: int = 2) -> dict:
    """rows: (lo, hi, category, color) for horizontal whiskers on a category y-axis."""
    data = [
        {"coords": [[float(lo), cat], [float(hi), cat]], "lineStyle": {"color": color}}
        for lo, hi, cat, color in rows
        if _finite(lo, hi)
    ]
    return {
        "type": "lines",
        "coordinateSystem": "cartesian2d",
        "polyline": False,
        "silent": True,
        "z": z,
        "lineStyle": {"width": width, "opacity": 0.85, "curveness": 0},
        "tooltip": {"show": False},
        "data": data,
    }


def _cat_y(cats: list[str]) -> dict:
    return {"type": "category", "data": cats, "inverse": True, "axisTick": {"show": False}, "axisLine": {"show": False},
            "axisLabel": {"color": T.INK, "interval": 0}}


def dot_ci(
    df: pd.DataFrame,
    *,
    cat: str,
    val: str,
    lo: str,
    hi: str,
    tips: list[str],
    group: str | None = None,
    groups: list[tuple[str, str, str]] | None = None,
    color: str = T.TEAL,
    ref: float | None = None,
    ref_label: str = "",
    x_name: str = "",
    x_fmt: str | None = "percent",
    include_zero: bool = True,
    x_min: float | None = None,
    x_max: float | None = None,
    log: bool = False,
    log_base: int = 10,
    hollow: tuple[str, ...] = (),
) -> dict:
    """Horizontal dot + CI plot. df rows are drawn top to bottom in the given order.

    groups: (value in `group` column, legend label, color). tips: tooltip line columns (preformatted text).
    hollow: group values drawn as rings (a second estimate of the same quantity, e.g. another label source).
    """
    df = df.reset_index(drop=True)
    cats = [str(c) for c in df[cat].tolist()]
    if groups is None:
        groups = [("__all__", "", color)]
        df = df.assign(__g="__all__")
        group = "__g"
    color_of = {g: c for g, _, c in groups}
    whiskers = [(r[lo], r[hi], str(r[cat]), color_of.get(r[group], color)) for _, r in df.iterrows()]
    lo_x, hi_x = _extent(list(df[lo]) + list(df[hi]) + list(df[val]) + ([ref] if ref is not None else []), include_zero=include_zero and not log)
    fixed = x_min is not None or x_max is not None
    if x_min is not None:
        lo_x = x_min
    if x_max is not None:
        hi_x = x_max
    datasets = [{"source": df}]
    series = [_ci_lines(whiskers)]
    for i, (g, label, c) in enumerate(groups):
        datasets.append({"transform": {"type": "filter", "config": {"dimension": group, "=": g}}})
        ring = g in hollow
        s = {
            "type": "scatter",
            "name": label or None,
            "datasetIndex": i + 1,
            "encode": {"x": val, "y": cat},
            "symbolSize": 9 if ring else 10,
            "z": 4,
            "itemStyle": ({"color": "#FFFFFF", "borderColor": c, "borderWidth": 2, "opacity": 1} if ring
                          else {"color": c, "borderColor": "#FFFFFF", "borderWidth": 2, "opacity": 1}),
            "emphasis": {"scale": 1.3},
        }
        if i == 0 and ref is not None:
            s["markLine"] = _ref_line(x=ref, label=ref_label, position="start")
        series.append(s)
    template = "<b>{@" + cat + "}</b>" + "".join("<br/>{@" + t + "}" for t in tips)
    if log:
        x_axis = {"type": "log", "logBase": log_base, "min": lo_x, "max": hi_x, "name": x_name, "nameLocation": "middle", "nameGap": 26,
                  "splitLine": {"lineStyle": {"color": T.GRID}}}
    else:
        x_axis = _value_axis(lo_x, hi_x, name=x_name, fmt=x_fmt, fixed=fixed)
    spec = {
        "dataset": datasets,
        "tooltip": {"trigger": "item", "formatter": template},
        "grid": _cat_grid(cats, top=24 if ref is not None else 10, bottom=46 if x_name else 28),
        "xAxis": x_axis,
        "yAxis": _cat_y(cats),
        "series": series,
    }
    if len(groups) > 1:
        spec["_legend"] = [legend(lbl, c, "ring" if g in hollow else "dot") for g, lbl, c in groups if lbl]
    return spec


def log2_extent(values, pad: int = 0) -> tuple[float, float]:
    """Powers of 2 that bracket the finite positive values (for odds-ratio axes on a base-2 log scale)."""
    vals = [float(v) for v in values if _finite(v) and float(v) > 0]
    if not vals:
        return 0.5, 2.0
    return 2.0 ** (math.floor(math.log2(min(vals))) - pad), 2.0 ** (math.ceil(math.log2(max(vals))) + pad)


def stacked_share(df: pd.DataFrame, *, cat: str, segments: list[dict], x_name: str = "") -> dict:
    """100% stacked horizontal bars, rows top to bottom in df order (dataviz: thin bars, a 2px surface gap
    between segments, a rounded data end, shares printed inside the segments that are wide enough).

    segments: dicts with col (share 0..1), label (legend), color, text (column of in-bar labels, '' hides one),
    text_color (ink or white, chosen for the fill) and tip (column with the tooltip line)."""
    df = df.reset_index(drop=True)
    cats = [str(c) for c in df[cat]]
    last = len(segments) - 1
    series = []
    for i, sg in enumerate(segments):
        series.append({
            "type": "bar", "name": sg["label"], "stack": "share", "encode": {"x": sg["col"], "y": cat},
            "barWidth": 14,
            "itemStyle": {"color": sg["color"], "borderColor": "#FFFFFF", "borderWidth": 1,
                          "borderRadius": [0, 4, 4, 0] if i == last else 0},
            "label": {"show": True, "position": "inside", "formatter": "{@" + sg["text"] + "}",
                      "color": sg["text_color"], "fontSize": 10, "textBorderWidth": 0},
            "tooltip": {"formatter": "<b>{@" + cat + "}</b><br/>{@" + sg["tip"] + "}"},
        })
    return {
        "dataset": {"source": df},
        "tooltip": {"trigger": "item"},
        "grid": _cat_grid(cats, top=6, bottom=46 if x_name else 28),
        "xAxis": {"type": "value", "min": 0, "max": 1, "interval": 0.25, "name": x_name, "nameLocation": "middle",
                  "nameGap": 26, "axisLabel": {"formatter": "percent"}, "splitLine": {"lineStyle": {"color": T.GRID}}},
        "yAxis": _cat_y(cats),
        "series": series,
        "_legend": [legend(sg["label"], sg["color"], "square") for sg in segments],
    }


def alert_weeks(
    df: pd.DataFrame,
    *,
    x: str,
    y: str,
    base: str,
    lo: str,
    hi: str,
    raw: str,
    fdr: str,
    mark_areas: list | None = None,
    y_name: str = "",
) -> dict:
    """Weekly early-warning chart: observed rate (ink), the app's own baseline (dashed), the range expected if nothing
    changed (grey band, stacked hidden base + width), raw alerts (amber dots) and FDR alerts (red triangles), with
    untested weeks shaded. raw / fdr: columns holding the observed rate on alert weeks and null elsewhere."""
    src = df.copy()
    src["band_width"] = src[hi] - src[lo]
    band = {"type": "line", "stack": "band", "stackStrategy": "all", "showSymbol": False, "symbol": "none",
            "lineStyle": {"width": 0}, "tooltip": {"show": False}, "silent": True, "connectNulls": False}
    series = [
        {**band, "encode": {"x": x, "y": lo}},
        {**band, "encode": {"x": x, "y": "band_width"}, "areaStyle": {"color": T.INK_2, "opacity": 0.14}},
        {"type": "line", "name": "Baseline", "encode": {"x": x, "y": base}, "showSymbol": False, "symbol": "none",
         "connectNulls": False, "lineStyle": {"width": 1.5, "type": "dashed", "color": T.INK_2},
         "itemStyle": {"color": T.INK_2}, "z": 2},
        {"type": "line", "name": "Observed", "encode": {"x": x, "y": y}, "showSymbol": False, "symbol": "circle",
         "symbolSize": 8, "connectNulls": False, "lineStyle": {"width": 2, "color": T.INK}, "itemStyle": {"color": T.INK},
         "z": 3},
        {"type": "scatter", "name": "Raw alert", "encode": {"x": x, "y": raw}, "symbol": "circle", "symbolSize": 10,
         "itemStyle": {"color": T.STATUS_AMBER, "borderColor": "#FFFFFF", "borderWidth": 2}, "z": 4},
        {"type": "scatter", "name": "FDR alert", "encode": {"x": x, "y": fdr}, "symbol": "triangle", "symbolSize": 14,
         "itemStyle": {"color": T.STATUS_RED, "borderColor": "#FFFFFF", "borderWidth": 1.5}, "z": 5},
    ]
    if mark_areas:
        series[3]["markArea"] = {"silent": True, "data": mark_areas}
    return {
        "dataset": {"source": src},
        "tooltip": {"trigger": "axis", "valueFormatter": "percent"},
        "grid": {"left": 58, "right": 24, "top": 30 if y_name else 14, "bottom": 28, "outerBoundsMode": "none"},
        "xAxis": {"type": "time", "axisLabel": {"hideOverlap": True}},
        "yAxis": {"type": "value", "min": 0, "name": y_name, "nameTextStyle": {"align": "left"},
                  "axisLabel": {"formatter": "percent"}, "splitLine": {"lineStyle": {"color": T.GRID}}},
        "series": series,
    }


def heatmap(
    df: pd.DataFrame,
    *,
    x: str,
    y: str,
    value: str,
    label: str,
    tips: list[str],
    x_order: list[str],
    y_order: list[str],
    colors: list[str] | None = None,
    vmin: float = 0.0,
    vmax: float = 1.0,
    pieces: list[dict] | None = None,
    x_rotate: int = 0,
    label_size: int = 11,
    title_cat: str | None = None,
    extra_cols: list[str] | None = None,
) -> dict:
    """Category x category heatmap with a printed label in every cell (ink text; the ramp stops where ink stays legible).

    pieces (categorical cells) become an HTML legend; a continuous ramp has no on-chart scale (the cells carry values).
    """
    cols = [x, y, value] + [c for c in [label] + tips + (extra_cols or []) if c not in (x, y, value)]
    src = df[cols].reset_index(drop=True)
    if pieces:
        vm = {"type": "piecewise", "dimension": 2, "pieces": [{k: p[k] for k in ("value", "label", "color")} for p in pieces],
              "show": False, "seriesIndex": 0}
    else:
        vm = {"type": "continuous", "dimension": 2, "min": vmin, "max": vmax, "inRange": {"color": colors or T.SEQ[:6]},
              "show": False, "seriesIndex": 0}
    head = "<b>{@" + (title_cat or y) + "}</b>"
    template = head + "".join("<br/>{@" + t + "}" for t in tips)
    widest_x = max((text_px(s, 11) for s in x_order), default=0.0)
    if x_rotate:
        r = math.radians(x_rotate)
        top = int(math.ceil(widest_x * math.sin(r) + 11 * math.cos(r))) + 16
    else:
        top = 26
    spec = {
        "dataset": {"source": src},
        "tooltip": {"trigger": "item", "formatter": template},
        "grid": {"left": cat_left(y_order, 11), "right": 12, "top": top, "bottom": 6, "outerBoundsMode": "none"},
        "xAxis": {
            "type": "category",
            "data": x_order,
            "position": "top",
            "axisTick": {"show": False},
            "axisLine": {"show": False},
            "axisLabel": {"interval": 0, "rotate": x_rotate, "color": T.INK, "fontSize": 11, "hideOverlap": False},
            "splitArea": {"show": False},
        },
        "yAxis": {
            "type": "category",
            "data": y_order,
            "inverse": True,
            "axisTick": {"show": False},
            "axisLine": {"show": False},
            "axisLabel": {"color": T.INK, "fontSize": 11, "hideOverlap": False, "interval": 0},
        },
        "visualMap": vm,
        "series": [
            {
                "type": "heatmap",
                "encode": {"x": x, "y": y},
                "label": {
                    "show": True,
                    "formatter": "{@" + label + "}",
                    "color": T.INK,
                    "fontSize": label_size,
                },
                "itemStyle": {"borderColor": T.PAPER, "borderWidth": 2, "borderRadius": 2},
                "emphasis": {"itemStyle": {"borderColor": T.INK, "borderWidth": 1}},
            }
        ],
    }
    if pieces:
        spec["_legend"] = [legend(p["label"], p["color"], "square", p.get("icon", "")) for p in pieces]
    return spec


def heatmap_height(spec: dict, n_rows: int, row_px: int = 26) -> int:
    """Chart height that gives each heatmap row `row_px` pixels plus the grid margins."""
    g = spec["grid"]
    return int(g["top"] + n_rows * row_px + g["bottom"] + 6)


def _line_shape(e: dict) -> str:
    return "dash" if (e.get("lineStyle") or {}).get("type") == "dashed" else "line"


def _line_color(e: dict) -> str:
    return (e.get("lineStyle") or {}).get("color") or (e.get("itemStyle") or {}).get("color") or T.INK


def line_band(
    df: pd.DataFrame,
    *,
    x: str,
    y: str,
    lo: str,
    hi: str,
    name: str,
    color: str = T.TEAL,
    y_fmt: str = "percent",
    y_name: str = "",
    extra: list[dict] | None = None,
    mark_areas: list[dict] | None = None,
    band_label: str = "95% CI",
    extra_legend: list[dict] | None = None,
) -> dict:
    """Time series with a translucent CI band (stacked hidden base + width), plus optional extra line series."""
    src = df.copy()
    src["ci_width"] = src[hi] - src[lo]
    band = {"type": "line", "stack": "ci", "stackStrategy": "all", "showSymbol": False, "symbol": "none",
            "lineStyle": {"width": 0}, "tooltip": {"show": False}, "silent": True, "name": band_label}
    series = [
        {**band, "encode": {"x": x, "y": lo}},
        {**band, "encode": {"x": x, "y": "ci_width"}, "areaStyle": {"color": color, "opacity": 0.14}},
        {"type": "line", "name": name, "encode": {"x": x, "y": y, "tooltip": [y, lo, hi]}, "showSymbol": False,
         "symbol": "circle", "symbolSize": 8, "lineStyle": {"width": 2, "color": color}, "itemStyle": {"color": color}, "z": 3},
    ]
    if mark_areas:
        series[2]["markArea"] = {"silent": True, "data": mark_areas}
    for e in extra or []:
        series.append(e)
    items = [legend(name, color, "line"), legend(band_label, rgba(color, 0.18), "band")]
    items += [legend(e["name"], _line_color(e), _line_shape(e)) for e in extra or [] if e.get("name")]
    items += extra_legend or []
    return {
        "dataset": {"source": src},
        "tooltip": {"trigger": "axis", "valueFormatter": y_fmt},
        "grid": {"left": 58, "right": 24, "top": 30 if y_name else 14, "bottom": 28, "outerBoundsMode": "none"},
        "xAxis": {"type": "time", "axisLabel": {"hideOverlap": True}},
        "yAxis": {"type": "value", "name": y_name, "nameTextStyle": {"align": "left"}, "axisLabel": {"formatter": y_fmt},
                  "splitLine": {"lineStyle": {"color": T.GRID}}},
        "series": series,
        "_legend": items,
    }


SANKEY_GAP = 14  # >= label height, so labels of thin neighbouring nodes cannot overlap


def sankey_height(n_side: int, total: float, px_per_unit: float = 0.8) -> int:
    return max(420, int(40 + (n_side - 1) * SANKEY_GAP + total * px_per_unit))


def sankey(nodes: list[dict], links: list[dict], right_label_px: int = 170) -> dict:
    return {
        "tooltip": {"trigger": "item", "formatter": "{b}<br/>{c} verified reviews"},
        "series": [
            {
                "type": "sankey",
                "left": 4,
                "right": right_label_px,
                "top": 8,
                "bottom": 8,
                "nodeWidth": 12,
                "nodeGap": SANKEY_GAP,
                "nodeAlign": "justify",
                "layoutIterations": 64,
                "draggable": False,
                "emphasis": {"focus": "adjacency"},
                "label": {"color": T.INK, "fontSize": 11},
                "lineStyle": {"color": "source", "opacity": 0.32, "curveness": 0.5},
                "itemStyle": {"borderWidth": 0},
                "data": nodes,
                "links": links,
            }
        ],
    }


def range_bars(
    df: pd.DataFrame,
    *,
    cat: str,
    lo: str,
    hi: str,
    mid: str,
    mid_lo: str,
    mid_hi: str,
    sign_col: str,
    tips: list[str],
    x_name: str,
) -> dict:
    """Reading range (thick bar) + typical reading (dot) + its 95% CI (thin whisker), colored by sign."""
    df = df.reset_index(drop=True)
    cats = [str(c) for c in df[cat]]
    col = {"up": T.DIV_POS, "down": T.DIV_NEG, "ns": T.CONTEXT}
    thick = {
        "type": "lines", "coordinateSystem": "cartesian2d", "silent": True, "z": 1, "tooltip": {"show": False},
        "lineStyle": {"width": 9, "opacity": 0.35, "cap": "round"},
        "data": [{"coords": [[float(r[lo]), str(r[cat])], [float(r[hi]), str(r[cat])]], "lineStyle": {"color": col[r[sign_col]]}}
                 for _, r in df.iterrows() if _finite(r[lo], r[hi])],
    }
    thin = _ci_lines([(r[mid_lo], r[mid_hi], str(r[cat]), col[r[sign_col]]) for _, r in df.iterrows()], width=1.5, z=2)
    lo_x, hi_x = _extent(list(df[lo]) + list(df[hi]) + list(df[mid_lo]) + list(df[mid_hi]), include_zero=True)
    datasets = [{"source": df}]
    series = [thick, thin]
    labels = {"up": "Rise (95% CI above 0)", "down": "Drop (95% CI below 0)", "ns": "Not distinguishable from 0"}
    for i, key in enumerate(["up", "down", "ns"]):
        datasets.append({"transform": {"type": "filter", "config": {"dimension": sign_col, "=": key}}})
        s = {"type": "scatter", "name": labels[key], "datasetIndex": i + 1, "encode": {"x": mid, "y": cat}, "symbolSize": 10, "z": 4,
             "itemStyle": {"color": col[key], "borderColor": "#FFFFFF", "borderWidth": 2}}
        if i == 0:
            s["markLine"] = _ref_line(x=0, label="0", position="start")
        series.append(s)
    template = "<b>{@" + cat + "}</b>" + "".join("<br/>{@" + t + "}" for t in tips)
    present = set(df[sign_col])
    items = [legend(labels[k], col[k], "dot") for k in ("up", "down", "ns") if k in present]
    items += [legend("Range of the three readings", rgba(T.INK_2, 0.30), "band"),
              legend("95% CI of the typical reading", T.INK_2, "line")]
    return {
        "dataset": datasets,
        "tooltip": {"trigger": "item", "formatter": template},
        "grid": _cat_grid(cats, top=24, bottom=46),
        "xAxis": _value_axis(lo_x, hi_x, name=x_name, fmt="{value}%"),
        "yAxis": _cat_y(cats),
        "series": series,
        "_legend": items,
    }


def dumbbell(
    df: pd.DataFrame,
    *,
    cat: str,
    a: str,
    b: str,
    a_label: str,
    b_label: str,
    tips: list[str],
    a_color: str = T.CONTEXT,
    b_color: str = T.TEAL,
    x_name: str = "",
    x_fmt: str | None = None,
    ref: float | None = None,
    ref_label: str = "",
    b_lo: str | None = None,
    b_hi: str | None = None,
    x_min: float | None = None,
    x_max: float | None = None,
) -> dict:
    """Two dots per row joined by a hairline: a (reference, grey) -> b (result). Optional CI whisker on b."""
    df = df.reset_index(drop=True)
    cats = [str(c) for c in df[cat]]
    joins = {
        "type": "lines", "coordinateSystem": "cartesian2d", "silent": True, "z": 1, "tooltip": {"show": False},
        "lineStyle": {"width": 1.5, "color": T.AXIS, "opacity": 1},
        "data": [{"coords": [[float(r[a]), str(r[cat])], [float(r[b]), str(r[cat])]]} for _, r in df.iterrows() if _finite(r[a], r[b])],
    }
    series = [joins]
    vals = list(df[a]) + list(df[b]) + ([ref] if ref is not None else [])
    if b_lo and b_hi:
        series.append(_ci_lines([(r[b_lo], r[b_hi], str(r[cat]), b_color) for _, r in df.iterrows()], width=2, z=2))
        vals += list(df[b_lo]) + list(df[b_hi])
    lo_x, hi_x = _extent(vals, include_zero=True)
    fixed = x_min is not None or x_max is not None
    if x_min is not None:
        lo_x = x_min
    if x_max is not None:
        hi_x = x_max
    template = "<b>{@" + cat + "}</b>" + "".join("<br/>{@" + t + "}" for t in tips)
    for col, label, color, z in ((a, a_label, a_color, 3), (b, b_label, b_color, 4)):
        s = {"type": "scatter", "name": label, "encode": {"x": col, "y": cat}, "symbolSize": 10, "z": z,
             "itemStyle": {"color": color, "borderColor": "#FFFFFF", "borderWidth": 2}}
        series.append(s)
    if ref is not None:
        series[-1]["markLine"] = _ref_line(x=ref, label=ref_label, position="start")
    return {
        "dataset": {"source": df},
        "tooltip": {"trigger": "item", "formatter": template},
        "grid": _cat_grid(cats, top=24 if ref is not None else 10, bottom=46 if x_name else 28),
        "xAxis": _value_axis(lo_x, hi_x, name=x_name, fmt=x_fmt, fixed=fixed),
        "yAxis": _cat_y(cats),
        "series": series,
        "_legend": [legend(a_label, a_color, "dot"), legend(b_label, b_color, "dot")],
    }


def reliability(
    df: pd.DataFrame,
    *,
    group: str,
    groups: list[tuple[str, str, str]],
    x: str,
    y: str,
    lo: str,
    hi: str,
    tips: list[str],
    title_col: str,
    x_name: str,
    y_name: str,
) -> dict:
    """Reliability diagram: one line + dots per group (accuracy against mean confidence, bins in confidence order),
    a vertical CI whisker per bin, and the dashed diagonal where confidence = accuracy.

    groups: (value in `group`, legend label, color), drawn in order (the last one on top). Both axes share one
    range, rounded out to 0.1 from the lowest dot or whisker, so the diagonal runs corner to corner."""
    df = df.reset_index(drop=True)
    floor = min(float(df[[x, y, lo]].min().min()), 0.9)
    lo_ax = max(0.0, math.floor(floor * 10 + 1e-9) / 10)
    color_of = {g: c for g, _, c in groups}
    whiskers = {
        "type": "lines", "coordinateSystem": "cartesian2d", "polyline": False, "silent": True, "z": 2,
        "tooltip": {"show": False}, "lineStyle": {"width": 1.5, "opacity": 0.55, "curveness": 0},
        "data": [{"coords": [[float(r[x]), float(r[lo])], [float(r[x]), float(r[hi])]],
                  "lineStyle": {"color": color_of.get(r[group], T.INK_2)}}
                 for _, r in df.iterrows() if _finite(r[x], r[lo], r[hi])],
    }
    datasets = [{"source": df}]
    series = [whiskers]
    for i, (g, label, c) in enumerate(groups):
        datasets.append({"transform": {"type": "filter", "config": {"dimension": group, "=": g}}})
        s = {"type": "line", "name": label, "datasetIndex": i + 1, "encode": {"x": x, "y": y},
             "showSymbol": True, "symbol": "circle", "symbolSize": 9, "z": 3 + i,
             "lineStyle": {"width": 2, "color": c}, "itemStyle": {"color": c, "borderColor": "#FFFFFF", "borderWidth": 2},
             "emphasis": {"scale": 1.3}}
        if i == 0:
            # named in the HTML legend, not on the line: an on-line label collides with the dots that sit on the diagonal
            s["markLine"] = {"silent": True, "symbol": "none", "z": 1, "name": "confidence = accuracy",
                             "lineStyle": {"type": "dashed", "width": 1.5, "color": T.INK_2},
                             "label": {"show": False, "formatter": "confidence = accuracy"},
                             "data": [[{"coord": [lo_ax, lo_ax]}, {"coord": [1.0, 1.0]}]]}
        series.append(s)
    template = "<b>{@" + title_col + "}</b>" + "".join("<br/>{@" + t + "}" for t in tips)
    axis = {"type": "value", "min": lo_ax, "max": 1.0, "splitLine": {"lineStyle": {"color": T.GRID}},
            "axisLabel": {"formatter": "{value}"}}
    return {
        "dataset": datasets,
        "tooltip": {"trigger": "item", "formatter": template},
        "grid": {"left": 44, "right": 20, "top": 30, "bottom": 46, "outerBoundsMode": "none"},
        "xAxis": {**axis, "name": x_name, "nameLocation": "middle", "nameGap": 26},
        "yAxis": {**axis, "name": y_name, "nameTextStyle": {"align": "left"}},
        "series": series,
        "_legend": [legend(label, c, "dot") for _, label, c in groups]
                   + [legend("Confidence = accuracy", T.INK_2, "dash"), legend("95% interval of a bin's accuracy", T.INK_2, "line")],
    }


def runs(flags: list[bool], xs: list[str], ends: list[str] | None = None) -> list[tuple[str, str]]:
    """Contiguous True runs -> (first x, last x). With `ends` (each period's exclusive end), a run ends where its
    last period ends, so a one-period run still has a width on a time axis."""
    ends = ends or xs
    out, start, prev = [], None, None
    for f, x, e in zip(flags, xs, ends):
        if f and start is None:
            start = x
        if not f and start is not None:
            out.append((start, prev))
            start = None
        prev = e
    if start is not None:
        out.append((start, prev))
    return out


def band_areas(spans: list[tuple[str, str]], color: str, opacity: float = 0.10) -> list:
    return [[{"xAxis": s, "itemStyle": {"color": color, "opacity": opacity}}, {"xAxis": e}] for s, e in spans]


def fan(df: pd.DataFrame, *, x: str, mark_areas: list | None = None, area_legend: dict | None = None, y_name: str = "SAR mn") -> dict:
    """Actuals (ink) + forecast median with 80% and 95% bands (stacked hidden base + width)."""
    src = df.copy()
    src["w95"] = src["p975"] - src["p025"]
    src["w80"] = src["p90"] - src["p10"]
    base = {"type": "line", "stackStrategy": "all", "showSymbol": False, "symbol": "none", "lineStyle": {"width": 0},
            "tooltip": {"show": False}, "silent": True}
    series = [
        {**base, "name": "95% interval", "stack": "b95", "encode": {"x": x, "y": "p025"}},
        {**base, "name": "95% interval", "stack": "b95", "encode": {"x": x, "y": "w95"}, "areaStyle": {"color": T.TEAL, "opacity": 0.12}},
        {**base, "name": "80% interval", "stack": "b80", "encode": {"x": x, "y": "p10"}},
        {**base, "name": "80% interval", "stack": "b80", "encode": {"x": x, "y": "w80"}, "areaStyle": {"color": T.TEAL, "opacity": 0.24}},
        {"type": "line", "name": "Forecast median", "encode": {"x": x, "y": "p50", "tooltip": ["p50", "p10", "p90", "p025", "p975"]},
         "showSymbol": False, "symbolSize": 8, "lineStyle": {"width": 2, "color": T.TEAL, "type": "dashed"},
         "itemStyle": {"color": T.TEAL}, "z": 3},
        {"type": "line", "name": "Actual", "encode": {"x": x, "y": "y_actual"}, "showSymbol": False, "symbolSize": 8,
         "lineStyle": {"width": 2, "color": T.INK}, "itemStyle": {"color": T.INK}, "z": 4},
    ]
    if mark_areas:
        series[-1]["markArea"] = {"silent": True, "data": mark_areas}
    items = [legend("Actual", T.INK, "line"), legend("Forecast median", T.TEAL, "dash"),
             legend("80% interval", rgba(T.TEAL, 0.33), "band"), legend("95% interval", rgba(T.TEAL, 0.12), "band")]
    if area_legend:
        items.append(area_legend)
    return {
        "dataset": {"source": src},
        "tooltip": {"trigger": "axis", "valueFormatter": "%,.0f"},
        "grid": {"left": 58, "right": 24, "top": 30, "bottom": 28, "outerBoundsMode": "none"},
        "xAxis": {"type": "time", "axisLabel": {"hideOverlap": True}},
        "yAxis": {"type": "value", "name": y_name, "scale": True, "nameTextStyle": {"align": "left"},
                  "splitLine": {"lineStyle": {"color": T.GRID}}, "axisLabel": {"formatter": "compact"}},
        "series": series,
        "_legend": items,
    }
