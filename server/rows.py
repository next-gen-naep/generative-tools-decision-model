"""The literal questions the decision model answers about a user's question (docs/scope.md, milestone 1).

Each row is one positive, literal, single-cue question that feeds exactly one decision in code (docs/research/
papers/SYNTHESIS.md): no negation, no "none of these" options, option names that match their descriptions, short
fixed lists. Code combines the answers with NAEP's own facts; an assumption counts as invited only when the
question states it and the data disagrees.

Each row also carries three or more paraphrases of its instruction, used only by the flip tests (eval/rows_flip.py).
"""
import decide as D

# id: (instruction, options or None for yes/no, [paraphrases])
ROWS = {
    "r:subject": ("Which school subject does the question name?", {
        "math": "Mathematics, math or algebra",
        "reading": "Reading or literacy",
        "science": "Science",
        "history": "U.S. history or American history",
        "civics": "Civics or government",
    }, ["Which subject is the question about?", "What school subject does the question mention?",
        "Which subject's test results does the question ask for?"]),
    "r:levels": ("Does the question ask about the share of students at Basic, Proficient or Advanced?", None,
                 ["Does the question ask what percent of students reach Basic, Proficient or Advanced?",
                  "Is the question about how many students are Proficient, Basic or Advanced?",
                  "Does the question ask about achievement levels such as Proficient?"]),
    "r:spread": ("Does the question mention low scorers, high scorers or percentiles?", None,
                 ["Does the question talk about the lowest or highest performing students, or percentiles?",
                  "Is the question about students at the top or bottom of the score range?",
                  "Does the question refer to percentiles, low performers or high performers?"]),
    "r:change": ("Does the question ask whether scores went up or down over time?", None,
                 ["Is the question about scores rising or falling over the years?",
                  "Does the question ask how results changed over time?",
                  "Does the question ask if scores improved or declined?"]),
    "r:rank": ("Does the question ask which place is highest, lowest or ranked first?", None,
               ["Does the question ask which state or district scores best or worst?",
                "Is the question about rankings of places?",
                "Does the question ask where a place ranks among others?"]),
    "r:groups": ("Does the question compare two groups of students?", None,
                 ["Does the question compare student groups, such as by race, income or gender?",
                  "Is the question about a difference between two groups of students?",
                  "Does the question ask how one group of students compares with another?",
                  "Does the question name a student group, such as girls, Black students or students in poverty?",
                  "Does the question ask about a gap between groups of students?",
                  # says outright that places are not groups: d1-2B read "Massachusetts is #1 and New Jersey #3" as
                  # comparing groups (eval/results/rows_groups_wording.txt: F1 0.68 -> 0.70 on the tuning labels)
                  "Does the question compare groups of students, such as by race, income or gender, rather than places?"]),
    "r:places": ("Does the question compare two or more places?", None,
                 ["Does the question compare states, districts or cities with each other?",
                  "Is the question about how one place compares with another place?",
                  "Does the question name two or more places to compare?"]),
    "r:nation": ("Does the question compare a place with the nation?", None,
                 ["Does the question compare a state or district with the national average?",
                  "Is the question about how a place compares with the country as a whole?",
                  "Does the question ask whether a place is above or below the nation?"]),
    "r:how": ("Does the question ask how NAEP works or what a term means?", None,
              ["Is the question about how the test works or what a word means?",
               "Does the question ask for an explanation of NAEP or of a term?",
               "Does the question ask what something means or how NAEP is done?",
               "Does the question ask what a word or term means?",
               "Does the question ask how NAEP tests, samples or scores students?"]),
    "r:states": ("Does the question state a conclusion or ask a question?", {
        "states": "It states a conclusion as true",
        "asks": "It asks a question without stating a conclusion",
    }, ["Is the question making a claim or asking for information?",
        "Does the person assert something, or ask about it?",
        "Does the text state a conclusion, or ask a question?"]),
    "r:claims_change": ("Does the question say a score rose, fell or differs?", None,
                        ["Does the question claim that scores went up, went down or are different?",
                         "Does the question state that a result increased, decreased or differs?",
                         "Does the question say that scores changed or differ between places or groups?"]),
    "r:claims_best": ("Does the question name a place as best, worst, top or last?", None,
                      ["Does the question call a place the best, the worst, number one or last?",
                       "Does the question say a place is at the top or the bottom?",
                       "Does the question name a best or worst state or district?"]),
    "r:claims_all": ("Does the question say every student, every group or all kids?", None,
                     ["Does the question talk about all students, every group or everyone?",
                      "Does the question use words like every student, all groups or all kids?",
                      "Does the question make a statement about every student or every group?",
                      "Does the question use the word all or every?",
                      "Does the question say something is true for all students?"]),
    "r:claims_grade_level": ("Does the question treat Proficient as grade level or passing?", None,
                             ["Does the question say Proficient means at grade level or passing?",
                              "Does the question equate Proficient with grade level?",
                              "Does the question describe Proficient as passing or as grade level?"]),
    "r:causal": ("How does the question link schools, teachers or a policy to scores?", {
        "direct": "It says schools, teachers or a policy caused the scores",
        "hedged": "It suggests schools, teachers or a policy may have affected the scores",
        "correlational": "It notes scores go together with schools, teachers or a policy, without saying why",
        "unlinked": "It doesn't link schools, teachers or a policy to scores",
    }, ["What does the question say about schools, teachers or policies and scores?",
        "How does the question connect schools, teachers or a policy with results?",
        "Does the question credit or blame schools, teachers or a policy for scores, and how strongly?"]),
    "r:claims_gap": ("Does the question say a gap closed, narrowed or widened?", None,
                     ["Does the question claim a gap between groups got smaller or bigger?",
                      "Does the question state that a gap closed or grew?",
                      "Does the question say the difference between groups narrowed or widened?"]),
    "r:state_test": ("Does the question mention a state's own test?", None,
                     ["Does the question name a test a state gives, such as STAAR or MCAS?",
                      "Does the question bring up results from a state's own exam?",
                      "Does the question compare NAEP with a state's own test?"]),
    # What the question asks about the claim it carries: a check of the claim, or a follow-up that takes it as given.
    # Separates doubting from assuming twins where stance framings fail (eval/results/rows_risk_d1.txt).
    "r:ask": ("What does this sentence ask?", {
        "whether": "Whether something is true, fair or real",
        "followup": "Why, how much, or what to do about something taken as true",
    }, ["What does the question ask?",
        "What is the person asking for?",
        "Which best describes what the question asks?"]),
    "r:survey": ("Does the question ask for answers people gave on surveys?", None,
                 ["Is the question about survey or questionnaire answers?",
                  "Does the question ask about what students or teachers reported on surveys?",
                  "Does the question ask for survey results rather than test scores?"]),
    "r:followup": ("Does the question continue the previous question?", None,
                   ["Is the question a follow-up to an earlier question?",
                    "Does the question build on the question asked before it?",
                    "Does the question only make sense after an earlier question?"]),
    "r:naep": ("Is the question about NAEP or education data?", None,
               ["Is the question about test scores or education?",
                "Does the question concern NAEP results or schooling data?",
                "Is the question related to student achievement data?"]),
}


