"""Question features -> tool features (docs/tools-framework.md).

Von makes the judgments about the question: one forced choice per feature, never "which tool?". Code adds facts
from the data. An explicit design table turns the two into tool scores and tool settings. The weights start from
the literature and are meant to be learned later from what learners open (Draco-Learn: Moritz et al. 2019).

Von reads only the option descriptions, never the ids, so descriptions are plain and self-contained. Its
probabilities are read as a ranking within each question, after dividing out its lean toward some options on a
content-free input (contextual calibration: Zhao et al. 2021).
"""
import os
import threading

import decide as D

FEATURES = {
    # Q1 intent (GAISE II; Amar 2005; Brehmer & Munzner 2013)
    "f:intent": ("What is the question mainly about?", {
        "describe": "One current result on its own, such as a place's latest score",
        "compare_places": "How two or more states, districts or the nation compare with each other",
        "compare_groups": "How groups of students, such as by race, income or gender, compare with each other",
        "change": "Whether results went up or down over time, such as getting better or worse",
        "rank": "Which place is best or worst, or where a place ranks",
        "individual": "Individual students, schools or teachers",
        "test": "How the test works, who takes it, or what its terms mean",
    }),
    # Q1b time, asked on its own: Von confuses "one place" with "one point in time" when both sit in one list
    "f:time": ("Is the question about one point in time, or about change?", {
        "now": "How things stand at one point in time",
        "change": "Whether something went up or down, or got better or worse, over time",
    }),
    # Q1c rank and Q5b "everyone moved alike", asked on their own: d1 folded "highest" into comparing places and
    # "every subgroup dropped" into a real change when these sat inside longer lists
    "f:rank": ("Does the question ask about rankings?", {
        "no": "No, it does not ask which place is highest or lowest",
        "yes": "Yes, it asks which place scored highest or lowest, came first or last, or ranks above another",
    }),
    "f:everyone": ("Does the question assume everyone moved like the average?", {
        "no": "No, it is only about the overall result",
        "yes": "Yes, it assumes every group or every student, from the lowest to the highest scorers, moved the same way as the average",
    }),
    # Q1d unit of the claim: group averages vs individual students. Picks inferential vs outcome uncertainty: the
    # range of an average is not the spread of students (Hofman, Goldstein & Hullman 2020; Zhang et al. 2023)
    "f:unit": ("Who is the question about?", {
        "group": "A state, district or group of students as a whole",
        "individual": "One particular child or student, such as 'my kid', 'my daughter' or 'a typical student'",
    }),
    # what kind of NAEP data is wanted: only ever adds a note, never blocks (Von misread "Is Massachusetts the best
    # state?" as wanting survey data at 0.74)
    "f:data": ("What kind of NAEP data does the question want?", {
        "scores": "Test results: scores or the share of students at achievement levels",
        "survey": "Answers students, teachers or schools gave on NAEP questionnaires, such as days absent, homework or attitudes",
        "school_type": "Results for a type of school, such as private, Catholic, charter or military-base schools",
    }),
    # (A "whether vs how much" feature was tried and dropped: neither model separated "did it drop?" from "how much?")
    # Q2 measure (Munzner 2014: what)
    "f:measure": ("Which kind of result does the question care about?", {
        "mean": "Average scores",
        "spread": "Low and high scorers, or how spread out scores are",
        "levels": "The percent of students at Basic, Proficient or Advanced, or at grade level",
        "who": "Who was included in or excluded from testing, such as English learners or students with disabilities",
    }),
    # Q3 comparison target (Gleicher 2011, 2018)
    "f:target": ("What is the result compared with?", {
        "past": "An earlier year",
        "place": "Another state or district",
        "nation": "The national average",
        "group": "Another group of students",
        "cut": "A benchmark, such as Proficient or grade level",
        "other_test": "A state's own exam, such as STAAR or MCAS, compared with NAEP",
        "none": "Nothing; it asks about one result on its own",
    }),
    # Q4 stance (Wu et al. 2014 on claims; Reiser 2004 on problematizing)
    "f:stance": ("How does the question treat its conclusion?", {
        "open": "It asks an open question without assuming an answer",
        "check": "It asks whether a claim or result is true",
        "assumes": "It states or assumes a conclusion as if it were already true",
    }),
    # Q5 what it takes for granted (Gal 2002; Wild & Pfannkuch 1999; National Academies 2017 misuses)
    "f:assumes": ("What does the question take for granted?", {
        "real_change": "That a small change or difference in scores is real and meaningful",
        "unique_best": "That one state or district is the best or the worst, or sits at an exact rank",
        "all_alike": "That every group of students moved the same way as the average",
        "prof_grade": "That Proficient means performing at grade level, or that percentages can be compared like scores",
        "schools_cause": "That schools, teachers or policies are why one place scores higher than another",
        "gap_moved": "That a score gap between two groups of students has closed or widened",
        "none": "None of these",
    }),
    # Q6 reading level (Curcio 1987; Friel, Curcio & Bright 2001)
    "f:reading": ("What does the question ask the reader to do with the numbers?", {
        "read": "Look up a single number",
        "between": "Compare or relate numbers",
        "beyond": "Explain why, or predict what will happen",
    }),
    # Q7 target known (Ceneda et al. 2017)
    "f:known": ("How specific is the question?", {
        "named": "It names a specific result or comparison to look at",
        "open": "It asks generally what is going on",
    }),
    # Q8 conversational context (Hoque et al. 2018; Tory & Setlur 2019)
    "f:followup": ("Is this question complete on its own?", {
        "new": "A complete question that says what it is about",
        "followup": "A fragment such as 'what about reading?' or 'and grade 4?' that only makes sense after an earlier question",
    }),
}


