"""
The learner profile: how each tool is shown to this person (docs/literacy-plan.md, step 1).

Which tools appear is decided elsewhere (rows -> feature readings -> design table) and nothing here changes it.
This module reads three things about the person, from the question's wording and the session so far, for the
parts table (step 2) to set where each tool starts:

  stat      statistical literacy, 1-6 (Watson & Callingham), from compose.literacy, unchanged
  vis       visualization literacy: none / read / between / beyond (Curcio), from compose.vis_literacy, unchanged
  unc       uncertainty literacy: exact / doubts / names / technical, the existing uncertainty word lists regrouped;
            a session floor keeps the highest level of the last three questions, so a plain follow-up ("and
            reading?") doesn't send a technical reader back to the start
  evidence  per dynamic (noise, ties, spread, gap, levels, who): wording that shows the person reasons about it,
            cards they opened about it, minus misreadings of it they took for granted. Replaces the uses:* model
            questions, which fire on 29-66% of questions showing no such reasoning (eval/results/uses_fire_rate.txt).
            Lineup picks and tool use join in step 4.

Wording is a weak sign of what someone knows (docs/research/papers/literacy-adaptive-tools.md), so these readings
only set defaults that are easy to undo; performance drives fading once it is recorded.
Code only: no model is asked anything. LEARNER=on adds the profile to the spec's trace.
"""
import os
import re

ON = os.environ.get("LEARNER", "off") == "on"

UNC_LEVELS = ["exact", "doubts", "names", "technical"]
# what each uncertainty view shows, for the person to see and change (the support control on the page)
UNC_VIEWS = {
    "exact": ("Counts", "A sentence counting 20 new samples, with plausible lines to play"),
    "doubts": ("Chance band", "The chance band, with plausible lines"),
    "names": ("Significance", "The chance band and NAEP's significance marks"),
    "technical": ("Standard errors", "Band, marks, the change's standard error and z"),
}
UNC_NOTES = {
    "exact": "takes the numbers as exact",
    "doubts": "asks whether a result is real, in everyday words",
    "names": "names uncertainty: margin of error, chance, confidence",
    "technical": "uses technical ideas: significance, standard error, intervals",
}
DYNAMICS = ("noise", "ties", "spread", "gap", "levels", "who")
FLOOR_SPAN = 3   # earlier questions whose uncertainty level sets the floor

# technical uncertainty ideas (the uncertainty half of compose._TECH6; percentiles and SDs describe spread, not error)
_UNC_TECH = re.compile(r"significan\w*|statistically (different|distinguishable)|standard errors?|\bSEs?\b|confidence intervals?|\bCIs?\b|sampling (error|variab\w*|varian\w*)|"
                       r"sample sizes?|effect sizes?|p[- ]?values?|posterior|bayes\w*|credible|plausible values|jackknife|"
                       r"replicate weights|shrinkage|shr(ink\w*|unk) (the )?(estimates?|toward)|minimum detectable|small area|multilevel|hierarchical model", re.I)

# named uncertainty the literacy list misses ("is it basically a statistical tie?")
_UNC_NAMES = re.compile(r"\bstatistical(ly)? (tie|tied|dead heat)\b|\bwithin (the )?(error|noise)\b|\bjust luck\b", re.I)
# doubts in everyday words about whether a result itself is real or settled (eval/LABELING.md expected_unc). Doubts
# about causes, comparability or definitions ("is Massachusetts really ahead because of its teachers?") are critical
# thinking but not uncertainty, so the literacy read's broad doubt list isn't used here (it read 56 questions as
# doubts where two labelers saw 3: eval/results/unc_literacy_check.txt)
_UNC_DOUBT = re.compile(r"\b(really|actually|truly) (drop\w*|f[ae]ll\w*|rise|rose|risen|improv\w*|gain\w*|declin\w*|go(ne)? (up|down)|went (up|down)|"
                        r"chang\w*|differ\w*|beat\w*|ahead|behind|better|worse|distinguishable|tied|higher|lower|lead\w*)\b|"
                        r"\breal (difference|change|gap|decline|drop|gain|improvement|increase|decrease)\b|\breliab\w*|\bfluke\b|"
                        r"\bhow (certain|sure)\b|\bcertainty\b|\b(could|might) (it|that|this|they) be (wrong|off|luck\w*)\b|"
                        r"\btrust (the|this|that|these) (number|result|ranking|score)s?\b|\bmeaningful (difference|change|gap|drop|gain)\b|"
                        r"\b(is|was) (that|this|the) (difference|change|gap|drop|gain|lead|rank\w*) (real|meaningful|for real|settled)\b|"
                        r"\bis (that|this|the) (rank\w*|lead|difference|gap) (even )?meaningful\b", re.I)

