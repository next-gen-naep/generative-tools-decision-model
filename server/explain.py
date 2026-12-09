"""The design table in words, and the record of one decision (docs/design-table.html).

Two things for designers and researchers, both built from the code that makes the decisions, so they cannot drift
from it:
  table()       every row of the design table: the gap it resolves, the tool, each reading that calls it with the
                literal rows that give the reading and how well they were tested, the wording flags and data facts
                that also call it, and whether the reading shows or only offers the tool;
  record(spec)  for one question the app answered, the chain from the rows the decision model answered to the tools
                shown, offered or left out, the settings switched on and the worry questions attached, each with the
                rule that produced it.
"""
import catalog as C
import design as DS
import rows as R

# What each row of the table resolves. The misreadings are NCES's cautions on interpreting results.
GAPS = {
    "noise": ("Chance or real change", "Reading a change between two years as real when it is within sampling error"),
    "ties": ("Ties in rankings", "Reading a ranking as exact when neighbouring places are statistically tied"),
    "gap": ("Gaps between groups", "Reading a gap as closing or widening without checking it, or without seeing which group moved"),
    "spread": ("Spread behind the average", "Reading the average as true of every student or every group"),
    "levels": ("What the achievement levels mean", "Reading NAEP Proficient as grade level or as passing"),
    "who": ("Who was tested", "Crediting schools for differences that may come from who is tested, or comparing NAEP with a state's own test"),
}
KIND = {
    "invited": "the question takes the misreading for granted, so the tool is shown",
    "requested": "the question asks about the tool's subject outright, so the tool is shown",
    "related": "the question touches the subject without asking for it, so the tool is offered",
}
# Each setting the design table can switch on: what it changes, when, and the source behind it (server/design.py).
SETTINGS = {
    "band_on": ("Opens the trend with the chance band drawn", "the question is about change or claims one", "Hullman et al. 2015"),
    "baseline_band": ("Draws a band around the base year; a later score inside it is not a measurable change",
                      "the question is about change", "docs/research/uncertainty-by-question.md"),
    "hops": ("Plays animated plausible outcomes", "the question asks whether a result is real, or claims a change",
             "Hullman et al. 2015; Kale et al. 2019"),
    "lineup": ("Hides the real result among no-change worlds for the reader to pick out", "the question claims a change",
               "Buja et al. 2009; Wickham et al. 2010"),
    "rank_preset": ("Opens the uncertainty tool on the range of ranks each place could hold",
                    "the question asks for a ranking or names a place as best", "NCES's caution on rankings"),
    "split": ("Suggests splitting the result by student group", "the question says every student or group moved alike",
              "NCES's caution on averages"),
    "outcome": ("Shows the spread of students beside the average's range", "the question is about individual students or everyone",
                "docs/research/uncertainty-by-question.md"),
    "beyond": ("Adds a line on what NAEP cannot say, such as why a result changed", "the question reads beyond the data",
               "Curcio 1987; Ceneda et al. 2017"),
    "guidance": ("Offers starting paths (direct) instead of cues on one view (orient)", "the question has no named target",
                 "Ceneda et al. 2017"),
    "followup": ("Keeps the previous question's place, grade, subject and tools", "the question is a fragment of a conversation",
                 "Tory & Setlur 2019"),
}


# Readings no literal row gives (server/design.py, from_rows): what produces them on the default, if anything.
NO_ROW = {
    "intent=describe": "Given when no other intent row crosses its threshold, so a plain question about one result calls this row",
    "assumes=all_alike": "No literal row gives it; the wording flags give the same misreading as everyone=yes",
    "unit=individual": "No literal row gives it; questions about one student or school are caught by the coverage check",
    "measure=who": "No literal row gives it; the row is called by the wording flags and by naming two or more places",
}


def _row_info(r):
    ask, opts, _ = R.ROWS[r]
    f = R.FROZEN.get(r, {})
    score = f"AUC {f['auroc']:.3f}" if "auroc" in f else f"accuracy {f['accuracy']:.3f}" if "accuracy" in f else None
    return {"row": r, "asks": ask, "threshold": f.get("claim_threshold", f.get("threshold")), "tested": score,
            "certified": bool(f.get("certified"))}


def _sources(k, v):
    src = (DS._ASK_SRC.get((k, v)) if "r:ask" in R.FROZEN else None) or DS.SRC.get((k, v), [])
    return [_row_info(r) for r in src if r in R.ROWS]


def _describe(k, v):
    opts = DS.FEATURES[k][1]
    return opts.get(v, v) if isinstance(opts, dict) else v


