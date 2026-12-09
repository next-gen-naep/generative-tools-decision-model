"""
Typo check: the share of a question's words that are not recognized (docs/scope.md; eval/results/rows_robust_d1-2b.txt).

The decision models read misspelled questions less precisely: heavy typos cut the rows' precision at their cutoffs by
5-40 points while keeping their ranking. When a question has many unrecognized words, the app offers the tools its
readings call for instead of showing them (compose.py), as low-confidence inferences should be suggested rather than
applied (Horvitz 1999). Code only; no model.

Recognized = in the system word list (/usr/share/dict/words, if present), a light inflection of a listed word, a NAEP
or catalog term, or a number. Words of fewer than 3 letters are ignored. Without a word list the check never fires.
"""
import re
from pathlib import Path

TYPO_SHARE = 0.15     # earlier research: flags 92% of typo versions and 6% of clean questions (before catalog names)
MIN_WORDS = 4         # too few words to judge: never fires

_WORDS: set[str] = set()
_DICT = Path("/usr/share/dict/words")
if _DICT.exists():
    _WORDS = {w.strip().lower() for w in _DICT.read_text(errors="ignore").split()}

# NAEP, education and everyday terms missing from the system list
_TERMS = set("""naep tuda nces nagb dodea staar mcas parcc smarter balanced proficient proficiency percentile percentiles
covid pandemic online ipad ipads tablet tablets ell ells iep ieps esl stem algebra geometry civics math maths
graders grader kindergarten preschool homeschool homeschooled charter charters subgroup subgroups demographic
demographics socioeconomic statewide nationwide nationally districtwide superintendent superintendents legislature
legislators policymakers dataset datasets website app apps email ok okay vs etc pct percent percentage
standardized scaled scorers lowest highest biggest smallest worst best avg pts isd bie subscale subscales pisa timss pirls""".split())

_TOKEN = re.compile(r"[A-Za-z][A-Za-z'’]+")


def _catalog_terms():
    import catalog as C
    out = set()
    for names in (C.JURIS.values(), [s["label"] for s in C.SUBJECTS.values()], [g["label"] for g in C.GROUPS.values()]):
        for n in names:
            out |= {w.lower() for w in _TOKEN.findall(str(n))}
    return out


_KNOWN: set[str] | None = None


def _known(w):
    global _KNOWN
    if _KNOWN is None:
        _KNOWN = _TERMS | _catalog_terms()
    if w in _WORDS or w in _KNOWN:
        return True
    for suf, add in (("'s", ""), ("’s", ""), ("s", ""), ("es", ""), ("ies", "y"), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"),
                     ("ly", ""), ("er", ""), ("est", ""), ("n't", ""), ("'re", ""), ("'ve", ""), ("'ll", ""), ("'d", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 2:
            stem = w[: -len(suf)] + add
            if stem in _WORDS or stem in _KNOWN:
                return True
    return False


def unknown_share(prompt):
    """(share of words of 3+ letters that aren't recognized, those words); share 0 when there's no word list."""
    if not _WORDS:
        return 0.0, []
    words = [w.lower().strip("'’") for w in _TOKEN.findall(prompt) if len(w) >= 3]
    if len(words) < MIN_WORDS:
        return 0.0, []
    unknown = [w for w in words if not _known(w)]
    return len(unknown) / len(words), unknown


def heavy(prompt):
    s, _ = unknown_share(prompt)
    return s >= TYPO_SHARE
