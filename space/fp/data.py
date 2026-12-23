"""Data layer: an in-memory DuckDB over the Parquet files in ``data/``.

No DuckDB file is opened or written. Every chart runs a SQL query against views named exactly
like the project's ``finpulse.duckdb`` views, and the drawer shows that query verbatim.

All SQL in this app is written by the app itself; nothing typed by a visitor reaches a query.
Table names are checked against the manifest and a strict identifier pattern before use.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

APP_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = APP_DIR / "data"
_LOCK = threading.Lock()
_IDENT = re.compile(r"^(?:mart|space)_[a-z0-9_]+$")


@st.cache_resource(show_spinner=False)
def manifest() -> dict:
    return json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))


def table_name(name: str) -> str:
    """Return ``name`` if it is a known table with a safe identifier, else raise."""
    if not _IDENT.match(name) or name not in manifest()["tables"]:
        raise KeyError(f"unknown table: {name!r}")
    return name


def lit(value: str, allowed) -> str:
    """A SQL string literal for a value picked from a fixed list of options (never free text)."""
    if value not in set(allowed):
        raise ValueError(f"value not among the allowed options: {value!r}")
    return "'" + str(value).replace("'", "''") + "'"


def space_view_sql(name: str) -> str:
    name = table_name(name)
    return "CREATE VIEW " + name + " AS SELECT * FROM read_parquet('data/" + name + ".parquet');"


@st.cache_resource(show_spinner=False)
def _connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(
        ":memory:",
        config={
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "threads": 2,
            # relative paths in the views resolve against the app folder, whatever the working directory
            "file_search_path": APP_DIR.as_posix(),
        },
    )
    for name in manifest()["tables"]:
        con.execute(space_view_sql(name))
    return con


@st.cache_data(show_spinner=False, max_entries=512)
def q(sql: str) -> pd.DataFrame:
    """Run one of the app's own read-only queries; results are cached per SQL text."""
    with _LOCK:
        cur = _connection().cursor()
    try:
        return cur.execute(sql).df()
    finally:
        cur.close()


@st.cache_data(show_spinner=False, max_entries=64)
def table_csv(name: str) -> bytes:
    """The whole (slimmed) mart as CSV, UTF-8 with BOM so spreadsheet apps keep the Arabic."""
    df = q("SELECT * FROM " + table_name(name))
    return df.to_csv(index=False).encode("utf-8-sig")


def table_meta(name: str) -> dict:
    return manifest()["tables"][table_name(name)]