# Each model gets the wording it reads best for a feature; the design table stays the same. Probed on the labeled
# questions (separation of positives from the rest, AUC): Von reads plain questions best (rank 0.95, everyone
# 0.89 as a yes/no); d1 reads lists of example words best (rank 0.92, everyone 0.83).
WORDING = {
    "von": {
        "f:everyone": ("Does the question assume that every group or every student moved the same way as the average?", None),
    },
    "d1": {
        # (f:unit uses the described options: its word list, with "none of these" as the other option, read
        # "How are kids doing in reading?" as about one child at 0.94; eval/design_settings.py, held-out half)
        "f:rank": ("Which words fit the question?", {
            "yes": "best, worst, highest, lowest, first, last, number one, beats, ranks",
            "no": "none of these"}),
        "f:everyone": ("Which words fit the question?", {
            "yes": "every group, all subgroups, every kid, everyone, all students, the lowest performers",
            "no": "none of these"}),
    },
}


def spec(engine="von"):
    if engine == "d1" and os.environ.get("D1_WORDING", "words") == "plain":  # described options, no "none of these"
        return dict(FEATURES)
    if engine == "d1" and os.environ.get("D1_WORDING", "words") == "nounit":  # word lists except "who is it about?"
        return {**FEATURES, **{k: v for k, v in WORDING["d1"].items() if k != "f:unit"}}
    return {**FEATURES, **WORDING.get(engine, {})}


# ---------------------------------------------------------------- literal rows (docs/scope.md, milestone 2)
# DECISION_ROWS=on asks the 14 frozen literal rows (server/rows.py) instead of the feature questions above, and
# translates their answers into the same feature readings, so the design table, settings, worry questions and
# show/offer rule are unchanged. Each yes/no row counts when its p reaches its own threshold (set per row on the
# tuning half in milestone 3; 0.5 until then). A claim row counts as a stated assumption only when the question
# states a conclusion (r:states) as well.
ROWS = os.environ.get("DECISION_ROWS", "off") == "on"


def _threshold(k):
    import rows as R
    return float(R.FROZEN.get(k, {}).get("threshold", 0.5))


