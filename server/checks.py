"""Chart checks: does the message a drawn tool shows survive a closer look?

McNutt, Kindlmann and Correll (2020) call a chart a mirage when "the cursory reading of the visualization would
appear to support a particular message arising from the data" that closer examination undoes. They separate direct
tests on the chart specification (like unit tests) from metamorphic tests, which perturb the data and ask whether the
chart's message survives; their bootstrap test redraws each mark and checks that the order of the marks holds.
NAEP publishes standard errors rather than student records, so here the bootstrap redraws every mark within its
standard error. Where NAEP has its own test (a change between two years), the check uses NAEP's verdict.

In the guidance framework (Ceneda et al. 2017) these checks read the visualization specification as an input, which
the design table does not. Each finding becomes an orienting cue on the tool and a short set of alternative views
of the same uncertainty (directing). The checks never change which tools are shown.

Each check targets one entry in McNutt et al.'s Table 1:
  trend_axis   "Manipulation of scales": an axis fit to the data makes a change NAEP cannot confirm look large.
  rank_redraw  "Concealed uncertainty": bars ordered by value, with no uncertainty shown, imply a fixed ranking.
  map_redraw   "Concealed uncertainty": shades on a map of results imply differences between neighboring states.
"""
import random

DRAWS = 1000          # redraws per check, as in McNutt et al.'s N (they used 100; more steadies the shares)
SEED = 20200108       # fixed so the same data always gives the same cue
AXIS_SHARE = 0.25     # a change NAEP cannot confirm that spans a quarter of the plot height reads as a real move
RANK_HOLDS = 0.80     # the displayed rank must hold in this share of redraws to count as robust
MAP_SHARE = 0.10      # flag the map when one state in ten or more would change shade in a typical redraw
_PLACE_NAME = {"NP": "the nation (public)", "NT": "the nation", "NL": "large cities"}


