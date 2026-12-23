import sys, re
sys.stdout.reconfigure(encoding="utf-8")
import duckdb, pandas as pd, pyarrow.parquet as pq
from pathlib import Path
R = Path(r".")
con = duckdb.connect(str(R / "finpulse.duckdb"), read_only=True)
v = con.execute("select view_name, sql from duckdb_views() where not internal order by 1").fetchall()
bad = [n for n, s in v if "/_v1/" in s or "\\_v1\\" in s]
print("views:", len(v), "| referencing _v1:", bad)
for n, s in v:
    files = re.findall(r"'([^']+\.parquet)'", s)
    if "forecast/" in s:
        nv = con.execute(f"select count(*) from {n}").fetchone()[0]
        nf = sum(pq.ParquetFile(f).metadata.num_rows for f in files)
        print(f"{n:30s} view rows={nv:>8} file rows={nf:>8} {'OK' if nv == nf else 'MISMATCH'} files={len(files)}")
old = duckdb.connect(str(R / "work-logs" / "AUDIT-E-backup" / "finpulse.duckdb.pre-AUDIT-E"), read_only=True)
ov = {n for (n,) in old.execute("select view_name from duckdb_views() where not internal").fetchall()}
nv = {n for n, _ in v}
print("added views:", sorted(nv - ov), "| removed views:", sorted(ov - nv))