# wording that shows the person reasons about a dynamic (beyond the uncertainty level, which feeds noise)
_RANK = re.compile(r"\b(rank\w*|tied|ties|top|best|worst|first|last|number one|#\s?1)\b", re.I)
_GAP = re.compile(r"\bgaps?\b|closer together|further apart", re.I)
_SPREAD = re.compile(r"percentiles?|distribution|spread|low(er|est)?[- ]scor\w*|high(er|est)?[- ]scor\w*|"
                     r"top (10|ten|quarter)|bottom (10|ten|quarter)|struggling (students|readers|kids)", re.I)
_LEVELS_OK = re.compile(r"(at or )?above (naep )?(basic|proficient|advanced)|(basic|proficient|advanced) or above|"
                        r"below (naep )?basic|percent(age)? (at|scoring) (or above )?(basic|proficient|advanced)|"
                        r"share (of students )?(at|reaching)", re.I)

# a misreading taken for granted counts against its dynamic (compose literacy flag ids)
FLAG_DYN = {"significance": "noise", "ranking": "ties", "average_spread": "spread", "simpson": "spread",
            "gap_direction": "gap", "proficient_grade": "levels", "pct_change": "levels", "composition": "who",
            "causal": "who"}
# opening an explanation card about a dynamic counts toward it (support card ids, server/catalog.py SUPPORTS)
CARD_DYN = {"significance": "noise", "rank_uncertainty": "ties", "state_comparisons": "ties", "average_spread": "spread",
            "simpson": "spread", "group_gaps": "gap", "gap_direction": "gap", "achievement_levels": "levels",
            "pct_change": "levels", "composition": "who", "causation": "who", "suppression": "who"}

W_WORDING, W_CARD, W_FLAG = 1.0, 0.5, -0.5
# what the person did inside a tool (the page records "kind:tool" in the session history; step 4). A lineup pick is
# performance, the strongest evidence; playing plausible lines, drawing samples and switching the band are use.
W_DID = {"lineup_right": 1.0, "lineup_wrong": -0.5, "hops": 0.5, "samples": 0.5, "band": 0.5}
TOOL_DYN = {"trend": "noise", "simulate": "noise", "keystat": "noise", "uncertainty": "ties", "districts": "ties", "map": "ties",
            "compare": "ties", "gap": "gap", "distribution": "spread", "levels": "levels", "who": "who"}


def unc_level(prompt):
    """exact / doubts / names / technical, from the existing word lists (compose._UNC_STRONG, _UNC_WEAK, _DOUBT)."""
    import compose as X
    if _UNC_TECH.search(prompt):
        return "technical"
    if X._UNC_STRONG.search(prompt) or _UNC_NAMES.search(prompt):
        return "names"
    if _UNC_DOUBT.search(prompt):
        return "doubts"
    return "exact"


