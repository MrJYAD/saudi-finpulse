import sys, re
sys.stdout.reconfigure(encoding="utf-8")
def load(p, prefix_strip=""):
    d = {}
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if not line: continue
        h, f = line.split(None, 1)
        f = f.lstrip("*").replace("\\", "/")
        f = re.sub(r"^(\./|forecast/)", "", f)
        d[f] = h
    return d
a, b = load(sys.argv[1]), load(sys.argv[2])
for f in sorted(set(a) | set(b)):
    s = "same" if a.get(f) == b.get(f) else ("only_in_1" if f not in b else "only_in_2" if f not in a else "DIFF")
    print(f"{s:10s} {f}")
