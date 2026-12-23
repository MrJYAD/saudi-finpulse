"""Shared UI pieces: CSS, number formats, chart cards and the "View SQL / export CSV" drawer."""
from __future__ import annotations

import html
import math
import re
from collections.abc import Iterable

import pandas as pd
import streamlit as st

from . import data

RLI, PDI = "\u2067", "\u2069"


def rtl(s: str) -> str:
    """Isolate an Arabic run so it keeps its order inside left-to-right text (Unicode RLI ... PDI)."""
    return f"{RLI}{s}{PDI}" if s else s


def esc(s) -> str:
    return html.escape("" if s is None else str(s))


def is_num(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v)) and not pd.isna(v)


MINUS = "\u2212"


def _minus(s: str) -> str:
    """Typographic minus sign for displayed numbers (the hyphen-minus reads as a dash next to the "−" used elsewhere)."""
    return s.replace("-", MINUS)


def pct(v, d: int = 1, signed: bool = False) -> str:
    """Fraction -> percent text."""
    if not is_num(v):
        return "n/a"
    return _minus(f"{v * 100:+.{d}f}%" if signed else f"{v * 100:.{d}f}%")


def pct_ci(lo, hi, d: int = 1) -> str:
    if not (is_num(lo) and is_num(hi)):
        return ""
    return _minus(f"[{lo * 100:.{d}f}, {hi * 100:.{d}f}]")


def num(v, d: int = 2, signed: bool = False) -> str:
    if not is_num(v):
        return "n/a"
    return _minus(f"{v:+.{d}f}" if signed else f"{v:.{d}f}")


def ci(lo, hi, d: int = 2) -> str:
    if not (is_num(lo) and is_num(hi)):
        return ""
    return _minus(f"[{lo:.{d}f}, {hi:.{d}f}]")


def n_int(v) -> str:
    return f"{int(v):,}" if is_num(v) else "n/a"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "chart"


