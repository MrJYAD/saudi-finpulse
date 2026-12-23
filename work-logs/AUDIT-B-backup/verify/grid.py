"""AUDIT-B independent HTML table reader (stdlib html.parser), not using tidy_portal."""
from html.parser import HTMLParser
import re, html as H

class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []; self.depth = 0; self.cur = None; self.row = None; self.cell = None; self.span = 1
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.tables.append({"cls": a.get("class", ""), "rows": []}); self.cur = self.tables[-1]
        elif tag == "tr" and self.cur is not None:
            self.row = []; self.cur["rows"].append(self.row)
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []; self.span = int(a.get("colspan", "1") or 1); self.tag = tag
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append((self.tag, re.sub(r"\s+", " ", "".join(self.cell)).strip(), self.span)); self.cell = None
        elif tag == "tr":
            self.row = None
    def handle_data(self, d):
        if self.cell is not None: self.cell.append(d)

def read(path):
    t = open(path, encoding="utf-8").read()
    p = Tables(); p.feed(t)
    return t, [x for x in p.tables if "rgMasterTable" in x["cls"]]