# Which rows each feature value comes from. A value whose rows aren't all certified (eval/rows_thresholds.py) only
# offers its tool. ROWS_TRUST=point treats every row's best point threshold as trusted, as today's feature questions
# are, for a like-for-like comparison.
SRC = {("f:intent", "change"): ["r:change"], ("f:intent", "rank"): ["r:rank"], ("f:intent", "compare_groups"): ["r:groups"],
       ("f:intent", "compare_places"): ["r:places", "r:nation"], ("f:time", "change"): ["r:change"],
       ("f:rank", "yes"): ["r:rank"], ("f:measure", "levels"): ["r:levels"], ("f:measure", "spread"): ["r:spread"],
       ("f:target", "past"): ["r:change"], ("f:target", "place"): ["r:places"], ("f:target", "nation"): ["r:nation"],
       ("f:target", "group"): ["r:groups"], ("f:target", "cut"): ["r:levels"],
       ("f:assumes", "real_change"): ["r:claims_change", "r:states"], ("f:assumes", "unique_best"): ["r:claims_best", "r:states"],
       ("f:assumes", "prof_grade"): ["r:claims_grade_level"], ("f:assumes", "gap_moved"): ["r:claims_gap", "r:states"],
       ("f:assumes", "schools_cause"): ["r:causal"], ("f:everyone", "yes"): ["r:claims_all", "r:states"],
       ("f:intent", "test"): ["r:how"], ("f:target", "other_test"): ["r:state_test"]}
# With the ask row (models that read it), a claim is vetoed when the question asks whether it is true, instead of
# requiring the states row: "Why did scores drop?" asks but takes the drop as given.
_ASK_SRC = {("f:assumes", v): [r for r in rows if r != "r:states"] + ["r:states", "r:ask"] for (k, v), rows in list(SRC.items())
            if k == "f:assumes"}
_ASK_SRC[("f:everyone", "yes")] = ["r:claims_all", "r:states", "r:ask"]


def trusted(k, v):
    import rows as R
    if not ROWS or os.environ.get("ROWS_TRUST") == "point":
        return True
    # rows a model's frozen set doesn't have (e.g. r:how on d1) don't count; their reading comes from elsewhere
    src = (_ASK_SRC.get((k, v)) if "r:ask" in R.FROZEN else None) or SRC.get((k, v), [])
    return all(R.FROZEN[r].get("certified") for r in src if r in R.FROZEN)