def wording_evidence(prompt, flags=()):
    """{dynamic: score} from one question: reasoning shown (+1 each) and misreadings taken for granted (-0.5 each)."""
    import compose as X
    u = unc_level(prompt)
    doubts = u != "exact"
    ev = dict.fromkeys(DYNAMICS, 0.0)
    if u in ("names", "technical"):
        ev["noise"] += W_WORDING
    if _RANK.search(prompt) and doubts:
        ev["ties"] += W_WORDING
    if _GAP.search(prompt) and doubts:
        ev["gap"] += W_WORDING
    if _SPREAD.search(prompt):
        ev["spread"] += W_WORDING
    if _LEVELS_OK.search(prompt) and "proficient_grade" not in flags:
        ev["levels"] += W_WORDING
    if X._AWARE_COMPOSITION.search(prompt):
        ev["who"] += W_WORDING
    for f in set(flags):
        if f in FLAG_DYN:
            ev[FLAG_DYN[f]] += W_FLAG
    return ev


def _stat_of(prompt):
    """Statistical literacy index (0-5) of an earlier question, read the way the app read it then (the lit:* model
    questions are fixed defaults, so the wording and the flag classifier decide)."""
    import compose as X
    return X.literacy(prompt, X.with_defaults({}), X.ground(prompt))["level_index"]


def profile(prompt, lit, history=None, ov=None):
    """The learner profile for this question, given compose.literacy's read, the session history the page sends
    (each entry: prompt, flags, opened, did, ...) and the person's own choices (ov["unc"]: their uncertainty view)."""
    history = [h for h in (history or []) if isinstance(h, dict)]
    vis = lit.get("vis") or {}
    flags = [m["id"] for m in lit.get("misconceptions") or []]
    u_now = unc_level(prompt)
    earlier = [unc_level(h["prompt"]) for h in history[-FLOOR_SPAN:] if h.get("prompt")]
    u = max([u_now] + earlier, key=UNC_LEVELS.index)
    unc_by = "model"
    if (ov or {}).get("unc") in UNC_LEVELS:  # the person chose their uncertainty view (open learner model)
        u, unc_by = ov["unc"], "you"
    # statistical literacy keeps the session's level too ("could that just be chance?" has no data words), unless
    # this question takes a misreading for granted, which is the reading that matters now
    s_now = lit.get("level_index", 3)
    s_floor = max([_stat_of(h["prompt"]) for h in history[-FLOOR_SPAN:] if h.get("prompt")] or [s_now])
    s_eff = s_now if flags or s_floor <= s_now else s_floor
    ev = wording_evidence(prompt, flags)
    basis = {d: [] for d in DYNAMICS}
    for d, v in ev.items():
        if v:
            basis[d].append(f"this question {v:+g}")
    for i, h in enumerate(history, 1):
        back = len(history) - i + 1
        if h.get("prompt"):
            for d, v in wording_evidence(h["prompt"], h.get("flags") or []).items():
                if v:
                    ev[d] += v
                    basis[d].append(f"{back} back {v:+g}")
        for c in set(h.get("opened") or []):
            if c in CARD_DYN:
                ev[CARD_DYN[c]] += W_CARD
                basis[CARD_DYN[c]].append(f"opened '{c}' {W_CARD:+g}")
        for did in set(h.get("did") or []):
            kind, _, tool = str(did).partition(":")
            if kind in W_DID and tool in TOOL_DYN:
                ev[TOOL_DYN[tool]] += W_DID[kind]
                basis[TOOL_DYN[tool]].append(f"{kind} in {tool} {W_DID[kind]:+g}")
    return {
        "stat": s_eff + 1, "stat_index": s_eff, "stat_now": s_now + 1, "stat_floor": s_eff != s_now,
        "stat_label": lit.get("level"),
        "vis": vis.get("level"), "vis_flags": {"chart_words": bool(vis.get("chart_terms")), "misleading": bool(vis.get("misleading_aware"))},
        "unc": u, "unc_now": u_now, "unc_note": UNC_NOTES[u],
        "unc_floor": u != u_now and unc_by == "model", "unc_set_by": unc_by,
        "evidence": {d: round(v, 2) for d, v in ev.items()},
        "evidence_basis": {d: b for d, b in basis.items() if b},
    }


