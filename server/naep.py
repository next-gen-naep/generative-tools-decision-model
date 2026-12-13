"""
NAEP Data Service API client, with a cache and an illustrative fallback.

Live data comes from https://www.nationsreportcard.gov/DataService/GetAdhocData.aspx.
Significance always comes from the API's own tests (sigacrossyear,
sigacrossjuris, sigacrossvalue); nothing here computes significance.

If a call fails (timeout, unsupported year/subject combination, offline),
deterministic made-up numbers are returned instead and flagged
`illustrative`, so the UI can say so plainly.
"""
import hashlib
import json
import math
import os
import pathlib
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from catalog import SUBJECTS, STATS, GROUPS, JURIS, PERCENTILES, NATIONAL, STATES

API = "https://www.nationsreportcard.gov/DataService/GetAdhocData.aspx"
# NAEP_CACHE_DIR: set by the npm launcher to a folder in the user's home, since an installed package may be read-only
CACHE_DIR = pathlib.Path(os.environ.get("NAEP_CACHE_DIR") or pathlib.Path(__file__).resolve().parent.parent / ".cache" / "naep")
CACHE_DIR.mkdir(parents=True, exist_ok=True)
OFFLINE = os.environ.get("NAEP_OFFLINE") == "1"
_lock = threading.Lock()
_mem = {}


class NaepError(Exception):
    pass


def _get(params):
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    with _lock:
        if key in _mem:
            return _mem[key]
    path = CACHE_DIR / f"{key}.json"
    if path.exists():
        data = json.loads(path.read_text())
    else:
        if OFFLINE:
            raise NaepError("offline")
        url = API + "?" + urllib.parse.urlencode(params, safe=":,+")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "naep-bento-poc"}), timeout=25) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001
            raise NaepError(str(e)) from e
        if data.get("status") != 200 or not isinstance(data.get("result"), list):
            raise NaepError(str(data.get("result"))[:200])
        path.write_text(json.dumps(data))
    with _lock:
        _mem[key] = data["result"]
    return data["result"]


def _order_juris(juris):
    """The API only tests district comparisons when national codes come first, then states, then districts."""
    return sorted(juris, key=lambda j: (0 if j in NATIONAL else 1 if j in STATES else 2))


def _base(q, variable, juris, years, kind="data", categories=None):
    s = SUBJECTS[q["subject"]]
    code = STATS[q["stat"]]["code"] if q["stat"] in STATS else PERCENTILES[q["stat"]]
    params = {
        "type": kind, "subject": s["api"], "grade": q["grade"], "subscale": s["scale"][q["grade"]],
        "variable": variable, "jurisdiction": ",".join(_order_juris(juris)),
        "stattype": code, "Year": ",".join(str(y) for y in years),
    }
    if categories:
        params["categoryindex"] = ",".join(categories)
    if kind == "data":
        params["QCData"] = "true"  # adds stdError and cellN to each row
    return params


def _sig(s):
    s = (s or "").upper()
    return "higher" if "HIGH" in s else "lower" if "LOW" in s else "ns"


# --------------------------------------------------------------------------- public calls

def series(q, juris, years, variable="TOTAL", stat=None):
    """Values for each jurisdiction x group x year. Returns (rows, illustrative)."""
    qq = dict(q, stat=stat or q["stat"])
    try:
        res = _get(_base(qq, variable, juris, years))
        rows = [{
            "juris": r["jurisdiction"], "juris_label": NATIONAL.get(r["jurisdiction"]) or r.get("jurisLabel", JURIS.get(r["jurisdiction"], r["jurisdiction"])),
            "group": str(r.get("varValue", "1")), "group_label": r.get("varValueLabel", "All students"),
            "year": r["year"], "value": r["value"] if r.get("isStatDisplayable") == 1 else None,
            "se": r.get("stdError") if r.get("isStatDisplayable") == 1 and (r.get("stdError") or -1) > 0 else None,
            "n": r.get("cellN"),
        } for r in res]
        return rows, False
    except NaepError:
        return _mock_series(qq, juris, years, variable), True


def composition(q, juris, year):
    """Who was tested: the share of tested students in each group (disability, English learner, race/ethnicity),
    per jurisdiction, from NAEP's row percentages. Returns (rows, failed)."""
    out, failed = [], False
    for var in ("IEP", "LEP", "SDRACE"):
        p = _base(dict(q, stat="mean"), var, juris, [year])
        p["stattype"] = "RP:RP"
        p.pop("QCData", None)
        try:
            for r in _get(p):
                v = r.get("value")
                out.append({"juris": r["jurisdiction"], "variable": var, "group": str(r.get("varValue")),
                            "label": r.get("varValueLabel"), "value": None if v is None or v >= 999 else round(v, 1)})
        except NaepError:
            failed = True
    return out, failed and not out


