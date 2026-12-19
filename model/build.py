"""Who Represents You feed: one JSON per state with every officeholder the app shows.

Sources (no keys):
  Congress       unitedstates.github.io/congress-legislators (legislators-current.json)
  Legislatures   data.openstates.org/people/current/<st>.csv
  Statewide      Wikipedia tables: governors, lieutenant governors, attorneys general, secretaries of state
  Elections      elections.json in this folder (hand-kept dates) + computed November general elections
If a source fails, the previous file's section is kept so one bad night never blanks a state.
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

from tables import tables

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "feed")
UA = {"User-Agent": "who-represents-you-feed/1.0 (+https://github.com/cdav23/who-represents-you-data)"}

STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
          "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
          "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
          "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
          "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
          "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
          "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
          "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
          "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
          "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia"}
BY_NAME = {v: k for k, v in STATES.items()}


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return urllib.request.urlopen(req, timeout=90).read()
        except Exception as e:
            print("fetch failed", url, e, flush=True)
            time.sleep(10 * (i + 1))
    return None


def fold(s):
    s = (s or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().strip()


def party(p):
    p = (p or "").lower()
    if p.startswith("democrat"):
        return "D"
    if p.startswith("republican"):
        return "R"
    if "independent" in p or "nonpartisan" in p:
        return "I"
    if "libertarian" in p:
        return "L"
    if "green" in p:
        return "G"
    if "progressive" in p:
        return "P"
    return p[:1].upper() if p else ""


def year(s):
    m = re.findall(r"(\d{4})", s or "")
    return int(m[0]) if m else None


def short_name(full):
    """'Donald G. Davis' -> 'DONALD DAVIS'-style: drop middle initials and suffix commas."""
    s = fold(full)
    s = re.sub(r"\s+[A-Z]\.(?=\s)", "", s)
    s = re.sub(r",?\s+(Jr\.?|Sr\.?|II|III|IV)$", r" \1", s)
    return re.sub(r"\s+", " ", s).strip()


# ---------------- Congress ----------------
def congress():
    raw = get("https://unitedstates.github.io/congress-legislators/legislators-current.json")
    if not raw:
        return None
    out = {}
    for p in json.loads(raw):
        ts = p["terms"]
        last = ts[-1]
        since = last["start"]
        for t in reversed(ts[:-1]):
            if t["type"] == last["type"] and t["state"] == last["state"]:
                since = t["start"]
            else:
                break
        nm = p["name"]
        wiki = re.sub(r"\s*\(.*\)\s*$", "", (p.get("id") or {}).get("wikipedia") or "").strip()
        first = nm.get("nickname") or nm["first"]
        m = re.search(r"\((.+?)\)", first)
        first = m.group(1) if m else first
        name = fold(wiki) if wiki and nm["last"].split()[-1] in wiki else fold(first + " " + nm["last"] + ((" " + nm["suffix"]) if nm.get("suffix") else ""))
        rec = {"n": name, "p": party(last.get("party")), "since": int(since[:4]), "to": int(last["end"][:4]),
               "to_m": int(last["end"][5:7]), "ph": last.get("phone") or ""}
        st = out.setdefault(last["state"], {"sen": [], "house": {}})
        if last["type"] == "sen":
            st["sen"].append(rec)
        else:
            st["house"][str(last.get("district", 0))] = rec
    for st in out.values():
        st["sen"].sort(key=lambda r: (r["to"], r["n"]))
    return out


# ---------------- Legislatures ----------------
def legislature(st):
    raw = get("https://data.openstates.org/people/current/%s.csv" % st.lower())
    if not raw:
        return None
    up, lo = {}, {}
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace"))):
        ch = r.get("current_chamber")
        d = fold(r.get("current_district") or "")
        rec = {"n": short_name(r.get("name") or (r.get("given_name", "") + " " + r.get("family_name", ""))),
               "p": party(r.get("current_party"))}
        if ch in ("upper", "legislature"):
            up.setdefault(d, []).append(rec)
        elif ch == "lower":
            lo.setdefault(d, []).append(rec)
    return {"up": up, "lo": lo} if (up or lo) else None


# ---------------- Statewide (Wikipedia) ----------------
def wp(page):
    q = urllib.parse.urlencode({"action": "parse", "page": page, "prop": "text", "format": "json", "redirects": 1})
    raw = get("https://en.wikipedia.org/w/api.php?" + q)
    if not raw:
        return None
    d = json.loads(raw)
    return tables(d["parse"]["text"]["*"]) if "parse" in d else None


def col(hdr, *names):
    for n in names:
        for i, h in enumerate(hdr):
            if h.lower().startswith(n.lower()):
                return i
    return None


APPOINTED_AG = {"AK", "HI", "NH", "NJ", "TN", "WY", "ME"}


def clean_person(s):
    s = re.sub(r"\(.*?\)|\[.*?\]", "", s or "")
    s = re.sub(r"\b(Acting|Interim)\b", "", s)
    return short_name(s)


def statewide():
    out = {}
    loaded = set()

    def put(st, key, rec):
        out.setdefault(st, {})[key] = rec

    # governors: first table, Party header spans a color cell + the name
    t = wp("List_of_current_United_States_governors")
    if t:
        loaded.add("gov")
        g = t[0]
        h = g[0]
        ni, ps, ts, te = col(h, "Governor"), [i for i, x in enumerate(h) if x == "Party"], col(h, "Term start"), col(h, "Term end")
        for r in g[1:]:
            st = BY_NAME.get(re.sub(r"\s*\(.*", "", r[0]).strip())
            if not st or len(r) <= max(ni, te):
                continue
            pv = next((r[i] for i in reversed(ps) if i < len(r) and r[i]), "")
            put(st, "gov", {"n": clean_person(r[ni]), "p": party(pv), "since": year(r[ts]), "to": year(r[te]), "dec": "December" in r[ts]})
    t = wp("List_of_current_United_States_lieutenant_governors")
    if t:
        loaded.add("ltg")
        g = t[0]
        h = g[0]
        ni, pi, ts, te = col(h, "Name"), col(h, "Party"), col(h, "Term start"), col(h, "Term end")
        for r in g[1:]:
            st = BY_NAME.get(re.sub(r"\s*\(.*", "", r[0]).strip())
            if st and len(r) > max(ni, te) and r[ni]:
                put(st, "ltg", {"n": clean_person(r[ni]), "p": party(r[pi]), "since": year(r[ts]), "to": year(r[te])})
    t = wp("State_attorney_general")
    if t:
        loaded.add("ag")
        g = t[0]
        h = g[0]
        ni, si, pi, ts, te = col(h, "Name"), col(h, "State"), col(h, "Party"), col(h, "Start"), col(h, "Term end")
        for r in g[1:]:
            st = BY_NAME.get((r[si] if si is not None and len(r) > si else "").strip())
            if st and r[ni] and st not in APPOINTED_AG:
                put(st, "ag", {"n": clean_person(r[ni]), "p": party(r[pi]), "since": year(r[ts]), "up": year(r[te]) if te is not None and len(r) > te else None})
    t = wp("Secretary_of_state_(U.S._state_government)")
    if t:
        loaded.add("sos")
        g = t[0]
        h = g[0]
        ni, si, pi, ts, ti, ty = col(h, "Name"), col(h, "State"), col(h, "Party"), col(h, "Start"), col(h, "Title"), col(h, "Type")
        for r in g[1:]:
            st = BY_NAME.get((r[si] if len(r) > si else "").strip())
            if st and r[ni] and "secretary" in (r[ti] or "").lower() and (r[ty] or "").lower().startswith("elect"):
                put(st, "sos", {"n": clean_person(r[ni]), "p": party(r[pi]), "since": year(r[ts])})
    return out, loaded


# ---------------- Elections ----------------
def nov_general(y):
    d = dt.date(y, 11, 1)
    d += dt.timedelta((0 - d.weekday()) % 7)   # first Monday
    return d + dt.timedelta(1)


ODD_LEG = {"VA", "NJ", "LA", "MS"}
ODD_STATEWIDE = {"VA", "NJ", "LA", "MS", "KY"}
FOUR_YEAR_LEG = {"AL": 2, "MD": 2}       # whole legislature only in years where y % 4 == value


def legis_year(st, y):
    if st in ODD_LEG:
        return y % 2 == 1
    if st in FOUR_YEAR_LEG:
        return y % 4 == FOUR_YEAR_LEG[st]
    return y % 2 == 0


def elections(st, today, fed, sw, hand):
    """Upcoming elections for one state, soonest first (next 2 or 3 entries)."""
    ev = []
    for y in range(today.year, today.year + 4):
        offices = []
        if y % 2 == 0:
            if y % 4 == 0:
                offices.append("PRESIDENT")
            if any(s["to"] == y + 1 for s in fed.get("sen", [])):
                offices.append("US SENATE")
            offices.append("US HOUSE")
        stw = sw or {}
        gv = stw.get("gov") or {}
        if gv.get("to") and (y % 2 == 0 or st in ODD_STATEWIDE):
            ey = gv["to"] if gv.get("dec") else gv["to"] - 1   # December inaugurations: same-year election
            if ey == y:
                offices.append("GOVERNOR")
                if any(k in stw for k in ("ltg", "ag", "sos")):
                    offices.append("STATE OFFICES")
        if legis_year(st, y):
            offices.append("LEGISLATURE")
        if offices:
            ev.append({"d": nov_general(y).isoformat(), "k": "general", "o": offices})
    hand_gen_years = {e["d"][:4] for e in hand.get(st, []) if e["k"] == "general"}
    ev = [e for e in ev if e["d"][:4] not in hand_gen_years]
    for e in hand.get(st, []):
        ev.append(dict(e))
    ev = sorted([e for e in ev if e["d"] >= today.isoformat()], key=lambda e: e["d"])
    # a primary lists the offices of the general it leads into
    for i, e in enumerate(ev):
        if e["k"] == "primary" and not e.get("o"):
            nxt = next((x for x in ev[i + 1:] if x["k"] == "general"), None)
            e["o"] = nxt["o"] if nxt else []
            if e.get("np"):   # presidential primary held on another day
                e["o"] = [o for o in e["o"] if o != "PRESIDENT"]
    return ev[:3]


def today_et():
    now = dt.datetime.now(dt.timezone.utc)
    return (now - dt.timedelta(hours=5)).date()


def load(p, d):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return d


def main():
    os.makedirs(OUT, exist_ok=True)
    today = today_et()
    hand = load(os.path.join(HERE, "elections.json"), {})
    hand = {k: v for k, v in hand.items() if not k.startswith("_")}
    cg = congress()
    sw, loaded = statewide()
    n_ok = 0
    index = {}
    for st, name in STATES.items():
        path = os.path.join(OUT, st + ".json")
        old = load(path, {})
        fed = (cg or {}).get(st) or old.get("fed") or {"sen": [], "house": {}}
        leg = legislature(st) or old.get("leg") or {"up": {}, "lo": {}}
        s = sw.get(st) or old.get("sw") or {}
        for k in ("gov", "ltg", "ag", "sos"):
            if k not in loaded and k in (old.get("sw") or {}):
                s[k] = old["sw"][k]
        doc = {"v": 1, "st": st, "name": name.upper(), "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
               "fed": fed, "sw": s, "leg": leg, "el": elections(st, today, fed, s, hand),
               "src": "congress-legislators, OpenStates, Wikipedia"}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"), ensure_ascii=True)
        index[st] = {"sen": len(fed.get("sen", [])), "house": len(fed.get("house", {})), "up": len(leg.get("up", {})),
                     "lo": len(leg.get("lo", {})), "sw": sorted(s)}
        n_ok += 1
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": today.isoformat(), "states": index}, f, indent=0)
    print("wrote", n_ok, "states", flush=True)


if __name__ == "__main__":
    main()