# =========================================================================== the parts table (step 2)
# Where each tool starts for this person. Which tools appear is decided before this; these rules set only the parts
# inside a tool: its preset, depth, one-line guide, default toggles, plausible lines, axis note and move count.
# Step 2 moves today's rules here unchanged (eval/spec_snapshot.py: every spec identical); the new rows of
# docs/literacy-plan.md go in from step 5, behind LEARNER=on.

DEPTH_OF_SUPPORT = {"guided": "intro", "standard": "standard", "advanced": "expert"}
DEEPER = {"intro": "standard", "standard": "expert", "expert": "expert"}
MOVE_CAP = {"guided": 2, "standard": 3, "advanced": 5}
MASTERY_DEEPENS = 1.5   # session evidence for a tool's dynamic that deepens it one step
GUIDE_FADES_AFTER = 2   # the one-line guide stops after the tool has been met this many times
_SIG_WORDS = re.compile(r"error bars?|significan", re.I)
_COMPARE_SIG_WORDS = re.compile(r"error bars?|confidence|significan", re.I)


def depth(support, set_by_you, stat_index, mastery=0.0):
    """intro / standard / expert. The person's own support level if they set one; else the literacy level
    (Watson & Callingham index 0-2 intro, 3-4 standard, 5 expert), one step deeper when the session shows they
    reason about this tool's dynamic."""
    if set_by_you:
        return DEPTH_OF_SUPPORT[support]
    base = "intro" if stat_index <= 2 else "expert" if stat_index >= 5 else "standard"
    return DEEPER[base] if mastery >= MASTERY_DEEPENS else base


def preset(tid, p, support, stat_index, prompt, misconceptions=()):
    """The literacy rules on a tool's preset, after the consistency rules in compose._preset."""
    if tid == "answer":
        p = "technical" if support == "advanced" else "plain"
    if tid == "trend" and support == "guided" and p == "rigorous":
        p = "explore"
    if tid == "trend" and support == "advanced" and p in ("glance", "explore"):
        p = "rigorous"
    if tid == "compare" and support == "advanced" and p == "bars":
        p = "significance"
    if tid == "trend" and stat_index == 4 and p in ("glance", "explore"):
        p = "rigorous"  # a critical question: show which changes are real
    if tid == "compare" and (stat_index == 4 or _COMPARE_SIG_WORDS.search(prompt)) and p in ("bars", "ranked"):
        p = "significance"
    if tid == "trend" and stat_index <= 1 and p == "rigorous":
        p = "explore"
    if tid == "uncertainty" and stat_index == 4 and "ranking" not in misconceptions:
        p = "probability"  # a critical question in everyday words: how sure we can be, not posterior machinery
    if tid == "compare" and re.search(r"bar (chart|graph)|the bars", prompt, re.I) and p in ("dots", "difference"):
        p = "bars"  # the question names bar charts (visualization literacy)
    return p


def parts(tid, *, support, set_by_you, stat_index, prompt, mastery, seen, n_years, band_on, guided, guides):
    """{toggles: {name: True}, depth, guide} for one tool. `guided`: the tool takes depth and guides (new arm, a
    tool with a guide); `seen`: times the person met it this session; `band_on`: the question's features call for
    the chance band."""
    out = {"toggles": {}}
    if tid == "trend" and (stat_index >= 4 or _SIG_WORDS.search(prompt)):
        out["toggles"]["show_significance"] = True
    if tid == "trend" and band_on:
        out["toggles"]["show_band"] = True
    if guided:
        d = depth(support, set_by_you, stat_index, mastery)
        out["depth"] = d
        if d == "intro" and seen < GUIDE_FADES_AFTER:
            out["guide"] = guides[tid]
        if tid == "trend" and n_years >= 2:
            if d == "intro":
                out["toggles"]["show_band"] = True
            if d == "expert":
                out["toggles"]["show_significance"] = True
    return out