def table():
    """Every row of the design table, from server/design.py and server/rows.py."""
    out = []
    for gap, readings in DS.TABLE.items():
        tool = DS.TOOL[gap]
        rr = []
        for k, v in readings:
            label = f"{k[2:]}={v}"
            src = _sources(k, v)
            note = NO_ROW.get(label) if not src else None
            rr.append({"reading": label, "means": _describe(k, v), "kind": DS.reason([label]), "from_rows": src, "note": note})
        out.append({"gap": gap, "name": GAPS[gap][0], "misreading": GAPS[gap][1], "tool": tool,
                    "tool_title": C.TILES[tool]["title"], "standard_view": tool in DS.STANDARD_VIEWS, "readings": rr,
                    "wording_flags": sorted(f for f, g in DS.FLAG_GAP.items() if g == gap),
                    "data_facts": ["the question names two or more places"] if gap in DS.FACT_ROWS else []})
    return out


def _parse(rule):
    """('shown'|'offered', kind, [readings]) from a tool's rule text written by compose."""
    for head, outcome in (("question features (", "shown"), ("offered, not shown (", "offered")):
        if rule.startswith(head):
            kind, _, rest = rule[len(head):].partition("): ")
            return outcome, kind, [x.strip() for x in rest.split(", ")]
    return None


def record(spec):
    """The chain behind one answer: rows answered, readings, gaps called, tools shown or offered, settings, worries."""
    t = spec.get("trace") or {}
    ans = t.get("answers") or {}
    crossed = []
    for r in R.ROWS:
        a = ans.get(r)
        if not a:
            continue
        f = R.FROZEN.get(r, {})
        if a.get("probabilities"):
            crossed.append({"row": r, "asks": R.ROWS[r][0], "answer": a["value"], "p": a["p"]})
        else:
            thr = f.get("threshold", 0.5)
            if float(a["value"]) >= thr:
                crossed.append({"row": r, "asks": R.ROWS[r][0], "answer": "yes", "p": round(float(a["value"]), 3), "threshold": thr})
    flags = {m["id"]: m.get("cue") for m in (spec.get("literacy") or {}).get("misconceptions") or []}
    tools = {}
    for tile in spec.get("tiles") or []:
        for rule in (tile.get("why") or {}).get("rules") or []:
            p = _parse(rule)
            if p:
                tools[tile["id"]] = {"outcome": p[0], "kind": p[1], "because": p[2], "preset": tile.get("preset"),
                                     "depth": tile.get("depth"), "worry": tile.get("worry")}
    for a in spec.get("available") or []:
        for rule in a.get("rules") or []:
            p = _parse(rule)
            if p:
                tools[a["id"]] = {"outcome": p[0], "kind": p[1], "because": p[2]}
    gaps = []
    for gap, why in (t.get("dynamics") or {}).items():
        tool = DS.TOOL[gap]
        g = {"gap": gap, "name": GAPS[gap][0], "tool": tool, "because": [], "outcome": "not drawn"}
        for w in why:
            item = {"reading": w}
            if w.endswith("(wording)"):
                fid = w.split("=", 1)[1].split(" ")[0]
                item["source"] = f"wording flag '{fid}'" + (f" (cue: '{flags[fid]}')" if flags.get(fid) else "")
            elif w == "names 2+ places":
                item["source"] = "data fact: the question names two or more places"
            elif w in ("default report view", "kept from the previous question"):
                item["source"] = w
            else:
                k, _, v = w.replace(" (uncertified)", "").partition("=")
                item["source"] = ", ".join(s["row"] for s in _sources("f:" + k, v)) or "decision model"
            g["because"].append(item)
        if tool in tools:
            g.update({x: tools[tool][x] for x in tools[tool] if x != "because"})
            if g["outcome"] == "offered":
                g["why_offered"] = ("only a related reading called it" if g.get("kind") == "related"
                                    else "many words in the question were not recognized" if any(
                                        r.startswith("typo check") for r in t.get("rules") or [])
                                    else f"{DS.MAX_SHOWN} tools the question invites or requests were already shown")
        else:
            miss = next((r for r in t.get("rules") or [] if r.startswith(f"design table: {tool} not drawn")), None)
            g["why_not"] = miss.split("(", 1)[1].rstrip(")") if miss else "the tool cannot be drawn for this question"
        gaps.append(g)
    design = t.get("design") or {}
    on = [{"setting": k, "does": SETTINGS[k][0], "when": SETTINGS[k][1], "source": SETTINGS[k][2]}
          for k in SETTINGS if design.get(k) and design.get(k) not in ("orient",)]
    return {"question": spec.get("prompt"), "rows": crossed,
            "readings": {k: v for k, v in (t.get("features") or {}).items()
                         if v and v not in (["none"], ["no"], ["new"], ["named"], ["group"], ["scores"])},
            "flags": flags, "gaps": gaps, "settings": on,
            "notes": [r for r in t.get("rules") or [] if r.startswith(("typo check", "follow-up", "design table"))]}