CSS = """
<style>
:root{--fp-ink:#16201C;--fp-ink2:#5C6762;--fp-rule:#DCE1DA;--fp-soft:#EEF1EC;--fp-teal:#008463;
--fp-primary:#0A5F4E;--fp-amber:#D08B00;--fp-bronze:#8A5B00;--fp-indigo:#4A3FB0;--fp-lav:#9B91E6;}
.fp-mast{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:2.2rem;align-items:end;
 padding:.4rem 0 .9rem;border-bottom:1px solid var(--fp-rule);margin-bottom:.4rem}
@media (max-width:900px){.fp-mast{grid-template-columns:1fr;gap:.8rem}}
.fp-eyebrow{font:500 .72rem/1.3 'IBM Plex Mono',ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--fp-ink2)}
.fp-eyebrow b{color:var(--fp-primary);font-weight:600}
.fp-title{font-family:'Reem Kufi','IBM Plex Sans Arabic',sans-serif;font-weight:600;color:var(--fp-ink);
 font-size:clamp(1.55rem,2.7vw,2.45rem);line-height:1.12;letter-spacing:-.005em;margin:.35rem 0 .55rem;max-width:26ch}
.fp-title em{font-style:normal;color:var(--fp-primary)}
.fp-lede{color:var(--fp-ink2);font-size:.95rem;line-height:1.55;max-width:62ch;margin:0}
.fp-ar{direction:rtl;text-align:right;font-family:'IBM Plex Sans Arabic',sans-serif}
.fp-ar .fp-title{font-size:clamp(1.25rem,2.1vw,1.85rem);line-height:1.55;max-width:none;margin:.2rem 0 .35rem}
.fp-ar .fp-eyebrow,.fp-tile .k .ar{font-family:'IBM Plex Sans Arabic',sans-serif;letter-spacing:0;text-transform:none;font-size:.8rem}
.fp-ar .fp-lede{max-width:none}
.fp-meta{font:400 .76rem/1.6 'IBM Plex Mono',ui-monospace,monospace;color:var(--fp-ink2);margin-top:.55rem}
.fp-meta span{white-space:nowrap}
.fp-section{display:flex;align-items:baseline;gap:.9rem;flex-wrap:wrap;margin:.2rem 0 .1rem}
.fp-section h3{font-family:'Reem Kufi','IBM Plex Sans Arabic',sans-serif;font-weight:600;font-size:1.3rem;margin:0;color:var(--fp-ink)}
.fp-section .fp-ar{font-size:1.05rem;color:var(--fp-ink2)}
.fp-section p{flex-basis:100%;margin:.15rem 0 0;color:var(--fp-ink2);font-size:.92rem;max-width:80ch}
.fp-tiles{display:grid;grid-template-columns:repeat(var(--fp-cols,4),minmax(0,1fr));gap:.7rem;margin:.2rem 0 .3rem}
@media (max-width:1100px){.fp-tiles{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:820px){.fp-tiles{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:540px){.fp-tiles{grid-template-columns:1fr}}
.fp-tile{border:1px solid var(--fp-rule);border-radius:6px;padding:.75rem .85rem .7rem;background:#fff;position:relative}
.fp-tile:before{content:"";position:absolute;left:0;top:.75rem;bottom:.75rem;width:3px;border-radius:2px;background:var(--fp-accent,var(--fp-teal))}
.fp-tile .k{font:500 .7rem/1.35 'IBM Plex Mono',ui-monospace,monospace;letter-spacing:.06em;text-transform:uppercase;color:var(--fp-ink2)}
.fp-tile .v{font:600 1.65rem/1.15 'IBM Plex Sans Arabic',sans-serif;font-variant-numeric:tabular-nums;color:var(--fp-ink);margin:.3rem 0 .15rem}
.fp-tile .v small{font-size:.9rem;font-weight:500;color:var(--fp-ink2)}
.fp-tile .d{font-size:.82rem;line-height:1.45;color:var(--fp-ink)}
.fp-tile .n{font:400 .72rem/1.5 'IBM Plex Mono',ui-monospace,monospace;color:var(--fp-ink2);margin-top:.35rem}
.fp-table{width:100%;border-collapse:collapse;font-size:.84rem;line-height:1.45}
.fp-table th{text-align:left;font-weight:600;color:var(--fp-ink2);border-bottom:1px solid var(--fp-rule);padding:.4rem .5rem;font-size:.76rem;letter-spacing:.02em}
.fp-table td{border-bottom:1px solid var(--fp-soft);padding:.4rem .5rem;vertical-align:top;color:var(--fp-ink)}
.fp-table td.num,.fp-table th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.fp-table td.mono{font-family:'IBM Plex Mono',ui-monospace,monospace;font-size:.76rem;color:var(--fp-ink2)}
.fp-table td.date{font-family:'IBM Plex Mono',ui-monospace,monospace;font-size:.76rem;color:var(--fp-ink2);white-space:nowrap}
.fp-table td.ar,.fp-table th.ar{direction:rtl;text-align:right;font-family:'IBM Plex Sans Arabic',sans-serif}
.fp-table tr.muted td{color:var(--fp-ink2)}
.fp-table td.link{white-space:nowrap}
.fp-table a{color:var(--fp-primary);text-decoration:underline;text-underline-offset:2px}
.fp-scroll{max-height:440px;overflow:auto;border:1px solid var(--fp-soft);border-radius:6px}
.fp-pill{display:inline-block;padding:.05rem .5rem;border-radius:999px;font:500 .72rem/1.55 'IBM Plex Mono',ui-monospace,monospace;
 border:1px solid var(--fp-rule);color:var(--fp-ink);background:#fff;white-space:nowrap}
.fp-pill.ok{background:#E3F3EC;border-color:#A9D8C4}
.fp-pill.warn{background:#FFF4D6;border-color:#EFCF7A}
.fp-pill.no{background:#F6E1DB;border-color:#E3B2A4}
.fp-key{display:flex;flex-wrap:wrap;gap:.3rem 1.15rem;font-size:.8rem;line-height:1.35;color:var(--fp-ink2);margin:.1rem 0 .15rem}
.fp-key span{display:inline-flex;align-items:center;gap:.42rem}
.fp-key i{display:inline-block;flex:none;font-style:normal}
.fp-key i.sq{width:.9rem;height:.9rem;border-radius:2px;box-shadow:inset 0 0 0 1px rgba(22,32,28,.10);font:600 .5rem/.9rem sans-serif;text-align:center;color:#16201C}
.fp-key i.dot{width:.62rem;height:.62rem;border-radius:50%;box-shadow:0 0 0 2px #fff}
.fp-key i.ln{width:1.25rem;height:0;border-top:2px solid}
.fp-key i.ln.dash{border-top-style:dashed}
.fp-key i.band{width:1.25rem;height:.62rem;border-radius:2px}
.fp-key i.ring{width:.62rem;height:.62rem;border-radius:50%;background:#fff}
.fp-key i.tri{width:0;height:0;border-left:.38rem solid transparent;border-right:.38rem solid transparent;border-bottom:.66rem solid}
.fp-pipe{display:grid;grid-template-columns:minmax(0,1fr) 10.5rem;gap:.55rem .9rem;align-items:stretch;margin:.2rem 0 .3rem}
.fp-pipe .lane{display:grid;grid-template-columns:8.6rem minmax(0,1fr) 9.2rem;gap:.55rem;align-items:center;background:#fff;
 border:1px solid var(--fp-rule);border-left:3px solid var(--lane,var(--fp-teal));border-radius:6px;padding:.55rem .65rem}
.fp-pipe .lab b{display:block;font:600 .74rem/1.3 'IBM Plex Mono',ui-monospace,monospace;letter-spacing:.06em;text-transform:uppercase;color:var(--fp-ink)}
.fp-pipe .lab span{display:block;font-size:.74rem;line-height:1.35;color:var(--fp-ink2);margin-top:.15rem}
.fp-pipe ol{display:flex;flex-wrap:wrap;align-items:center;gap:.3rem .2rem;list-style:none;margin:0;padding:0}
.fp-pipe li{display:flex;align-items:center;gap:.2rem}
.fp-pipe li+li:before,.fp-pipe .out:before{content:"→";color:var(--fp-ink2);font-size:.85rem;margin-right:.15rem}
.fp-pipe .step{border:1px solid var(--fp-rule);border-radius:5px;background:var(--fp-soft);padding:.3rem .5rem;font-size:.8rem;line-height:1.3;color:var(--fp-ink)}
.fp-pipe .step small,.fp-pipe .out small,.fp-pipe .space small{display:block;font-size:.72rem;color:var(--fp-ink2)}
.fp-pipe .out{display:flex;align-items:center;font-size:.8rem;line-height:1.3;font-weight:600;color:var(--fp-ink)}
.fp-pipe .out div{border:1px solid var(--fp-ink2);border-radius:5px;padding:.3rem .5rem;background:#fff}
.fp-pipe .space{grid-column:2;grid-row:1 / span 3;display:flex;flex-direction:column;justify-content:center;border-radius:6px;
 background:var(--fp-primary);color:#fff;padding:.8rem .85rem;font-weight:600;font-size:.9rem;line-height:1.35}
.fp-pipe .space small{color:#D3EBE1;font-weight:400;margin-top:.3rem}
@media (max-width:980px){.fp-pipe{grid-template-columns:1fr}.fp-pipe .space{grid-column:1;grid-row:auto}
 .fp-pipe .lane{grid-template-columns:1fr}}
.fp-mono{font-family:'IBM Plex Mono',ui-monospace,monospace;font-size:.76rem;color:var(--fp-ink2);white-space:nowrap}
.fp-note{font-size:.82rem;color:var(--fp-ink2);line-height:1.5;margin:.25rem 0 0}
.fp-note b{color:var(--fp-ink)}
.fp-foot{border-top:1px solid var(--fp-rule);margin-top:1.4rem;padding-top:.7rem;font:400 .74rem/1.6 'IBM Plex Mono',ui-monospace,monospace;color:var(--fp-ink2)}
.fp-hs{overflow-x:auto}
@media (max-width:820px){[class*="st-key-wide_"]{overflow-x:auto;overflow-y:hidden}
 [class*="st-key-wide_"] [data-testid="stEChartsChart"]{min-width:760px}
 .fp-hs .fp-table,.fp-scroll .fp-table{min-width:660px}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>
"""