def hops(question_wants, tool_depth):
    """Plausible lines: when the question's features ask "is it real?", and at intro depth (Kale et al. 2019)."""
    return bool(question_wants.get("hops") or (question_wants and tool_depth == "intro"))


def axis_note(vis):
    """The axis note, for questions that ask whether a chart could mislead (CALVI, Ge et al. 2023)."""
    return bool((vis or {}).get("misleading_aware"))


# =========================================================================== readings restored in code (step 3)
# The rows default fixes three feature readings (design.from_rows): f:reading = between, f:unit = group,
# f:known = named. Code can read them from the wording instead. They feed only how tools are shown (design
# settings and worry questions); which tools appear still uses the rows' readings, untouched.
#   f:reading = beyond  <- the vis-literacy read says "beyond the data" (85% exact on 424 rater-agreed questions)
#   f:unit = individual <- the question is about one student ("my daughter", "a typical 8th grader")
#   f:known = open      <- the question names fewer than two of subject, result, students, place, time
_ONE_STUDENT = re.compile(r"\bmy (child|kid|son|daughter|student)\b(?!'?s (age|grade|class|school|generation|cohort|classmates)\b)|\b(a|one|the|an?) (typical|average|single|random|individual|particular) "
                          r"([A-Z][a-z]+ ){0,2}(student|child|kid|(4th|8th|12th|fourth|eighth|twelfth)[- ]grader|pupil)\b|"
                          r"\b(one|a|an) (student|child|kid|(4th|8th|12th|fourth|eighth|twelfth)[- ]grader)\b(?! group)|"
                          r"\b(pick|picked|choose|chosen) (a|one) (student|kid|child)\b", re.I)
OPEN_BELOW = 0.4


def restored(feats, prompt, lit):
    """The feature readings with the three fixed ones read from the wording (a copy; `feats` is unchanged)."""
    f = dict(feats)
    # "why does my state test say 60%?" asks why two tests differ, which the other-test reading already handles
    if (lit.get("vis") or {}).get("level") == "beyond" and not (feats.get("f:target") or {}).get("other_test"):
        f["f:reading"] = {"beyond": 1.0}
    if _ONE_STUDENT.search(prompt):
        f["f:unit"] = {"individual": 1.0}
    if float((lit.get("components") or {}).get("precision", 1.0)) < OPEN_BELOW:
        f["f:known"] = {"open": 1.0}
    return f


# =========================================================================== new parts rows (step 5, LEARNER=on)
# docs/literacy-plan.md B. Defaults only: every part stays one tap away. Wording is a weak sign of knowledge, so a
# reading only picks the start, and leaving help in costs an expert less than leaving it out costs a novice
# (Tetzlaff et al. 2025).
import math

# the uncertainty picture the trend tool opens on, by uncertainty literacy
UNC_PICTURE = {
    "exact":     {"show_band": False, "show_significance": False, "freq": True,  "autoplay": False, "numbers": False},
    "doubts":    {"show_band": True,  "show_significance": False, "freq": False, "autoplay": True,  "numbers": False},
    "names":     {"show_band": True,  "show_significance": True,  "freq": False, "autoplay": False, "numbers": False},
    "technical": {"show_band": True,  "show_significance": True,  "freq": False, "autoplay": False, "numbers": True},
}
LIMIT = "What would you need to know to say why? NAEP shows what changed, not what caused it."
GUIDE_VIS = ("none", "read")   # readers who ask for a single value get the how-to-read line at first meeting too


def folded(evidence, seen):
    """A guide folds (one tap to reopen) once the person shows they reason about the tool's dynamic (evidence >= 1.5)
    or has met the tool twice, and comes back when evidence turns against them (a misreading taken for granted, a
    wrong lineup pick). Fading on what people do beat fixed schedules (Salden et al. 2008)."""
    return evidence >= MASTERY_DEEPENS or (seen >= GUIDE_FADES_AFTER and evidence >= 0)


