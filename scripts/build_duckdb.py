"""Create finpulse.duckdb as VIEWs over Parquet under data/processed/**.

View name = parquet stem (e.g. cal_daily). Shards named part-*.parquet / part_*.parquet are unioned into one
view named after their parent directory.
Missing / unreadable files are skipped with a message. Re-runnable (views are replaced).
Usage: .venv\Scripts\python.exe scripts\build_duckdb.py [--db path] [--root path]
"""
import argparse
import re
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]


def safe(name: str) -> str:
    return re.sub(r"\W+", "_", name).strip("_").lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "finpulse.duckdb"))
    ap.add_argument("--root", default=str(ROOT / "data" / "processed"))
    a = ap.parse_args()
    root = Path(a.root)
    con = duckdb.connect(a.db)
    views, skipped = {}, []
    if not root.exists():
        print(f"[warn] {root} does not exist; nothing to register")
    else:
        # view name = file stem; sharded files (part-*.parquet / part_*.parquet) -> view named after parent dir
        for f in sorted(root.rglob("*.parquet")):
            # A7v2: archive/backup folders whose name starts with '_' (e.g. forecast/_v1) are not views; their
            # files share stems with the live outputs and would otherwise be silently UNION-ed into them.
            if any(part.startswith("_") for part in f.relative_to(root).parts[:-1]):
                continue
            name = safe(f.parent.name) if re.match(r"part[-_]", f.stem) else safe(f.stem)
            views.setdefault(name, []).append(f)    # collapse: a view name that maps to a single file uses that file; many files -> glob list
    collisions = {n: fs for n, fs in views.items() if len(fs) > 1 and not all(re.match(r"part[-_]", f.stem) for f in fs)}
    for name, files in collisions.items():  # AUDIT-C D-C8: never union unrelated files that share a stem
        print(f"[error] view '{name}' would union unrelated files: {[f.as_posix() for f in files]} -> not created")
        con.execute(f"DROP VIEW IF EXISTS {name}")
        views.pop(name)
        skipped.append((name, "stem collision"))
    for name, files in views.items():
        paths = [p.as_posix() for p in files]
        lst = "[" + ", ".join("'" + p.replace("'", "''") + "'" for p in paths) + "]"
        try:
            con.execute(f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM read_parquet({lst}, union_by_name=true)")
            con.execute(f"SELECT 1 FROM {name} LIMIT 1")  # validate readable
            print(f"[ok]   {name:30s} <- {len(paths)} file(s)")
        except Exception as e:  # skip gracefully
            con.execute(f"DROP VIEW IF EXISTS {name}")
            skipped.append((name, str(e).splitlines()[0]))
            print(f"[skip] {name}: {skipped[-1][1]}")
    con.close()
    print(f"done: {len(views) - len(skipped) + len(collisions)} views, {len(skipped)} skipped -> {a.db}")
    return 1 if collisions else 0


if __name__ == "__main__":
    sys.exit(main())

