"""How each state is shaded on the tile map when a view compares states with something NAEP tests.

A shaded map shows every state's result and none of its margin of error, so a tinted tile reads as a real difference
(McNutt, Kindlmann & Correll 2020 list this as "concealed uncertainty"; Correll & Heer 2017 call it sampling error
bias). Before this change the map binned the raw difference, which disagreed with NAEP's own test on 72 of 612 tiles
across six sets: in grade 4 math proficiency and grade 8 reading, 16 of 51 states were tinted as rising or falling
when NAEP found no significant change, and in grade 8 math, 8 states NAEP finds significantly different from the
nation were drawn neutral.

Each tested view now follows NAEP's state maps and its State Comparisons tool, which sort states into significantly
higher, not significantly different, and significantly lower:
  vs_national  each state against the nation (public), from NAEP's test across jurisdictions;
  change       each state's latest result against the earlier year, from NAEP's test across years;
  vs_state     each state against one chosen state, from the same test across jurisdictions.
A state NAEP cannot tell apart takes the neutral middle shade. In the first two views a significant state keeps two
steps of depth, so a large difference still looks larger than a small one; the depth is not itself tested.

The value view, which shades states by their own results, has no single comparison to test and keeps its shading.
A value-suppressing uncertainty palette (Correll, Moritz & Heer 2018), which gives imprecise states fewer and paler
shades, was tried and left out: NAEP's state standard errors are similar (0.8 to 2.3 points in the six sets checked),
so the palette coarsened nearly every state alike, and the share of differently shaded pairs whose difference is not
significant fell in one set and held or rose in the other five (eval/map_shades.py).
"""
import math

Z = 1.96
TESTED = ("vs_national", "change", "vs_state")


def _approx(d, se_a, se_b):
    """A stand-in for NAEP's test, used only for a state NAEP returns no verdict for."""
    if d is None or se_a is None or se_b is None:
        return None
    return "ns" if abs(d) < Z * math.hypot(se_a, se_b) else ("higher" if d > 0 else "lower")


def shades(states, mode, verdict, national=None, national_se=None, focus=None):
    """Per state, {"i": class 0..4 on the diverging ramp, "sig": NAEP's verdict, "src": "naep" or "approx"}, or None.

    verdict maps a state code to "higher", "lower" or "ns": the state against the nation, its own earlier year, or
    the focus state. Class 2 is no significant difference; 3-4 are higher and 0-1 lower."""
    ref = next((s for s in states if s["code"] == focus), None)
    if mode == "change":
        diff = lambda s: None if s.get("ref_value") is None else s["value"] - s["ref_value"]
        other_se = lambda s: s.get("ref_se")
    elif mode == "vs_state":
        if ref is None:
            return [None] * len(states)
        diff = lambda s: s["value"] - ref["value"]
        other_se = lambda s: ref.get("se")
    else:
        diff = lambda s: None if national is None else s["value"] - national
        other_se = lambda s: national_se
    m = max([abs(diff(s)) for s in states if diff(s) is not None] or [1]) or 1
    out = []
    for s in states:
        d = diff(s)
        if d is None or (mode == "vs_state" and s is ref):
            out.append(None)
            continue
        v, src = verdict.get(s["code"]), "naep"
        if v is None:
            v, src = _approx(d, s.get("se"), other_se(s)), "approx"
        if v is None:
            out.append(None)
            continue
        if v == "ns":
            i = 2
        elif mode == "vs_state":
            i = 4 if v == "higher" else 0   # three groups, as in NAEP's State Comparisons tool
        else:
            i = max(0, min(4, round(d / m * 2) + 2))
            i = max(3, i) if v == "higher" else min(1, i)
        out.append({"i": i, "sig": v, "src": src})
    return out