def inject_css() -> None:
    st.html(CSS)


def section(title: str, ar: str | None = None, lede: str | None = None) -> None:
    parts = [f"<h3>{esc(title)}</h3>"]
    if ar:
        parts.append(f'<span class="fp-ar" dir="rtl" lang="ar">{esc(ar)}</span>')
    if lede:
        parts.append(f"<p>{lede}</p>")
    st.html(f'<div class="fp-section">{"".join(parts)}</div>')


def tiles(items: Iterable[dict], cols: int | None = None) -> None:
    """items: dicts with k (label), k_ar (optional Arabic label), v (value html), d (reading), n (n / source), accent (hex)."""
    items = list(items)
    cells = []
    for it in items:
        accent = it.get("accent")
        style = f' style="--fp-accent:{accent}"' if accent else ""
        ar = f' · <span class="ar" dir="rtl" lang="ar">{esc(it["k_ar"])}</span>' if it.get("k_ar") else ""
        cells.append(
            f'<div class="fp-tile"{style}><div class="k">{esc(it["k"])}{ar}</div>'
            f'<div class="v">{it["v"]}</div><div class="d">{it.get("d", "")}</div>'
            f'<div class="n">{it.get("n", "")}</div></div>'
        )
    n = cols or min(len(items), 5)
    st.html(f'<div class="fp-tiles" style="--fp-cols:{n}">{"".join(cells)}</div>')