def sig_years(q, juris, years, variable="TOTAL"):
    """{(juris, group, focal_year, target_year): 'higher'|'lower'|'ns'}

    Asked as small (year, latest) pairs in parallel: one call over all years
    returns every pair and gets slow for group breakdowns.
    """
    latest = max(years)
    out, failed = {}, False

    def pair(y):
        return _get(_base(q, variable, juris, [y, latest], "sigacrossyear"))

    with ThreadPoolExecutor(max_workers=6) as ex:
        futures = [ex.submit(pair, y) for y in years if y != latest]
        for f in futures:
            try:
                for r in f.result():
                    if r.get("isSigDisplayable") == 1:
                        out[(r["jurisdiction"], str(r.get("valValue", "1")), r["focalYear"], r["targetYear"])] = _sig(r.get("sig"))
            except NaepError:
                failed = True
    return out, failed and not out


def sig_juris(q, juris, year):
    """{(focal_juris, target_juris): sig} for one year."""
    out = {}
    try:
        res = _get(_base(q, "TOTAL", juris, [year], "sigacrossjuris"))
        for r in res:
            if r.get("isSigDisplayable") == 1:
                out[(r["focalJurisdiction"], r["targetJurisdiction"])] = _sig(r.get("sig"))
        return out, False
    except NaepError:
        return {}, True


def sig_groups(q, juris, year, variable):
    """{(focal_group, target_group): sig} within one jurisdiction and year."""
    out = {}
    try:
        res = _get(_base(q, variable, [juris], [year], "sigacrossvalue"))
        for r in res:
            if r.get("isSigDisplayable") == 1:
                out[(str(r["focalValValue"]), str(r["targetValValue"]))] = _sig(r.get("sig"))
        return out, False
    except NaepError:
        return {}, True


def spread(q, juris, year):
    """{juris: {"sd": standard deviation of students' scores, "n": students tested, "mean": average scale score,
    "se": its standard error}} for one year, in one call (stattypes MN:MN and SD:SD). Returns (dict, failed)."""
    p = _base(dict(q, stat="mean"), "TOTAL", juris, [year])
    p["stattype"] = "MN:MN,SD:SD"
    try:
        out = {}
        for r in _get(p):
            if r.get("isStatDisplayable") != 1:
                continue
            o = out.setdefault(r["jurisdiction"], {})
            if r.get("stattype") == "SD:SD":
                o.update(sd=r.get("value"), n=r.get("cellN"))
            else:
                o.update(mean=r.get("value"), se=r.get("stdError"))
        return out, False
    except NaepError:
        return {}, True


def sig_steps(q, juris, years):
    """NAEP's test of each step from one assessment to the next: {(juris, from_year, to_year): sig}."""
    ys = sorted(years)
    out, failed = {}, False

    def pair(a, b):
        return _get(_base(q, "TOTAL", juris, [a, b], "sigacrossyear"))

    with ThreadPoolExecutor(max_workers=6) as ex:
        futures = {ex.submit(pair, a, b): (a, b) for a, b in zip(ys, ys[1:])}
        for f, (a, b) in futures.items():
            try:
                for r in f.result():
                    if r.get("isSigDisplayable") == 1 and {r["focalYear"], r["targetYear"]} == {a, b}:
                        sig = _sig(r.get("sig"))
                        if r["focalYear"] == a:  # stated as the later year against the earlier one
                            sig = {"higher": "lower", "lower": "higher"}.get(sig, sig)
                        out[(r["jurisdiction"], a, b)] = sig
            except NaepError:
                failed = True
    return out, failed and not out


def sig_juris_groups(q, focus, other, year, variable="SDRACE"):
    """Two places compared within each student group, with NAEP's own test: [{group, label, a, b, gap, sig}]."""
    try:
        res = _get(_base(dict(q, stat="mean"), variable, [focus, other], [year], "sigacrossjuris"))
    except NaepError:
        return [], True
    out = []
    for r in res:
        if r.get("focalJurisdiction") != focus or r.get("targetJurisdiction") != other:
            continue
        ok = r.get("isFocalStatDisplayable") == 1 and r.get("isTargetStatDisplayable") == 1
        out.append({"group": str(r.get("valValue")), "label": r.get("valLabel"),
                    "a": r.get("focalValue") if ok else None, "b": r.get("targetValue") if ok else None,
                    "gap": r.get("gap") if ok else None, "sig": _sig(r.get("sig")) if r.get("isSigDisplayable") == 1 else None})
    return out, False


