"""Client for the SAMA Open Data Portal (SharePoint/ASP.NET WebForms + Telerik RadTreeView).
Selects tree columns, a frequency and a date range, then triggers the 'Export (Excel)' postback.
Usage as module: Portal(cid).select(predicate) ; .export(freq, start, end) -> bytes
"""
import re, json, html, time
import requests
from html.parser import HTMLParser

BASE = "https://www.sama.gov.sa/en-US/Publications/EconomicReports/Pages/report.aspx"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}

class _Tree(HTMLParser):
    """Parse the RadTreeView <ul class=rtUL>/<li class=rtLI> markup into nested [text, children] nodes."""
    def __init__(self):
        super().__init__(); self.root = {"t": "ROOT", "c": []}; self.stack = [self.root]; self.intext = False; self.cur = None; self.in_tree = False; self.depth_ul = 0
    def handle_starttag(self, tag, attrs):
        a = dict(attrs); cls = a.get("class", "") or ""
        if tag == "div" and "RadTreeView" in cls and "RadTreeView_" in cls:
            self.in_tree = True
        if not self.in_tree: return
        if tag == "li" and "rtLI" in cls:
            n = {"t": "", "c": []}; self.stack[-1]["c"].append(n); self.stack.append(n)
        if tag == "span" and "rtText" in cls:
            self.intext = True; self.buf = ""
    def handle_endtag(self, tag):
        if not self.in_tree: return
        if tag == "span" and self.intext:
            self.intext = False; self.stack[-1]["t"] = self.buf.strip()
        if tag == "li" and len(self.stack) > 1: self.stack.pop()
    def handle_data(self, d):
        if self.intext: self.buf += d

class Portal:
    def __init__(self, cid, delay=1.5):
        self.s = requests.Session(); self.s.headers.update(UA); self.cid = cid; self.delay = delay
        self.url = f"{BASE}?cid={cid}"
        self.load()
    @staticmethod
    def _retry(fn, n=5):
        for i in range(n):
            try: return fn()
            except requests.exceptions.RequestException as e:
                if i == n - 1: raise
                time.sleep(10 * (i + 1))
    def load(self):
        r = self._retry(lambda: self.s.get(self.url, timeout=90)); r.raise_for_status()
        self.html = r.text
        p = _Tree(); p.feed(self.html); self.root = p.root["c"]
        # the tree markup nests the first-level LI directly under ROOT; the outermost LI is the whole tree root
        self.fields = self._fields()
        pre = re.search(r'name="(ctl00\$ctl\d+\$g_[0-9a-f_]+\$ctl00)\$btnGenerate"', self.html)
        self.prefix = pre.group(1)
        self.tree_id = re.search(r'name="(ctl00_ctl\d+_g_[0-9a-f_]+_ctl00_RadTreeView1_ClientState)"', self.html).group(1)
    def _fields(self):
        f = {}
        for m in re.finditer(r'<input\b[^>]*>', self.html):
            s = m.group(0)
            nm = re.search(r'\bname="([^"]*)"', s); ty = (re.search(r'\btype="([^"]*)"', s) or [0, "text"])[1] if re.search(r'\btype="', s) else "text"
            if not nm or ty in ("submit", "image", "button", "radio", "checkbox") or "disabled" in s.split(">")[0] and ty != "hidden": continue
            v = re.search(r'\bvalue="([^"]*)"', s)
            f[nm.group(1)] = html.unescape(v.group(1)) if v else ""
        return f
    def walk(self):
        """yield (index_path 'a:b:c', [texts])"""
        def rec(nodes, path, names):
            for i, n in enumerate(nodes):
                p = path + [i]; nm = names + [n["t"]]
                yield ":".join(map(str, p)), nm, not n["c"]
                yield from rec(n["c"], p, nm)
        yield from rec(self.root, [], [])
    def select(self, pred):
        """pred(names_list) -> bool applied on leaf nodes. returns checked path list"""
        return [p for p, nm, leaf in self.walk() if leaf and pred(nm)]
    def post(self, checked, freq, start=None, end=None, button="btnGenerate", rtype="1"):
        pf = self.prefix
        data = dict(self.fields)
        data[self.tree_id] = json.dumps({"expandedNodes": [], "collapsedNodes": [], "logEntries": [], "selectedNodes": [], "checkedNodes": checked, "scrollPosition": 0})
        data[pf + "$rblReportType"] = rtype
        data[pf + "$rblFrequency"] = freq
        if freq in ("A",): fr, to = "txtYearPickerFrom", "txtYearPickerTo"
        else: fr, to = "txtMonthYearPickerFrom", "txtMonthYearPickerTo"
        if start: data[pf + "$" + fr] = start[0]; data[pf + "$hdnStart"] = start[1]
        if end: data[pf + "$" + to] = end[0]; data[pf + "$hdnEnd"] = end[1]
        data[f"{pf}${button}"] = {"btnGenerate": "Display", "btnExportExcelMultiSheet": "Export (Excel)"}[button]
        time.sleep(self.delay)
        return self._retry(lambda: self.s.post(self.url, data=data, timeout=300))

    # ---- wizard flow --------------------------------------------------------------
    def wizard_post(self, checked, command, index, active_after, extra=None, button=None):
        """Emulate a RadWizard Next/Finish postback (command: 0 Previous,1 Next,2 Finish) or a button click."""
        pf = self.prefix
        data = dict(self.fields)
        data[self.tree_id] = json.dumps({"expandedNodes": [], "collapsedNodes": [], "logEntries": [], "selectedNodes": [], "checkedNodes": checked, "scrollPosition": 0})
        wiz_id = self.tree_id.replace("RadTreeView1", "RadWizard1")
        data[wiz_id] = json.dumps({"activeIndex": active_after, "progressPercent": 0, "changeLog": []})
        data.update(extra or {})
        if button:
            data[f"{pf}${button}"] = {"btnGenerate": "Display", "btnExportExcelMultiSheet": "Export (Excel)"}[button]
            data["__EVENTTARGET"] = ""; data["__EVENTARGUMENT"] = ""
        else:
            data["__EVENTTARGET"] = pf + "$RadWizard1"
            data["__EVENTARGUMENT"] = json.dumps({"index": index, "type": command}, separators=(",", ":"))
        time.sleep(self.delay)
        r = self._retry(lambda: self.s.post(self.url, data=data, timeout=300))
        self.html = r.text; self.fields = self._fields()
        return r
