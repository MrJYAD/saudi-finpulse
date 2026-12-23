import re, sys
path = sys.argv[1]
txt = open(path, encoding="utf-8").read()
body = re.sub(r"^---\n.*?\n---\n", "", txt, flags=re.S)
lines = body.split("\n")
prose = [l for l in lines if l.strip() and not l.startswith("[CHART:") and not l.startswith("[PENDING")]
words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'%,.\-]*", " ".join(prose))
print("words (body, excl. chart markers/placeholder/front matter):", len(words))
print("reading minutes @238 wpm: %.1f" % (len(words) / 238))
# passive voice heuristic
pas = re.compile(r"\b(am|is|are|was|were|be|been|being)\s+(\w+ed|built|made|shown|seen|done|given|taken|kept|held|set|read|found|run|written|drawn)\b", re.I)
for i, l in enumerate(body.split("\n"), 1):
    for m in pas.finditer(l):
        print("passive?", i, m.group(0))
# sentence lengths per paragraph
def sents(p):
    p = re.sub(r"\(([^)]*)\)", lambda m: "(" + m.group(1).replace(". ", "; ") + ")", p)
    parts = re.split(r'(?<=[.!?])["”]?\s+(?=[A-Z0-9"“(])', p)
    return [s for s in parts if s.strip()]
print()
for l in body.split("\n"):
    if not l.strip() or l.startswith(("#", "[CHART", "[PENDING", "- The", "- Code", "---")):
        continue
    ss = sents(l.lstrip("- "))
    lens = [len(s.split()) for s in ss]
    flag = ""
    for a, b, c in zip(lens, lens[1:], lens[2:]):
        if max(a, b, c) - min(a, b, c) <= 3:
            flag = "  <-- 3 similar lengths"
    print(lens, "| ends:", ss[-1][-60:] if ss else "", flag)
