import sys, re
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
a = Path(sys.argv[1]); b = Path(sys.argv[2])
uuid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
for f in sorted(a.glob("*.html")):
    x, y = f.read_text(encoding="utf-8"), (b / f.name).read_text(encoding="utf-8")
    print(f.name, "identical after masking plotly div UUIDs:", uuid.sub("U", x) == uuid.sub("U", y), "| n uuids:", len(set(uuid.findall(x))))