def _nice_axis(vals, unit, zero=False):
    """The trend chart's vertical axis, computed as web/js/charts.js niceDomain does."""
    if zero:
        vals = list(vals) + [0]
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.15, 3 if unit == "%" else 2)
    lo, hi = lo - pad, hi + pad
    if unit == "%":
        lo, hi = max(0, lo), min(100, hi)
    span = hi - lo
    step = 50 if span > 160 else 25 if span > 70 else 10 if span > 30 else 5 if span > 12 else 2
    lo, hi = (lo // step) * step, -(-hi // step) * step
    return (0 if zero else lo), hi


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _view(tile, label, why, shown, eligible):
    return {"label": label, "why": why, "action": "view", "tile": tile} if eligible(tile) and tile.split(":")[0] not in shown else None


def trend_axis(t):
    """Direct test on the trend spec: a change NAEP calls not significant that fills much of a zoomed axis."""
    p = t.get("props") or {}
    unc = p.get("unc") or {}
    if t.get("preset") in ("glance", "slope") or unc.get("baseline") or unc.get("hops") or (t.get("toggles") or {}).get("show_band"):
        return None   # the chart already shows the change's uncertainty (a chance band, a baseline box or plausible lines)
    series = p.get("series") or []
    fs = next((s for s in series if s["key"] == p.get("focus")), series[0] if series else None)
    pts = [x for x in (fs or {}).get("points", []) if x.get("value") is not None]
    if len(pts) < 2:
        return None
    vals = [x["value"] for s in series for x in s["points"] if x.get("value") is not None]
    lo, hi = _nice_axis(vals, t.get("unit"))
    last = pts[-1]
    # the two messages a reader takes from a line: the whole span shown, and the most recent step
    for first, what in ((pts[0], f"since {pts[0]['year']}"), (pts[-2], f"from {pts[-2]['year']} to {last['year']}")):
        share = abs(last["value"] - first["value"]) / ((hi - lo) or 1)
        if first.get("latest_vs") == "ns" and share >= AXIS_SHARE:
            return {"id": "trend_axis", "mirage": "manipulation of scales", "test": "direct",
                    "measure": round(share, 2),
                    # NAEP's verdict comes first: a note that the axis is truncated does not by itself undo the
                    # exaggeration (Correll, Bertini & Franconeri 2020), so the cue states what the change means and the
                    # alternative views let the reader see it on another scale
                    "cue": (f"NAEP finds the change {what} is not statistically significant, yet on this zoomed axis "
                            f"(about {lo:g} to {hi:g}) it fills {round(share * 100)}% of the chart's height."),
                    "offers": [{"label": "Show each year's margin of error", "why": "Where each year's score could plausibly be, given sampling",
                                "action": "toggle", "toggle": "show_band", "tile": "trend"},
                               {"label": "Axis from zero", "why": "See the change against the whole scale", "action": "zero"}]}
    return None


def _redraw_ranks(items, rng):
    """For each draw, the rank of every item (1 = highest) after redrawing each value within its standard error."""
    out = []
    for _ in range(DRAWS):
        drawn = sorted(items, key=lambda it: -(it["value"] + rng.gauss(0, it["se"])))
        out.append({it["key"]: i + 1 for i, it in enumerate(drawn)})
    return out


def rank_redraw(t):
    """Metamorphic test on a ranked bar chart: does the focus's rank survive redrawing within standard errors?"""
    p = t.get("props") or {}
    if t.get("type") == "compare" and t.get("preset") in ("significance", "difference"):
        return None   # these views already show NAEP's significance verdicts
    items = [it for it in p.get("items") or [] if it.get("value") is not None and it.get("se")]
    if len(items) < 3:
        return None
    rng = random.Random(SEED)
    shown = {it["key"]: i + 1 for i, it in enumerate(sorted(items, key=lambda it: -it["value"]))}
    focus = p.get("focus") if p.get("focus") in shown else min(shown, key=shown.get)
    ranks = sorted(r[focus] for r in _redraw_ranks(items, rng))
    holds = sum(1 for r in ranks if r == shown[focus]) / DRAWS
    if holds >= RANK_HOLDS:
        return None
    lo, hi = ranks[int(0.05 * DRAWS)], ranks[int(0.95 * DRAWS) - 1]
    label = next((it["label"] for it in items if it["key"] == focus), focus)
    label = _PLACE_NAME.get(focus, label)
    return {"id": "rank_redraw", "mirage": "concealed uncertainty", "test": "resample", "measure": round(holds, 2),
            "cue": (f"Each value here has a margin of error. Redrawn within those margins, "
                    f"{label} keeps its place ({_ordinal(shown[focus])} of {len(items)}) in {round(holds * 100)} of 100 draws"
                    + (f"; any of the {len(items)} places is plausible." if lo == 1 and hi == len(items) else
                       f" and ranks anywhere from {_ordinal(lo)} to {_ordinal(hi)} in 90 of 100.")),
            "offers": [{"label": "Show significance", "why": "Which differences NAEP finds significant", "action": "preset", "preset": "significance"}]
                      if t.get("type") == "compare" else []}


def _shades(states):
    """The shade class of each state in the value view, computed as web/js/charts.js stateMap does."""
    vals = [s["value"] for s in states]
    lo, hi = min(vals), max(vals)
    return [max(0, min(6, int((v - lo) / ((hi - lo) or 1) * 6.999))) for v in vals]


def map_redraw(t):
    """Metamorphic test on the tile map's value view: how many states change shade when each result is redrawn?

    The other views shade by NAEP's own significance verdicts (server/mapshade.py), so a tinted tile there is a
    difference NAEP's test supports and the check does not apply."""
    p = t.get("props") or {}
    if t.get("preset") != "rank":
        return None
    states = [s for s in p.get("states") or [] if s.get("value") is not None and s.get("se")]
    if len(states) < 10:
        return None
    rng = random.Random(SEED)
    base = _shades(states)
    moved = 0
    for _ in range(DRAWS):
        drawn = [{**s, "value": s["value"] + rng.gauss(0, s["se"])} for s in states]
        moved += sum(1 for a, b in zip(base, _shades(drawn)) if a != b)
    share = moved / (DRAWS * len(states))
    if share < MAP_SHARE:
        return None
    presets = t.get("presets") or {}
    offers = [{"label": "Compare with the nation", "why": "Which states NAEP finds above or below the nation",
               "action": "preset", "preset": "vs_national"}] if "vs_national" in presets else []
    if "vs_state" in presets:
        offers.append({"label": f"Compare with {p.get('focus_label', 'one state')}", "action": "preset", "preset": "vs_state",
                       "why": f"Which states NAEP finds higher, lower or not different from {p.get('focus_label', 'it')}"})
    return {"id": "map_redraw", "mirage": "concealed uncertainty", "test": "resample", "measure": round(share, 2),
            "cue": (f"Each state's result has a margin of error. Redrawn within those margins, about {round(share * len(states))} "
                    f"of {len(states)} states change shade in a typical draw, so neighboring shades are often not real differences."),
            "offers": offers}


# the districts tool is left out: its ranked view already draws each district's margin of error
CHECKS = {"trend": [trend_axis], "compare": [rank_redraw], "map": [map_redraw]}


def run(t, eligible=lambda tile: True, shown=()):
    """The findings for one built tool, each with its cue and alternative views. Alternative views that open
    another tool are added only when that tool fits the question and is not already on screen."""
    out = []
    for chk in CHECKS.get(t.get("type"), []):
        f = chk(t)
        if not f:
            continue
        extra = {"trend_axis": [_view("simulate:sampling", "Simulate new samples", "Watch the estimate bounce from sample to sample", shown, eligible)],
                 "rank_redraw": [_view("uncertainty:ranks", "Show who's tied", "How often each place lands at each rank", shown, eligible)],
                 "map_redraw": [_view("uncertainty:ranks", "Show who's tied", "How often each state lands at each rank", shown, eligible)]}
        f["offers"] = [o for o in f["offers"] + extra.get(f["id"], []) if o][:3]
        out.append(f)
    return out
