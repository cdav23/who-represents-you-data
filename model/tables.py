"""Tiny stdlib HTML table reader (handles rowspan/colspan) for Wikipedia wikitables."""
import html as _html
import re
from html.parser import HTMLParser


class _T(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack = [], []
        self.skip = 0

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag in ("style", "script") or (tag == "sup" and "reference" in (a.get("class") or "")):
            self.skip += 1
        if tag == "span" and "sortkey" in (a.get("class") or "") or (a.get("style") or "").replace(" ", "").startswith("display:none"):
            if tag == "span":
                self.skip += 1
                self._skipspan = getattr(self, "_skipspan", 0) + 1
        if tag == "table":
            self.stack.append({"cls": a.get("class") or "", "rows": [], "row": None, "cell": None})
        if not self.stack:
            return
        t = self.stack[-1]
        if tag == "tr":
            t["row"] = []
        elif tag in ("td", "th") and t["row"] is not None:
            t["cell"] = {"txt": [], "rs": int(re.sub(r"\D", "", a.get("rowspan") or "1") or 1),
                         "cs": int(re.sub(r"\D", "", a.get("colspan") or "1") or 1), "th": tag == "th"}
        elif tag == "br" and t["cell"] is not None:
            t["cell"]["txt"].append(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "script") or tag == "sup":
            if self.skip and tag != "sup" or (tag == "sup" and self.skip):
                self.skip = max(0, self.skip - 1)
        if tag == "span" and getattr(self, "_skipspan", 0):
            self._skipspan -= 1
            self.skip = max(0, self.skip - 1)
        if not self.stack:
            return
        t = self.stack[-1]
        if tag in ("td", "th") and t["cell"] is not None and t["row"] is not None:
            c = t["cell"]
            c["txt"] = re.sub(r"\s+", " ", "".join(c["txt"])).strip()
            t["row"].append(c)
            t["cell"] = None
        elif tag == "tr" and t["row"] is not None:
            t["rows"].append(t["row"])
            t["row"] = None
        elif tag == "table":
            self.tables.append(self.stack.pop())

    def handle_data(self, d):
        if self.skip or not self.stack:
            return
        t = self.stack[-1]
        if t["cell"] is not None:
            t["cell"]["txt"].append(d)


def tables(page_html, cls="wikitable"):
    p = _T()
    p.feed(page_html)
    out = []
    for t in p.tables:
        if cls not in t["cls"]:
            continue
        grid, carry = [], {}
        for row in t["rows"]:
            r, ci, cells = [], 0, list(row)
            while cells or ci in carry:
                if ci in carry:
                    txt, left = carry[ci]
                    r.append(txt)
                    if left > 1:
                        carry[ci] = (txt, left - 1)
                    else:
                        del carry[ci]
                    ci += 1
                    continue
                c = cells.pop(0)
                for k in range(c["cs"]):
                    r.append(c["txt"])
                    if c["rs"] > 1:
                        carry[ci] = (c["txt"], c["rs"] - 1)
                    ci += 1
            grid.append(r)
        out.append(grid)
    return out