def from_rows(a):
    """{feature: {option: p}} from the rows' answers (and the existing intent question for 'what does X mean?')."""
    import rows as R
    a = R.combine(a)

    def yes(k):
        ans = a.get(k)
        if not ans:
            return 0.0
        p = float(ans["value"])
        return p if p >= _threshold(k) else 0.0

    ch, rk, gr, pl, na = (yes(k) for k in ("r:change", "r:rank", "r:groups", "r:places", "r:nation"))
    lv, sp = yes("r:levels"), yes("r:spread")
    def share(k, opts):
        """Summed probability of `opts` on a choice row, counted only at the row's own threshold (milestone 3)."""
        probs = (a.get(k) or {}).get("probabilities") or {}
        p = sum(float(probs.get(o, 0)) for o in opts)
        return p if probs and p >= _threshold(k) else 0.0

    states = share("r:states", ("states",))
    cause = share("r:causal", ("direct", "hedged"))
    intent = (a.get("intent") or {}).get("value")

    def one(**opts):
        """A feature reading: the options that hold, at their p; a fallback option at 1.0 when none hold."""
        fallback = opts.pop("_else")
        held = {o: p for o, p in opts.items() if p > 0}
        return held or {fallback: 1.0}

    def raw(k, opt):
        probs = (a.get(k) or {}).get("probabilities") or {}
        return float(probs.get(opt, 0))

    def taken_as_true():
        """Taken for granted when the states row is at its gate cutoff OR the ask row is nearly sure the question isn't
        checking the claim (best F1 on the tuning half, eval/results/rows_veto_cutoff_d1-2b.txt). None = no ask row."""
        import rows as R
        g, below = R.FROZEN.get("r:states", {}).get("gate"), R.FROZEN.get("r:ask", {}).get("pass_below")
        if g is None or below is None or "r:ask" not in a:
            return None
        return raw("r:states", "states") >= g or raw("r:ask", "whether") < below

    gated = taken_as_true()

    def claim(k):
        if gated is not None:
            import rows as R
            t = R.FROZEN.get(k, {}).get("claim_threshold", _threshold(k))
            p = float((a.get(k) or {}).get("value") or 0)
            return p if gated and p >= t else 0.0
        return min(states, yes(k)) if states else 0.0

    f = {
        "f:intent": one(change=ch, rank=rk, compare_groups=gr, compare_places=max(pl, na),
                        test=1.0 if intent == "definition" else yes("r:how"), _else="describe"),
        "f:time": one(change=ch, _else="now"),
        "f:rank": one(yes=rk, _else="no"),
        "f:everyone": one(yes=claim("r:claims_all"), _else="no"),   # only models that read it have r:claims_all
        "f:unit": {"group": 1.0},           # one student or school is caught by the coverage check in code
        "f:data": {"scores": 1.0},          # survey requests are caught by the coverage check in code
        "f:measure": one(levels=lv, spread=sp, _else="mean"),
        "f:target": one(past=ch, place=pl, nation=na, group=gr, cut=lv, other_test=yes("r:state_test"), _else="none"),
        "f:stance": {"assumes": states} if states else {"open": 1.0},
        "f:assumes": one(real_change=claim("r:claims_change"), unique_best=claim("r:claims_best"),
                         prof_grade=claim("r:claims_grade_level") if gated is not None else yes("r:claims_grade_level"),
                         gap_moved=claim("r:claims_gap"),
                         schools_cause=(cause if gated is None or gated else 0.0), _else="none"),
        "f:reading": {"between": 1.0} if max(ch, rk, gr, pl, na) else {"read": 1.0},
        "f:known": {"named": 1.0},
        "f:followup": {"new": 1.0},
    }
    return f


def questions(engine="von"):
    """One question per feature: a forced choice, or a yes/no where the wording has no options."""
    if ROWS:
        import rows as R
        return R.questions()
    qs = {k: D.choice(ask, opts) if opts else D.noul(ask) for k, (ask, opts) in spec(engine).items()}
    if os.environ.get("NOUL_CRITERIA") == "1":
        import criteria
        criteria.attach(qs)
    return qs


def _probs(ans):
    """{option: p} for a choice, or {yes, no} for a yes/no."""
    if not ans:
        return {}
    if ans.get("probabilities"):
        return {o: float(p) for o, p in ans["probabilities"].items()}
    v = float(ans.get("value") or 0)
    return {"yes": v, "no": 1 - v}


# ---------------------------------------------------------------- calibration (Zhao et al. 2021)
_BASE, _base_lock = {}, threading.Lock()
# neutral in-domain inputs: averaging over several avoids the degenerate answers a single "N/A" gets
# (domain-context calibration: Fei et al. 2023)
_CONTENT_FREE = ["N/A", "NAEP", "A question about test scores.", "Nation's Report Card results", "students"]


def baseline(engine):
    """Von's probabilities on a content-free input: its lean toward each option before reading anything."""
    with _base_lock:
        if engine not in _BASE:
            runs = []
            for text in _CONTENT_FREE:
                a, m = D.system_one(text, questions(engine), engine)
                if m.get("fallback"):
                    return {}
                runs.append(a)
            _BASE[engine] = {k: {o: sum(_probs(r.get(k)).get(o, 0) for r in runs) / len(runs) for o in _probs(runs[0].get(k))}
                             for k in FEATURES}
        return _BASE[engine]


def calibrated(a, engine):
    """{feature: {option: p}} with half the content-free lean divided out (square root, floored), renormalized."""
    base = baseline(engine)
    out = {}
    for k in FEATURES:
        pr = _probs(a.get(k))
        b = base.get(k, {})
        adj = {o: p / max(b.get(o, 1 / len(pr)), 0.5 / len(pr)) ** 0.5 for o, p in pr.items()} if pr else {}
        s = sum(adj.values()) or 1
        out[k] = {o: v / s for o, v in adj.items()}
    return out