def adapt(tid, out, prof, *, seen, evidence, n_years, guided, guides, chosen=False):
    """The new rows on top of `parts` for one tool. Changes `out` in place. `chosen`: the person picked the support
    level themselves, so the level alone decides whether the how-to-read line shows."""
    if guided:
        wants = out.get("depth") == "intro" or (prof.get("vis") in GUIDE_VIS and not chosen)
        out.pop("guide", None)
        if wants and not folded(evidence, seen):
            out["guide"] = guides[tid]
        elif wants:
            out["guide_folded"] = guides[tid]
    # visualization literacy (step 6): exact values on the marks for readers who ask for a value; the change drawn
    # and labeled for readers who compare; axis controls for readers who use chart words or ask whether it misleads
    if tid == "trend":
        if prof.get("vis") in GUIDE_VIS:
            out["marks"] = "values"
        elif prof.get("vis") in ("between", "beyond") and n_years >= 2:
            out["marks"] = "difference"
    if tid in ("trend", "compare") and any((prof.get("vis_flags") or {}).values()):
        out["axis_controls"] = True
    if tid == "trend" and n_years >= 2:
        pic = UNC_PICTURE[prof["unc"]]
        out["toggles"]["show_band"] = pic["show_band"]
        out["toggles"]["show_significance"] = pic["show_significance"]
        out["picture"] = prof["unc"]
    return out


def unc_extra(prof, change, claim, tool_depth):
    """Trend props for the uncertainty picture: plausible lines (offered to every reader who takes numbers as exact,
    paused; playing by themselves for a doubter's claim), the frequency sentence, and the numbers note."""
    pic = UNC_PICTURE[prof["unc"]]
    extra = {"hops": bool(claim or tool_depth == "intro" or prof["unc"] == "exact"),
             "autoplay": bool(pic["autoplay"] and claim)}
    if change and change.get("low") is not None and change.get("high") is not None:
        se = (change["high"] - change["low"]) / 2 / 1.96
        d = change.get("diff", (change["high"] + change["low"]) / 2)
        if se > 0:
            z = d / se
            if pic["freq"]:
                same = round(20 * 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
                way = "up" if d > 0 else "down"
                span = f"from {change['from_year']} to {change['year']}"
                if same >= 20:
                    extra["freq"] = f"If NAEP tested 20 new samples of students, nearly every one would show scores going {way} {span}."
                else:
                    extra["freq"] = (f"If NAEP tested 20 new samples of students, about {same} of the 20 would show scores going {way} "
                                     f"{span}, and about {20 - same} would not.")
                sig = change.get("sig")
                if sig == "ns":  # NAEP's verdict in words beside the count, so 19 of 20 isn't read as settled
                    extra["freq"] += " NAEP's own test asks for more certainty than that and does not call this a measurable change."
                elif sig in ("higher", "lower"):
                    extra["freq"] += " NAEP's own test calls it a measurable change."
            if pic["numbers"]:
                extra["numbers"] = {"diff": round(d, 2), "se": round(se, 2), "z": round(z, 2)}
    return extra


def summary(prof, support, support_by):
    """What the app assumed about the person, for the page's support control (open learner model: Bull & Kay;
    a simple, inspectable model is preferred to an editable one, Hooshyar et al. 2020)."""
    import catalog as C
    return {"unc": prof["unc"], "unc_label": UNC_VIEWS[prof["unc"]][0], "unc_note": prof["unc_note"], "unc_set_by": prof["unc_set_by"],
            "unc_floor": prof["unc_floor"], "unc_options": {k: {"label": a, "desc": b} for k, (a, b) in UNC_VIEWS.items()},
            "stat_label": C.LITERACY_LEVELS[prof["stat_index"]], "stat_note": C.LITERACY_LEVEL_NOTES[prof["stat_index"]],
            "stat_floor": prof["stat_floor"], "vis": prof.get("vis"), "vis_label": C.VIS_LEVELS.get(prof.get("vis"), ""),
            "support": support, "support_by": support_by}