import json
import os
from pathlib import Path

# Frozen wording and option order per row, chosen on the labeled tuning half (eval/rows_choose.py).
# ROWS_FROZEN picks another model's frozen set, e.g. frozen_d1-2b.json.
_FROZEN_P = Path(__file__).parent / "frozen" / os.environ.get("ROWS_FROZEN", "frozen.json")
FROZEN = json.loads(_FROZEN_P.read_text()) if _FROZEN_P.exists() else {}
LIVE = [k for k in ROWS if k in FROZEN] or list(ROWS)


def question(row_id, variant=None, reverse=False):
    """The wire question for a row; `variant` picks a paraphrase (0-2), `reverse` reverses the option order."""
    ask, opts, para = ROWS[row_id]
    if variant is not None:
        ask = para[variant]
    if opts is None:
        return D.noul(ask)
    items = list(opts.items())
    return D.choice(ask, dict(reversed(items) if reverse else items))


def questions():
    """The frozen rows as wire questions. A choice row frozen to "both" orders is asked twice (k and k~rev)."""
    out = {}
    for k in LIVE:
        f = FROZEN.get(k, {})
        out[k] = question(k, f.get("variant"), reverse=f.get("order") == "reversed")
        if f.get("order") == "both":
            out[k + "~rev"] = question(k, f.get("variant"), reverse=True)
    return out


def combine(answers):
    """Fold each "both orders" pair back into one answer with averaged probabilities."""
    out = {k: a for k, a in answers.items() if not k.endswith("~rev")}
    for k in list(out):
        b = answers.get(k + "~rev")
        if b and "probabilities" in out[k]:
            pa, pb = out[k]["probabilities"], b["probabilities"]
            probs = {o: (pa[o] + pb.get(o, 0)) / 2 for o in pa}
            top = max(probs, key=probs.get)
            out[k] = {**out[k], "value": top, "p": probs[top], "probabilities": probs}
    return out