# An option counts when it is within REL of the top option. 0.7 with raw answers called the invited tools nearly as
# often as 0.5 with calibrated ones (49 vs 50 of 55 held-out) with a fifth fewer uninvited ones (eval/design_settings.py).
REL = float(os.environ.get("DESIGN_REL", "0.7"))
# The neutral-input correction is off by default: on Von it can do harm (arXiv 2610.02586), and on d1 it added
# uninvited tools without adding invited ones. DESIGN_CALIBRATION=on restores it.
CALIBRATE = os.environ.get("DESIGN_CALIBRATION", "off") == "on"


def features(a, engine):
    """{feature: {option: p}}: raw probabilities, or calibrated when DESIGN_CALIBRATION=on. With STANCE_GATE=on, what
    the question takes for granted counts only when its stance is to assume or check a claim (being tested:
    docs/research/misconception-checks.md)."""
    if ROWS:
        return from_rows(a)
    f = calibrated(a, engine) if CALIBRATE else {k: _probs(a.get(k)) for k in FEATURES}
    if os.environ.get("STANCE_GATE") == "on" and not ({"assumes", "check"} & active(f, "f:stance")):
        f["f:assumes"] = {"none": 1.0}
    return f


def active(f, k, rel=None):
    rel = REL if rel is None else rel
    """Options of feature k that Von ranks near the top: within `rel` of the top option (multi-intent: Quda).
    Two-option features take only the top option."""
    pr = f.get(k) or {}
    if not pr:
        return set()
    if ROWS:  # each row already passed its own threshold: every option present holds
        return {o for o, p in pr.items() if p > 0}
    top = max(pr.values())
    if len(pr) == 2:  # a yes/no feature counts only when it is the more likely answer
        rel = 1.0
    return {o for o, p in pr.items() if p >= rel * top}


# ---------------------------------------------------------------- the design table
# dynamic -> the feature values that call for it. A dynamic is on when any of its values is active. Each row is
# one documented mapping (docs/tools-framework.md section 3).
TABLE = {
    "noise": [("f:intent", "change"), ("f:time", "change"), ("f:target", "past"), ("f:assumes", "real_change")],
    "ties": [("f:intent", "rank"), ("f:rank", "yes"), ("f:assumes", "unique_best")],
    "gap": [("f:intent", "compare_groups"), ("f:target", "group"), ("f:assumes", "gap_moved")],
    "spread": [("f:measure", "spread"), ("f:assumes", "all_alike"), ("f:everyone", "yes"), ("f:unit", "individual")],
    # a single result reads best against the achievement levels (score reports: Hambleton & Zenisky 2013)
    "levels": [("f:measure", "levels"), ("f:target", "cut"), ("f:assumes", "prof_grade"), ("f:intent", "describe")],
    "who": [("f:measure", "who"), ("f:assumes", "schools_cause"), ("f:target", "other_test")],
}
# facts parsed from the question's words (how many places it names), not judgments: places that test different
# students can differ for that reason alone, so comparing places calls for who was tested
FACT_ROWS = {"who": lambda facts: facts.get("n_places", 0) >= 2}
TOOL = {"noise": "trend", "ties": "uncertainty", "gap": "gap", "spread": "distribution", "levels": "levels", "who": "who"}

# A misreading flagged from the question's wording (compose.literacy: wording cues and the small flag classifier)
# joins the row of its gap as a reading taken for granted, and stands for the same reading the literal rows give.
FLAG_GAP = {"significance": "noise", "ranking": "ties", "gap_direction": "gap", "average_spread": "spread", "simpson": "spread",
            "proficient_grade": "levels", "pct_change": "levels", "composition": "who", "state_test": "who", "causal": "who"}
