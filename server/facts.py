"""The facts engine: what is true and tested in the data on screen. Code only; no model.

Every fact comes from the NAEP Data Service's values, standard errors and significance tests (NAEP applies
Benjamini-Hochberg false-discovery control to its comparisons). Facts are ranked: the one the question asks
about first, then statistically significant facts by size, then the rest. A null result ("not a measurable
change") is a fact like any other and is never dropped, so the bento can't cherry-pick.

Each fact: {id, kind, sig ('higher' | 'lower' | 'ns' | None if untested), size (points, for ranking),
asked (bool), plus the numbers its sentences need}. The answer sentence, the caution cards and the
"checked N comparisons" line all read from this list (archive/docs/architecture-next.html).
"""
import catalog as C

# Achievement-level cut scores (start of Basic, start of Proficient) for the scales NAEP reports them on, so
# a score can be shown with what it means. Math grade 12 is on a 0-300 scale; the others here are 0-500.
CUTS = {
    ("math", 4): (214, 249), ("math", 8): (262, 299), ("math", 12): (141, 176),
    ("reading", 4): (208, 238), ("reading", 8): (243, 281), ("reading", 12): (265, 302),
}

_ASKS = {"trend": {"change"}, "compare": {"compare", "vs_nation"}, "groups": {"gap"}, "rank": {"rank"},
         "status": {"value"}, "definition": set()}


def place_name(j):
    return {"NP": "public schools nationally", "NT": "the nation", "NL": "large cities"}.get(j, C.JURIS.get(j, j))


def _margin(s1, s2):
    return 1.96 * (s1 ** 2 + s2 ** 2) ** 0.5 if s1 and s2 else None


def _rank_range(n_above, n_below, n):
    best, worst = 1 + n_above, n - n_below
    return (best, worst)


def build(q, d, shown=()):
    """Ranked facts for this question and data."""
    out = []
    f, L, R = q["focus"], q["latest"], q["ref"]
    val = {(r["juris"], r["year"]): r["value"] for r in d["total"]}
    se = {(r["juris"], r["year"]): r.get("se") for r in d["total"]}
    lv, rv = val.get((f, L)), val.get((f, R))
    sigs = d.get("sig_years", {})

    if lv is not None:
        cut = CUTS.get((q["subject"], q["grade"])) if q["stat"] == "mean" else None
        out.append({"id": "value", "kind": "value", "sig": None, "size": 0, "value": lv, "year": L, "place": f, "cuts": cut})

    # change since the reference year, and since the previous assessment when that's a different year
    years = sorted(y for y in q["years"] if y <= L)
    prev = years[-2] if len(years) >= 2 else None
    for fid, y in (("change", R), ("change_prev", prev)):
        if y is None or y == L or (fid == "change_prev" and y == R):
            continue
        v0 = val.get((f, y))
        if v0 is None or lv is None:
            continue
        m = _margin(se.get((f, L)), se.get((f, y)))
        out.append({"id": fid, "kind": "change", "sig": sigs.get((f, "1", L, y)), "size": abs(lv - v0),
                    "from_year": y, "from": v0, "to": lv, "year": L, "place": f, "diff": lv - v0,
                    "low": (lv - v0 - m) if m else None, "high": (lv - v0 + m) if m else None})

    # other places against the focus place, in the latest year
    if q["group"] == "TOTAL":
        sj = d.get("sig_juris", {})
        others = [j for j in q["juris"] if j != f]
        for j in others:
            ov = val.get((j, L))
            if ov is None or lv is None:
                continue
            out.append({"id": f"compare_{j}", "kind": "vs_nation" if j in ("NP", "NT") else "compare", "sig": sj.get((f, j)),
                        "size": abs(lv - ov), "place": f, "other": j, "value": lv, "other_value": ov, "year": L})
        tested = [j for j in others if (j, f) in sj]
        if len(q["juris"]) >= 3 and tested:
            above = sum(sj[(j, f)] == "higher" for j in tested)
            below = sum(sj[(j, f)] == "lower" for j in tested)
            out.append({"id": "rank_places", "kind": "rank", "sig": None, "size": 0, "place": f, "of": len(tested) + 1,
                        "range": _rank_range(above, below, len(tested) + 1),
                        "tied": [j for j in tested if sj[(j, f)] == "ns"], "view": "compare"})

    # districts: plausible rank range of the focus district (or the top one) from standard errors
    rows = [r for r in d.get("districts", []) if r["year"] == L and r["juris"] in C.DISTRICTS and r["value"] is not None and r.get("se")]
    if len(rows) >= 3 and "districts" in shown:
        ref = next((r for r in rows if r["juris"] == f), None) or max(rows, key=lambda r: r["value"])
        above = below = 0
        tied = []
        for r in rows:
            if r is ref:
                continue
            z = (r["value"] - ref["value"]) / (r["se"] ** 2 + ref["se"] ** 2) ** 0.5
            above += z > 1.96
            below += z < -1.96
            if abs(z) <= 1.96:
                tied.append(r["juris"])
        out.append({"id": "rank_districts", "kind": "rank", "sig": None, "size": 0, "place": ref["juris"], "of": len(rows),
                    "range": _rank_range(above, below, len(rows)), "tied": tied, "view": "districts", "approximate": True})

    # student groups: the gap between two of them, and NAEP's test of it
    if q["group"] != "TOTAL":
        latest = {r["group"]: r for r in d.get("groups", []) if r["year"] == L and r["value"] is not None}
        named = [g for g in q.get("named_groups", []) if g in latest][:2]
        pair = named if len(named) == 2 else (sorted(latest, key=lambda g: -latest[g]["value"])[:1] +
                                              sorted(latest, key=lambda g: latest[g]["value"])[:1])
        if len(pair) == 2 and pair[0] != pair[1]:
            a, b = sorted((latest[pair[0]], latest[pair[1]]), key=lambda r: -r["value"])
            out.append({"id": "gap", "kind": "gap", "sig": d.get("sig_groups", {}).get((a["group"], b["group"])),
                        "size": a["value"] - b["value"], "a": a["group_label"], "b": b["group_label"],
                        "a_value": a["value"], "b_value": b["value"], "year": L})

    # values that don't meet reporting standards
    missing = sum(1 for r in d["total"] + d.get("groups", []) if r["value"] is None)
    if missing:
        out.append({"id": "missing", "kind": "missing", "sig": None, "size": 0, "n": missing})

    asks = _ASKS.get(q.get("intent"), set())
    for x in out:
        x["asked"] = x["kind"] in asks and x["id"] != "change_prev"
    # the asked fact first; then significant facts by size; then the rest (nulls are kept, never dropped)
    order = {"value": 0, "change": 1, "compare": 2, "vs_nation": 2, "gap": 2, "rank": 3, "missing": 4}
    out.sort(key=lambda x: (not x["asked"], x["sig"] not in ("higher", "lower"), order[x["kind"]], -x["size"]))
    return out


def tally(facts):
    """How many comparisons were tested, and how many were statistically significant."""
    tested = [x for x in facts if x["sig"] in ("higher", "lower", "ns")]
    return {"tested": len(tested), "significant": sum(x["sig"] in ("higher", "lower") for x in tested)}