LRI = "\u2066"
_ISO_RUN = re.compile(r"\d{4}-\d{2}-\d{2}(?:\.\.\d{4}-\d{2}-\d{2})?")


def ltr_dates(s: str) -> str:
    """Isolate ISO dates and date ranges (Unicode LRI ... PDI) so they keep their order inside Arabic text."""
    return _ISO_RUN.sub(lambda m: f"{LRI}{m.group(0)}{PDI}", s or "")


def legend_html(items: Iterable[dict]) -> str:
    """items: dicts from charts.legend(): label, color, shape (dot, ring, tri, line, dash, band, square, outline), optional icon."""
    spans = []
    for it in items:
        shape, color = it.get("shape", "square"), it["color"]
        if shape in ("line", "dash"):
            sw = f'<i class="ln{" dash" if shape == "dash" else ""}" style="border-top-color:{color}"></i>'
        elif shape == "dot":
            sw = f'<i class="dot" style="background:{color}"></i>'
        elif shape == "ring":
            sw = f'<i class="ring" style="box-shadow:inset 0 0 0 2px {color}"></i>'
        elif shape == "tri":
            sw = f'<i class="tri" style="border-bottom-color:{color}"></i>'
        elif shape == "band":
            sw = f'<i class="band" style="background:{color}"></i>'
        elif shape == "outline":
            sw = f'<i class="sq" style="background:transparent;box-shadow:inset 0 0 0 1.5px {color}"></i>'
        else:
            sw = f'<i class="sq" style="background:{color}">{esc(it.get("icon", ""))}</i>'
        spans.append(f"<span>{sw}{esc(it['label'])}</span>")
    return f'<div class="fp-key">{"".join(spans)}</div>'


def _dense(spec: dict) -> bool:
    """Heatmaps and charts with long category labels need more width than a phone gives them."""
    grid = spec.get("grid")
    if isinstance(grid, dict) and grid.get("left", 0) >= 150:
        return True
    return any(isinstance(s, dict) and s.get("type") == "heatmap" for s in spec.get("series", []))


def echart(spec: dict, *, height: int, key: str, alt: str) -> None:
    """Draw an ECharts spec; its "_legend" items are drawn above it as HTML (ECharts' own legend stays hidden).

    Dense charts sit in a container that scrolls sideways on narrow screens (CSS: .st-key-wide_*)."""
    spec = dict(spec)
    items = spec.pop("_legend", None)
    if items:
        st.html(legend_html(items))
    spec["legend"] = {"show": False}
    if _dense(spec):
        with st.container(key=f"wide_{key}"):
            st.echarts_chart(spec, height=height, key=key, alt=alt)
    else:
        st.echarts_chart(spec, height=height, key=key, alt=alt)


def note(text_html: str) -> None:
    st.html(f'<p class="fp-note">{text_html}</p>')


LINK_PREFIXES = ("https://laws.boe.gov.sa/",)  # the only outside pages this Space links to (official law pages)


def link(url, text: str) -> str:
    """An outside link that opens in a new tab, or the plain escaped text if the URL is not an allowed https page."""
    u = "" if url is None or (isinstance(url, float) and math.isnan(url)) else str(url)
    if not u.startswith(LINK_PREFIXES) or any(ch in u for ch in "\"'<> "):
        return esc(text)
    return f'<a href="{esc(u)}" target="_blank" rel="noopener noreferrer">{esc(text)}</a>'