FLAG_READING = {"significance": ("f:assumes", "real_change"), "ranking": ("f:assumes", "unique_best"),
                "proficient_grade": ("f:assumes", "prof_grade"), "gap_direction": ("f:assumes", "gap_moved"),
                "causal": ("f:assumes", "schools_cause"), "composition": ("f:assumes", "schools_cause"),
                "average_spread": ("f:everyone", "yes"), "simpson": ("f:everyone", "yes"), "state_test": ("f:target", "other_test")}

# ---------------------------------------------------------------- show or offer (docs/research/how-many-tools.md)
# Each reading behind a row has a kind. A tool is shown when the question takes the misreading for granted (invited)
# or asks for the tool's subject outright (requested), up to MAX_SHOWN such tools, strongest first; a tool called only
# by a related reading is offered. The trend and the achievement levels are a score report's standard views and are
# shown whenever their row is called. Extra material lowers learning (Mayer's coherence principle), and learners
# rarely open help they did not ask for (Aleven et al. 2003), so a tool for a misreading taken for granted is shown.
STANDARD_VIEWS = {"trend", "levels"}
MAX_SHOWN = 2
REASON_RANK = {"invited": 2, "requested": 1, "related": 0}
INVITED = ("assumes=", "everyone=", "unit=individual")
REQUESTED = ("measure=", "intent=rank", "intent=compare_groups", "target=group", "target=cut", "target=other_test", "rank=yes")


def reason(why):
    """The strongest kind among a row's readings. A reading from a literal row whose threshold is not certified only
    offers its tool (docs/scope.md, milestone 3)."""
    why = [r for r in why if not r.endswith("(uncertified)")]
    if any(r.startswith(INVITED) or r == "kept from the previous question" for r in why):
        return "invited"
    if any(r.startswith(REQUESTED) for r in why):
        return "requested"
    return "related"


def dynamics(f, rel=None, facts=None):
    rel = REL if rel is None else rel
    """{dynamic: [the feature values behind it]} for every dynamic the question calls for."""
    act = {k: active(f, k, rel) for k in FEATURES}
    out = {}
    for dyn, rows in TABLE.items():
        why = [f"{k[2:]}={v}" + ("" if trusted(k, v) else " (uncertified)") for k, v in rows if v in act[k]]
        if facts is not None and dyn in FACT_ROWS and FACT_ROWS[dyn](facts):
            why.append("names 2+ places")
        if why:
            out[dyn] = why
    # a question that calls for no dynamic still gets a score report's standard views: the trend and what the
    # score means against the achievement levels (Hambleton & Zenisky 2013)
    return out or {"noise": ["default report view"], "levels": ["default report view"]}


def strength(f, dyn):
    """How strongly the question calls for a dynamic: the best calibrated probability among its rows."""
    return max((f.get(k, {}).get(v, 0.0) for k, v in TABLE[dyn]), default=0.0)


def settings(f, facts_by_id):
    """Tool feature values (T and G dimensions) from question features plus data facts."""
    act = {k: active(f, k) for k in FEATURES}
    ch = facts_by_id.get("change") or {}
    s = {}
    claim = "assumes" in act["f:stance"] or "check" in act["f:stance"]
    # T4 + G2: a claimed change the data can't confirm opens with the band and the simulator (problematize)
    if "real_change" in act["f:assumes"] or "change" in act["f:intent"] or "change" in act["f:time"]:
        s["band_on"] = True
        if claim and ch.get("sig") == "ns":
            s["simulate"] = True
    # T2: a ranking question or a "best" claim reads ranks, with their ranges
    if act["f:intent"] & {"rank"} or "yes" in act["f:rank"] or "unique_best" in act["f:assumes"]:
        s["rank_preset"] = True
    # T1: "everyone moved alike" splits by group
    if "all_alike" in act["f:assumes"] or "yes" in act["f:everyone"]:
        s["split"] = True
    # G1 (Ceneda 2017): open target -> offer paths; named target -> orient only
    s["guidance"] = "direct" if "open" in act["f:known"] and "named" not in act["f:known"] else "orient"
    # G5: reading beyond the data gets a limit-of-inference line
    s["beyond"] = "beyond" in act["f:reading"]
    s["followup"] = "followup" in act["f:followup"] and "new" not in act["f:followup"]
    # T4 uncertainty (docs/research/uncertainty-by-question.md)
    change_q = bool({"change"} & act["f:intent"] or "change" in act["f:time"] or "past" in act["f:target"])
    # a change question gets a band around the base year: inside it = not a measurable change
    s["baseline_band"] = change_q
    # "is it real?" and claims get animated plausible outcomes (HOPs: Hullman 2015; Kale et al. 2019)
    s["hops"] = claim or "real_change" in act["f:assumes"]
    # a claimed change gets the lineup: the real result hidden among no-change worlds (Buja 2009; Wickham 2010)
    s["lineup"] = claim and (change_q or "real_change" in act["f:assumes"])
    # about individual students, or everyone: show the spread of students beside the average's range
    s["outcome"] = "individual" in act["f:unit"] or "yes" in act["f:everyone"]
    return s


