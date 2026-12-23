"""ModelScope only: the Studio stores large Parquet files as Git LFS pointers.
Replace any pointer in ./data with the real file from the public dataset imjyad/saudi-finpulse-stats."""
from pathlib import Path
import urllib.request

_BASE = ("https://www.modelscope.ai/api/v1/datasets/imjyad/saudi-finpulse-stats/repo"
         "?Revision=master&FilePath=data/")
_DATA = Path(__file__).resolve().parent / "data"

for f in sorted(_DATA.glob("*.parquet")):
    with f.open("rb") as fh:
        head = fh.read(4)
    if head == b"PAR1":
        continue
    tmp = f.with_suffix(".part")
    with urllib.request.urlopen(_BASE + f.name, timeout=60) as r, tmp.open("wb") as out:
        out.write(r.read())
    with tmp.open("rb") as fh:
        ok = fh.read(4) == b"PAR1"
    if ok:
        tmp.replace(f)
    else:
        tmp.unlink(missing_ok=True)