def gap_groups(q, juris, years, variable, pair):
    """Did the gap between two groups change? One gaponvaracrossyear test per (year, latest).

    Returns {year: {"gap": a-b in that year, "gap_latest": a-b latest, "change": ..., "sig": 'wider'|'narrower'|'ns'}}
    with a, b = pair. 'wider' means the latest gap is significantly larger than that year's.
    """
    a, b = pair
    latest = max(years)
    out = {}

    def one(y):
        return y, _get(_base(q, variable, [juris], [latest, y], "gaponvaracrossyear", [a, b]))

    with ThreadPoolExecutor(max_workers=6) as ex:
        for f in [ex.submit(one, y) for y in years if y != latest]:
            try:
                y, res = f.result()
            except NaepError:
                continue
            for r in res:
                if r.get("isGapDisplayable") != 1 or r["focalYear"] != latest or r["targetYear"] != y:
                    continue
                pair_ = (str(r["valValue1"]), str(r["valValue2"]))
                if pair_ == (a, b):
                    sgn = 1
                elif pair_ == (b, a):
                    sgn = -1
                else:
                    continue
                g_l, g_y = sgn * r["innerDiff1"], sgn * r["innerDiff2"]
                sig = _sig(r.get("sig"))
                if sgn == -1 and sig != "ns":
                    sig = "lower" if sig == "higher" else "higher"
                grows = abs(g_l) > abs(g_y)  # significant change labelled by size
                out[y] = {"gap": g_y, "gap_latest": g_l, "change": g_l - g_y,
                          "sig": "ns" if sig == "ns" else ("wider" if grows else "narrower")}
    return out


def gap_places(q, focus, other, years):
    """Did the gap between two places change? gaponyearacrossjuris per (year, latest), all students."""
    latest = max(years)
    out = {}

    def one(y):
        return y, _get(_base(q, "TOTAL", [focus, other], [latest, y], "gaponyearacrossjuris"))

    with ThreadPoolExecutor(max_workers=6) as ex:
        for f in [ex.submit(one, y) for y in years if y != latest]:
            try:
                y, res = f.result()
            except NaepError:
                continue
            for r in res:
                if (r.get("isGapDisplayable") == 1 and r["focalJurisdiction"] == focus and r["targetJurisdiction"] == other
                        and r["focalYear"] == latest and r["targetYear"] == y):
                    # gap = change(focus) - change(other) = (focus - other)_latest - (focus - other)_y
                    out[y] = {"change": r["gap"], "change_focus": r["innerDiff1"], "change_other": r["innerDiff2"],
                              "sig_raw": _sig(r.get("sig"))}
    return out


# --------------------------------------------------------------------------- illustrative fallback

def _h(s):
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


_BASE = {("math", 4): 237, ("math", 8): 273, ("math", 12): 150, ("reading", 4): 217, ("reading", 8): 259,
         ("reading", 12): 284, ("science", 4): 150, ("science", 8): 151, ("science", 12): 150,
         ("history", 8): 263, ("civics", 8): 152}
_TREND = {2003: -4, 2005: -2, 2007: 0, 2009: 0.5, 2011: 1, 2013: 2, 2014: 1, 2015: 1, 2017: 1,
          2018: 0, 2019: 1, 2022: -4, 2024: -4.5}
_MOCK_GROUPS = {
    "TOTAL": [("1", "All students")],
    "SDRACE": [("1", "White"), ("2", "Black"), ("3", "Hispanic"), ("4", "Asian/Pacific Islander")],
    "GENDER": [("1", "Male"), ("2", "Female")],
    "SLUNCH3": [("1", "Eligible"), ("2", "Not eligible")],
    "IEP": [("1", "Identified as students with disabilities"), ("2", "Not identified")],
    "LEP": [("1", "English learners"), ("2", "Not English learners")],
    "UTOL4": [("1", "City"), ("2", "Suburb"), ("3", "Town"), ("4", "Rural")],
}


def _mock_series(q, juris, years, variable):
    rows = []
    base = _BASE.get((q["subject"], q["grade"]), 250)
    for j in juris:
        off_j = 0 if j in ("NP", "NT") else (_h(f"j{j}{q['subject']}") * 2 - 1) * 8
        for gv, gl in _MOCK_GROUPS.get(variable, _MOCK_GROUPS["TOTAL"]):
            off_g = 0 if variable == "TOTAL" else (_h(f"g{variable}{gv}") * 2 - 1) * 14
            for y in years:
                score = base + off_j + off_g + _TREND.get(y, 0) + (_h(f"n{j}{gv}{y}") * 2 - 1) * 1.2
                if q["stat"] == "mean":
                    v = score
                elif q["stat"] in PERCENTILES:
                    v = score + {"p10": -46, "p25": -24, "p50": 0, "p75": 23, "p90": 41}[q["stat"]]
                else:
                    cut = {"proficient": base + 12, "basic": base - 22, "below": base - 22}[q["stat"]]
                    p = 100 / (1 + math.exp(-(score - cut) / 13))
                    v = 100 - p if q["stat"] == "below" else p
                rows.append({"juris": j, "juris_label": JURIS.get(j, j), "group": gv, "group_label": gl,
                             "year": y, "value": round(v, 1), "se": 0.4 if j in ("NP", "NT", "NL") else 1.3, "n": None})
    return rows