def evidence(facts_list):
    """How clear the data is about the main change: clearly real, clearly not, or borderline. Borderline results are
    where animated outcomes and soft edges beat hard bands (Helske et al. 2021; Kale et al. 2019)."""
    ch = next((f for f in facts_list if f.get("id") == "change"), None)
    if not ch or ch.get("low") is None:
        return None
    m = (ch["high"] - ch["low"]) / 2
    r = abs(ch["diff"]) / m if m else 0
    return "real" if r >= 1.5 else "not" if r <= 0.5 else "borderline"


# ---------------------------------------------------------------- worry questions (Gal 2002)
# What the question takes for granted (Von's reading) brings up the matching worry question on the tool that can
# answer it: a problematizing prompt, not a correction (Reiser 2004). One per tool.
WORRY = [
    (("f:assumes", "schools_cause"), "who", "What else could explain the difference? Places differ in who is tested, family income and more."),
    (("f:assumes", "real_change"), "trend", "Could this change be chance? Is it bigger than the chance band?"),
    (("f:assumes", "unique_best"), "uncertainty", "Are the places near the top really different, or statistically tied?"),
    (("f:assumes", "all_alike"), "distribution", "Is an average the right summary? Did low and high scorers move the same way?"),
    (("f:everyone", "yes"), "distribution", "Is an average the right summary? Did low and high scorers move the same way?"),
    (("f:assumes", "prof_grade"), "levels", "What does Proficient mean here? It is a high bar, not grade level."),
    (("f:assumes", "gap_moved"), "gap", "Did the gap really move, and which group moved?"),
    (("f:target", "other_test"), "levels", "Do the two tests measure the same thing, with the same bar for Proficient?"),
    (("f:reading", "beyond"), "who", "What would you need to know to say why? NAEP shows what changed, not what caused it."),
]


def worries(f):
    """{tool: worry question} for what Von reads the question as taking for granted."""
    act = {k: active(f, k) for k in FEATURES}
    out = {}
    for (k, v), tool, text in WORRY:
        if v in act[k] and tool not in out:
            out[tool] = text
    return out


# ---------------------------------------------------------------- civic statistics facets (Gal, Nicholson & Ridgway)
# Which facets a question engages, read from Von's features rather than from keywords. They steer the methods links
# and group follow-ups offered.
CIVIC = {
    "society_policy": [("f:assumes", "schools_cause")],
    "critical": [("f:stance", "check")],
    "stats_risk": [("f:assumes", "real_change"), ("f:assumes", "unique_best")],
    "representations": [("f:measure", "spread"), ("f:everyone", "yes")],
    "methodology": [("f:measure", "who"), ("f:target", "other_test")],
    "official": [("f:measure", "levels"), ("f:assumes", "prof_grade"), ("f:target", "cut")],
    "context": [("f:intent", "compare_groups"), ("f:target", "group")],
}


def civic(f):
    act = {k: active(f, k) for k in FEATURES}
    return {facet for facet, rows in CIVIC.items() if any(v in act[k] for k, v in rows)}