def html_table(df: pd.DataFrame, cols: list[tuple[str, str, str]], *, scroll: bool = False, muted_col: str | None = None) -> None:
    """cols: (column, header, css class: '', 'num', 'ar', 'mono', 'date', 'pill' or 'link:<url column>'). Values are escaped;
    a 'link:' column shows its text as a link to the URL in the named column (official law pages only); a 'pill'
    value 'ok|text', 'warn|text' or 'no|text' shows the text in a status pill."""
    head = "".join(f'<th class="{c.split(":")[0]}"{" dir=rtl" if c == "ar" else ""}>{esc(h)}</th>' for _, h, c in cols)
    rows = []
    for _, r in df.iterrows():
        tr_cls = ' class="muted"' if muted_col and bool(r.get(muted_col)) else ""
        tds = []
        for col, _, c in cols:
            v = r[col]
            v = "" if v is None or (isinstance(v, float) and math.isnan(v)) else v
            if c.startswith("link:"):
                tds.append(f'<td class="link">{link(r[c.split(":", 1)[1]], v)}</td>')
                continue
            if c == "pill":
                kind, _, label = str(v).partition("|")
                kind = kind if kind in ("ok", "warn", "no") else ""
                tds.append(f'<td><span class="fp-pill {kind}">{esc(label or kind)}</span></td>' if v != "" else "<td></td>")
                continue
            attrs = ' dir="rtl" lang="ar"' if c == "ar" else ""
            tds.append(f'<td class="{c}"{attrs}>{esc(v)}</td>')
        rows.append(f"<tr{tr_cls}>{''.join(tds)}</tr>")
    body = f'<table class="fp-table"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    st.html(f'<div class="fp-scroll">{body}</div>' if scroll else f'<div class="fp-hs">{body}</div>')


# ---------------------------------------------------------------- drawer


@st.dialog("View SQL / export CSV", width="large", position="right", icon=":material/data_object:")
def _drawer(title: str, sql: str, marts: tuple[str, ...], n_text: str) -> None:
    st.markdown(f"**{title}**")
    st.caption(n_text)
    df = data.q(sql)
    st.markdown("**Query behind this chart**")
    st.code(sql.strip(), language="sql", wrap_lines=True)
    st.download_button(
        f"Chart rows as CSV ({len(df):,} rows)",
        data=lambda: df.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"finpulse-{slug(title)}.csv",
        mime="text/csv",
        on_click="ignore",
        icon=":material/download:",
        key=f"dl_rows_{slug(title)}",
    )
    for m in marts:
        meta = data.table_meta(m)
        st.divider()
        st.markdown(f"**Source table** · `{m}`")
        if meta.get("duckdb_view_sql"):
            st.caption("DuckDB view definition, as stored in the project's finpulse.duckdb (paths relative to the project):")
            st.code(meta["duckdb_view_sql"], language="sql", wrap_lines=True)
        else:
            st.caption(meta.get("derivation", "Derived table"))
        st.caption("This Space registers the same name over its slimmed Parquet copy, in an in-memory DuckDB:")
        st.code(data.space_view_sql(m), language="sql", wrap_lines=True)
        dropped = meta.get("dropped_columns") or {}
        if dropped:
            st.caption("Columns removed for the Space: " + "; ".join(f"`{c}` ({why})" for c, why in dropped.items()))
        st.download_button(
            f"Whole table as CSV ({meta['rows']:,} rows × {len(meta['columns'])} columns)",
            data=lambda m=m: data.table_csv(m),
            file_name=f"{m}.csv",
            mime="text/csv",
            on_click="ignore",
            icon=":material/table_view:",
            key=f"dl_mart_{slug(title)}_{m}",
        )


def _open_drawer(title: str, sql: str, marts: tuple[str, ...], n_text: str) -> None:
    _drawer(title, sql, marts, n_text)


def chart_card(title: str, *, key: str, sql: str, marts: Iterable[str], n: str, help: str | None = None):
    """A card whose header carries the n and the drawer button. Use as a context manager."""
    marts = tuple(marts)
    for m in marts:
        data.table_name(m)  # fail early on a typo
    card = st.card(title, caption=n, help=help, key=f"card_{key}")
    with card.header_extras:
        st.button(
            "SQL / CSV",
            key=f"sql_{key}",
            icon=":material/data_object:",
            type="tertiary",
            help="View SQL / export CSV",
            on_click=_open_drawer,
            args=(title, sql, marts, n),
        )
    return card
