"""Weighted X length of each post in reports/x-drafts.md (twitter-text v3: code points in the light ranges count 1,
everything else 2; a URL counts 23). Prints posts over 276 (room for '1/7' numbering)."""
import re, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
LIGHT = [(0, 4351), (8192, 8205), (8208, 8223), (8242, 8247)]
def weight(s):
    s = s.replace("[LINK]", "x" * 23)
    return sum(1 if any(a <= ord(c) <= b for a, b in LIGHT) else 2 for c in s)
text = Path("reports/x-drafts.md").read_text(encoding="utf-8")
for thread in re.split(r"^## ", text, flags=re.M)[1:]:
    name = thread.splitlines()[0]
    posts = re.split(r"^\*\*(\d)/7\*\*\s*$", thread, flags=re.M)
    for i in range(1, len(posts), 2):
        body = posts[i + 1].strip()
        w = weight(body)
        print(f"{name[:16]:16s} {posts[i]}/7 weighted {w:3d} {'OVER' if w > 276 else 'ok'}")
