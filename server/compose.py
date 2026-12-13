"""
Prompt -> bento spec.

    1. ground    code finds literal mentions (place names, grades, years)
    2. decide    ONE decision-model call reads the prompt and answers ~70
                 typed questions: NAEP settings, intent, expertise, which
                 tiles, each tile's preset and toggles, which interpretive
                 supports, methods links and follow-ups are relevant
    3. rules     validity: fix impossible settings, enforce eligibility
    4. fetch     NAEP Data Service (values + the API's significance tests)
    5. filter    drop supports/links/follow-ups the data makes irrelevant
                 (e.g. no "missing values" card when nothing is missing)
    6. assemble  every number in the spec comes from step 4

The model reads only the question. (Feeding it computed data facts as JSON
made its answers markedly worse, so data-dependent choices are rules.)

The model never writes text or numbers. It only scores catalog entries.
"""
import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import catalog as C
import facts as F
import decide as D
import criteria
import design as DS
import learner as LR
import textcheck as TC
import naep as N
import checks as CK
import mapshade as MS

ENABLE = 0.5     # tile/support/link switched on at or above this
OFFER = 0.25     # below ENABLE but above this: offered as an "also available" chip
MAX_TILES = 8
SUPPORT_ON = 0.6  # interpretive supports need a little more confidence: a wrong one misleads
LEAD_CARDS = 2    # cards open by default; the rest fold under "More things to know" (repeated warnings get ignored)

EXPERTISE = ["A casual reader such as a parent, student or journalist",
             "An informed reader such as a teacher, principal or policymaker",
             "A researcher or analyst who wants statistical detail"]

GRADE_CHOICES = {"g4": "4th grade, fourth graders, elementary school",
                 "g8": "8th grade, eighth graders, middle school",
                 "g12": "12th grade, high school seniors",
                 "none": "No grade level is mentioned"}

DEFINITIONAL = {
    "achievement_levels": "NAEP achievement levels: Basic, Proficient, Advanced",
    "scale_scores": "Scale scores: what the score numbers mean",
    "significance": "Statistical significance, margin of error, whether a difference is real",
    "suppression": "Missing values, the double dagger symbol, reporting standards not met",
    "causation": "Why results changed, causes and explanations",
    "state_comparisons": "Comparing states fairly",
    "group_gaps": "Gaps between groups of students",
}

# One decision engine for live use (docs/research/plan-hostile-review.md): d1-omni-600M. Von is archived and its answers
# take 2x longer; d1-2B's answers shift with the other questions in a request (31 of 441 changed on reordering), which
# would make every threshold depend on one exact question list. d1-omni-600M did not change at all under reordering.
DEFAULT_ENGINE = os.environ.get("DECISION_ENGINE", "d1")
_ALIASES = {"DC": ["district of columbia", "washington dc", "washington, d.c.", "d.c.", "dc"]}
_NATION = re.compile(r"\b(nation(al|wide|'s)?|united states|country|america|average state)\b|\bu\.?s\.?\b(?!\s*history)", re.I)
_GRADE = re.compile(r"\b(?:(4|8|12)(?:st|nd|rd|th)?[\s-]*grad(?:e|ers?)|grade[\s-]*(4|8|12)|(fourth|eighth|twelfth)[\s-]*grad(?:e|ers?)|(seniors))\b", re.I)
_YEAR = re.compile(r"\b(19[89]\d|20[0-3]\d)\b")
_STAT_WORDS = re.compile(r"proficien|\bbasic\b|advanced|percent(?!ile)|share|%|how many|proportion|grade level|\b\d+ (in|out of) \d+\b|"
                         r"\b(one|two|three) (in|out of) (three|four|five|ten)\b|\bmost (kids|students|children)\b", re.I)
_SUBJECT_WORDS = re.compile(r"math|algebra|geometr|arithmetic|read|literacy|science|history|civics|government", re.I)
_SPREAD = re.compile(r"low[- ]?(est[- ])?perform|high[- ]?(est[- ])?perform|top[- ]perform|bottom|struggl|percentile|spread|"
                     r"weak(er|est) students|strong(er|est) students|falling (further )?behind|left behind|achievers", re.I)
_GROUP_WORDS_ANY = re.compile(r"group|race|racial|ethnic|gender|sex\b|income|poverty|lunch|disabilit|english learner|\bell\b|"
                              r"location|rural|urban|suburb|demographic|students of color|subgroup|gap|boys|girls|white|black|hispanic|asian", re.I)
_SINCE = re.compile(r"\b(since|from|after|between)\s+(19[89]\d|20[0-3]\d)", re.I)
# places NAEP doesn't report (ground): counties, census regions, single schools, individual students
_COUNTY = re.compile(r"\b(?:(san|santa|prince|st\.?|saint|el|de|la|palm|fort|los|las)\s+)?([a-z][a-z'-]+) county\b")
_REGION = re.compile(r"\b(north ?east(ern)?|mid ?west(ern)?|south ?east(ern)?|south ?west(ern)?|new england|the south|the west|"
                     r"southern states|western states|northern states)\b")
_KID = r"(son'?s |daughter'?s |kids?'?s |child'?s |children'?s )?(elementary |middle |high )?"
_STOP = r"(?!(?:to|in|for|of|the|at|from|and|a|an|into|through|before|after|by|during|his|her|my|our|their|each|every|any|this|that|do|does|did|are|is|was|all|most|many|some|public|private|local)\b)"
_ONE_SCHOOL = re.compile(
    r"\b(my|our|his|her|their) " + _KID + r"school('?s)? (score|scores|results?|do|did|get|got|perform\w*|rank\w*)\b|"
    r"\b(how|what) (did|does|do|is|was) (my|our|his|her|their) " + _KID + r"school\b|"
    r"\b(scores?|results?|data|naep) for (my|our|his|her|their) " + _KID + r"school\b|"
    r"(?<!')\b" + _STOP + r"[a-z]{2,} (elementary|middle school|high school|academy|charter school)\b"
    r"(?! (seniors|students|teachers|graduates|grads|kids|level|diploma|schools))|\bschool by school\b|"
    r"\b(each|individual|single|specific|particular) (high |middle |elementary )?schools?\b", re.I)
_ONE_STUDENT = re.compile(
    r"\b(see|get|find|look up|check) (his|her|my|their) (child'?s )?(naep )?(math |reading |science )?(score|scores|results?|score report)\b|"
    r"\b(my|our) (son|daughter|kid|child)'?s (naep )?(math |reading |science )?(score|scores|results?)\b|"
    r"\b(individual|student-level|each student'?s) (naep )?(scores?|results?)\b", re.I)
_DISTRICT_WORDS = re.compile(r"district|\bcit(y|ies)\b|urban|tuda", re.I)
# literal statistical-literacy cues
_TECH = re.compile(r"statistic|significan|standard error|confidence interval|margin of error|percentile|effect size|p[- ]?value|"
                   r"posterior|bayes|credible|sampl|variance|standard deviation|regression|distribution|correlat|"
                   r"\bse\b|\bci\b|uncertain|estimate|probabilit", re.I)
# wording that shows the asker knows estimates are uncertain: strong = explicit, weak = a hint
_UNC_STRONG = re.compile(r"significan|margin of error|standard error|sampling error|sample size|confidence interval|"
                         r"\bconfiden(t|ce)\b|credible|uncertain|\bnois[ey]\b|by chance|random (variation|chance)|"
                         r"\berror bars?\b|\bp[- ]?value|within the margin|statistically|posterior|shrink\w*", re.I)
_UNC_WEAK = re.compile(r"\breally\b|\breal (difference|change|gap|decline|drop|gain)|\breliabl|\bprecise|\bexact(ly)?\b|"
                       r"\bsure\b|could (just )?be|\bfluke|\bmeaningful", re.I)
# precision facets: a measure word, and a time anchor (full) or a vague span (half)
_MEASURE = re.compile(r"\bscor(e|es|ed|ing)\b|\baverage|\bmean\b|\bgap|percentile|achievement level|"
                      r"proficien|\bbasic\b|\badvanced\b|percent|%|\bshare\b|how many|proportion", re.I)
# population: grade, a named student group, or a performance band ("gap" alone names no group)
_POP_WORDS = re.compile(_GROUP_WORDS_ANY.pattern.replace("|gap|", "|"), re.I)
_PLACE_WORDS = re.compile(r"\bstates?\b|\bdistricts?\b|\bcit(y|ies)\b|\bjurisdictions?\b", re.I)
_TIME_ANCHOR = re.compile(r"\bsince\b|pandemic|covid|before and after|last (decade|ten years|\d+ years)|"
                          r"latest|most recent|\bthis year\b|\bfirst\b.{0,20}\bassess", re.I)
_TIME_VAGUE = re.compile(r"over time|\btrends?\b|recent(ly)?|lately|\bchang(e|ed|ing)\b|improv|declin|\bdrop|"
                         r"\bfell\b|\brose\b|over the years|historically", re.I)


_DATA_WORDS = re.compile(_MEASURE.pattern + r"|compar|\bbetter\b|\bworse\b|higher|lower|\brank|\bbest\b|\bworst\b|"
                         r"\bchang|trend|differen|versus|\bvs\b|improv|declin|\bdrop", re.I)


def precision(prompt, g):
    """Which facets of a well-formed data question the wording specifies. Returns (0-1, facets)."""
    f = {
        "subject": 1.0 if g["subject_words"] else 0.0,
        "measure": 1.0 if _MEASURE.search(prompt) else 0.0,
        "population": 1.0 if (g["grades"] or _POP_WORDS.search(prompt) or _SPREAD.search(prompt)) else 0.0,
        "place": 1.0 if (g["places"] or g["nation"] or g["large_city"] or _PLACE_WORDS.search(prompt)) else 0.0,
        "time": 1.0 if (g["years"] or _TIME_ANCHOR.search(prompt)) else 0.5 if _TIME_VAGUE.search(prompt) else 0.0,
    }
    return sum(f.values()) / len(f), f


_AGENTS = (r"law|polic(y|ies)|reforms?|funding|spending|money|programs?|curricul\w*|charters?|vouchers?|common core|phonics|"
           r"science of reading|pandemic|covid|closures?|lockdowns?|remote learning|retention|tutoring|cell ?phones?|screens?|"
           r"standards|teachers? unions?|choice")
_LIT_CUES = {
    "causal": re.compile(
        r"because|\bcaus|due to|impact of|effect of|led to|result of|thanks to|\bblame|responsible for|\bcredit|"
        r"\bwhy (did|do|does|are|is|was|were|have|has|can|can't|cannot)\b.{0,50}\b(scor\w*|ris\w*|rose|fall\w*|fell|drop\w*|"
        r"declin\w*|gain\w*|go(ne)? (up|down)|went (up|down)|improv\w*|low|high|higher|lower|struggl\w*|behind|read|do math)|"
        r"\b(is|are|was|were)\b.{0,40}\bwhy\b|"
        r"how much of (the|that|this|their|its) (gain|increase|rise|improvement|drop|decline|fall|jump|growth|loss)\w* (is|was|came|comes|can be)\b|"
        r"\b(copy|replicat\w*|playbook|learn from)\b|"
        r"\b(" + _AGENTS + r")\b.{0,40}\b(improv\w*|rais\w*|boost\w*|lower\w*|hurt\w*|help\w*|work\w*|driv\w*|drove|reduc\w*|"
        r"make|made|increas\w*|decreas\w*|pay off|paid off)\b", re.I),
    "proficient_grade": re.compile(r"(on|at|below|above) grade level|grade[- ]level (reading|math|skills)|"
                                   r"(can ?not|can't|unable to|not) (read|do math) proficiently|illitera|"
                                   r"(behind|below|not) where they should be|behind for their age|can'?t read\b(?!.{0,15}proficient)", re.I),
    "individual": re.compile(r"\bmy (child|kid|son|daughter)('?s)? (\w+ ){0,3}?(school|score|scores|class|teacher|results?|naep|test|took|takes)\b|"
                            r"\bmy (school|students?)\b|\bwhich schools?\b|best schools?|\b(which|what|individual|each|my|her|his) teachers?\b|"
                            r"\b(each|individual|every) (individual )?(high |middle |elementary )?schools?\b", re.I),
    # rank language, not a comparison of two places: "Connecticut beat Rhode Island by 2 points" treats a small
    # difference as real (significance) and "Boston outscores Detroit, so its teachers..." credits schools
    # (composition), as the raters labeled them; "beat" counts here only against every other state
    "ranking": re.compile(r"\b(best|worst|rank(ed|ing|s)?|number one|smartest|dumbest|top state|highest(?![- ]perform)|"
                         r"lowest(?![- ]perform)|biggest (improver|gain|drop|decline)\w*|most improved)\b|"
                         r"(?<!\w)#\s?\d+\b|\bcame in\b.{0,40}\b(ahead|behind|above|below)\b|"
                         r"\b(beat(s|ing)?|ahead of|outperform\w*|outscor\w*)\b.{0,40}\b(every|all|most|the rest of the|any) (other )?(states?|districts?|cities|places)\b|"
                         r"\b(first|second|third|fourth|fifth|\d+(st|nd|rd|th))\b(?![- ]?grad).{0,60}\b(better|worse|ahead)\b|"
                         # a rank move stated as fact ("jumped from 30th to 22nd", "how many states did we overtake?")
                         r"\b(jump(ed)?|mov(ed|e)|climb(ed)?|rose|went|fell|dropp(ed)?|slipp(ed)?)\b (up |down )?from \d+(st|nd|rd|th) to \d+(st|nd|rd|th)\b|"
                         r"\bhow many (states|districts) did (we|they|it) (overtake|pass|beat|leapfrog|jump)\b", re.I),
    "cohort": re.compile(
        r"same (students|kids|children|group|class|cohort)|(were|became|are) (the )?(\d{4} )?(8th|eighth)[- ]graders|by (8th|eighth) grade|"
        r"(\d{4}|those) (4th|fourth)[- ]graders\b.{0,80}(8th|eighth)|(4th|fourth)[- ]graders (of|in|from) \d{4}.{0,80}(8th|eighth)|follow(s|ed|ing)? (the )?(same )?(students|kids)|by the time they|when they were in|"
        r"as they (move|moved|progress|got older)|catch(ing)? up on what they lost|since they were (in|tested)|"
        r"track (that|the|this) (class|cohort)|"
        r"learn(ed)? between (4th|fourth|grade 4) and (8th|eighth|grade 8)|grew from (4th|fourth) to (8th|eighth)", re.I),
    "cross_grade": re.compile(
        r"\b(at|on) an? (\d+(st|nd|rd|th)|fourth|eighth|sixth|fifth|seventh|third|twelfth)[- ]grade level|"
        r"years? of school(ing)?|months? of (school(ing)?|learning|instruction)|grade levels? behind|"
        r"\b(over|about|nearly|roughly|almost|than|is|equals?) (a|one|two|three|four|half a) (years?|grade levels?)\b|"
        r"grade[- ]level equivalent|years? (of learning|behind|ahead)|grade levels? (of|worth of) learning|"
        r"(\d+(th)?|fourth|eighth|twelfth)[- ]graders? (score|scored|do|did) (so much )?(higher|lower|better|worse) than (\d+(th)?|fourth|eighth)|"
        r"between (4th|fourth|grade 4) and (8th|eighth|grade 8)", re.I),
    "state_test": re.compile(r"state('s)? (own )?(tests?|exams?|assessments?)|\bits own (\w+ )?(test|exam|assessment)|state'?s proficien\w*|\bstate (reports?|reported|says|said|claims?)\b|\bour (state )?test\b|\b(staar|mcas|parcc|smarter balanced|regents)\b|"
                            r"\bstate'?s? (proficiency )?(numbers?|rates?|results?|scores?)\b.{0,80}\b(higher|lower|differ\w*)\b.{0,40}\bnaep\b.{0,80}"
                            r"\bso\b.{0,40}\b(inflat\w*|lying|fake|rigged|easier|dumbed)\b|"
                            r"\b(since|because|given that)\b.{0,100}\b(naep|state)\b.{0,100}\b(are|is) the same (standard|bar|test|thing|measure)\b", re.I),
    "significance": re.compile(r"\b(one|two|half a|a|1|2|[012]\.\d)[- ]points?\b", re.I),
    "pct_change": re.compile(r"(percent|%|share).{0,160}\b(twice|doubl\w*|tripl\w*|(two|three|four|\d) times)\b|"
                             r"\b(twice|doubl\w*|tripl\w*|(two|three|four|\d) times)\b.{0,160}(percent|%|proficien)|"
                             r"proficien\w*.{0,60}\b(up|down|rose|grew|increased|fell|dropped) (by )?\d+ ?(percent|%)|"
                             r"(percent|%|proficien).{0,120}\b(improv\w*|jump\w*|gain\w*|grew|grow\w*|increas\w*|rise|rose|boost\w*) (of |by )?\d+ ?(%|percent)\b|"
                             r"(percent|%|proficien).{0,120}\b\d+ ?(%|percent) (jump|gain|improvement|increase|rise|growth|boost)", re.I),
    # the five newer types, written from 150 training questions (eval/train_new_types.csv): an assumed relation, not a topic
    "lt_vs_main": re.compile(
        r"(long[- ]?term trend|\bLTT\b|\b(9|13|17|nine|thirteen|seventeen)[- ]?(year|yr)s?[- ]?olds?\b|\bage[sd]? (9|13|17)\b).{0,100}"
        r"(proficien\w*|\bbasic\b|\badvanced\b|achievement levels?|\b(4th|8th|12th|fourth|eighth|twelfth)[- ]grade\w*|grade (4|8|12)\b|main naep|same measure\w*)|"
        r"(proficien\w*|\bbasic\b|\badvanced\b|achievement levels?|main naep|\b(4th|8th|12th|fourth|eighth|twelfth)[- ]grade\w*).{0,100}"
        r"(long[- ]?term trend|\bLTT\b|\b(9|13|17|nine|thirteen|seventeen)[- ]?(year|yr)s?[- ]?olds?\b|\bage[sd]? (9|13|17)\b)", re.I),
    "trend_break": re.compile(
        r"\bwriting\b.{0,100}\b(1998|2002|2007)\b.{0,80}\b(2011|2017)\b|\bwriting\b.{0,100}\b(2011|2017)\b.{0,80}\b(1998|2002|2007)\b|"
        r"\b(1998|2002|2007)\b.{0,60}\b(2011|2017)\b.{0,60}\bwriting\b|\bwriting\b.{0,60}(computer|tablet|digital)[- ]based.{0,80}\b(did|scored|were|fell|dropped|worse|better|lower|higher)\b|"
        r"\bscience\b.{0,100}\b(1996|2000|2005)\b.{0,80}\b(2009|201\d|202\d)\b|\bscience\b.{0,100}\b(2009|201\d|202\d)\b.{0,80}\b(1996|2000|2005)\b|"
        r"\bsince (1996|2000|2005)\b.{0,40}\bscience\b", re.I),
    "gap_direction": re.compile(
        r"(\bgaps?\b|closer together|less far apart).{0,80}(narrow\w*|clos\w*|shr[ai]nk\w*|smaller|tighten\w*|down from|lowest|closer)"
        r".{0,100}\b(good|great|nice|love|encouraging|right direction|good sign|progress|success|celebrat\w*|proud|win|working|works|"
        r"paying off|paid off|keep (funding|doing)|stop worrying|equity|highlight|finally)\b|"
        r"\b(good|great|nice|love|encouraging|good sign|progress|success|celebrat\w*|proud)\b.{0,60}(\bgaps?\b).{0,40}(narrow\w*|clos\w*|shr[ai]nk\w*|smaller|tighten\w*)|"
        r"(narrowest|smallest|smaller than ever)\b.{0,20}\bgaps?\b|\bgaps?\b.{0,30}(narrowest|smallest|smaller than ever)", re.I),
    "average_spread": re.compile(
        r"\b(average|avg|mean)\b.{0,60}\b(flat|unchanged|stable|steady|barely moved|didn'?t (budge|move|change)|stayed the same|same|no change|held|"
        r"ticked up|rose|went up|up|increased|improved|fell|dropped|down)\b.{0,80}"
        r"\b(so|means?|which means|meaning|then|must|tells me|therefore|=|honestly)\b.{0,60}"
        r"\b(every(one|body| single kid| kid)?|anyone|all (students|kids)|whole|lowest|low[- ]perform\w*|bottom|struggling|10th percentile|below basic|"
        r"distribution|(kids|students) who were behind|their kids|right where they were)\b|"
        r"\bno change in the average\b.{0,60}\bno change\b|"
        r"\b(nothing changed for anyone|everybody'?s (ok|fine)|everyone'?s (ok|fine))\b|"
        # "the average is above the nation's, so nearly all NC students are doing well"; "held steady, so its students are"
        r"\b(average|avg|mean)\b.{0,80}\b(above|below|higher|lower|held|steady|flat|rose|fell)\b.{0,60}\bso\b.{0,20}"
        r"\b(nearly |almost |virtually )?(all|every|most|its|our|their) (\w+ )?(students|kids|children|graders)\b (are|is|were|must|have|has)\b", re.I),
    "simpson": re.compile(
        r"\b(all|each|every|both|none of the)\b.{0,40}\b(groups?|subgroups?|race|ethnicit\w*|regions?|boys and girls|ELs|english learners|"
        r"white|black|hispanic|asian)\b.{0,60}\b(rose|went up|up|improved|gained|held steady|stayed|declined|fell|dropped|down|moved)\b.{0,80}"
        r"\b(so|means?|must|had to|couldn'?t|definitely|which means|therefore|then)\b.{0,50}\b(overall|state|average|combined|national|total)\b|"
        r"\b(overall|state'?s?|statewide|national|combined|total)\b.{0,20}\b(average|avg|number|score)?\b.{0,40}"
        r"\b(rose|went up|up|improved|dropped|fell|declined|flat)\b.{0,60}\b(so|obviously|means?|must|assume|which means|tell)\b.{0,60}"
        r"\b(each|every|both|all|none) (of the )?(sub)?groups?\b|"
        r"\b(overall|state'?s?|statewide|combined)\b.{0,40}\b(rose|went up|up|improved|dropped|fell|declined)\b.{0,60}\b(so|obviously|means?|assume|which means)\b.{0,60}"
        r"\b(boys and girls|english learners|ELs|subgroups?|each (sub)?group|every (sub)?group|both)\b|"
        # "near the national average overall, so its Black and Hispanic students must score around their groups' averages"
        r"\b(overall|statewide|state'?s? (average|score))\b.{0,80}\bso\b.{0,80}\b(groups?|black|hispanic|white|asian|students of color|"
        r"english learners|subgroups?)\b.{0,60}\b(must|should|have to|would|probably)\b", re.I),
    "composition": re.compile(r"\b(better|worse|best|worst|good|great|bad)\b (at )?teach\w*|teach(es|ing)? (better|worse|best)|"
                              r"\b(better|best|worse|worst|failing) (education systems?|teachers)\b|doing (something )?right|"
                              r"schools (must|are|must be) (be )?(better|worse)|must be (doing |much |so |way )?(better|worse)|"
                              r"(better|worse)[- ]run|(must|to) have (better|worse) (teachers|schools)|"
                              r"(schools|teachers|classrooms)('s)? (are )?(outperform\w*|beat\w*)", re.I),
}
_SUBJ = re.compile(r"\b(math\w*|reading|science|history|civics|writing|geography|economics)\b", re.I)
_CMP = re.compile(r"\b(than|versus|vs\.?|compared (to|with)|better|worse|weaker|stronger|higher|lower|or)\b", re.I)
# a question that is skeptical in the right way is not making the mistake it names
_AWARE_COMPOSITION = re.compile(r"exclu\w*|demographic\w*|adjust\w*|poverty|composition|who (was|is|gets|got) tested|"
                                r"which students|accommodat\w*|account(ing)? for|(just|only|simply|really) (come|came|be|due) (from|to)|"
                                r"how many .{0,30}(held back|retained)|more kids (are )?held back", re.I)
_DOUBT = re.compile(
    r"\b(really|actually)\b.{0,80}\?|\beven (meaningful|real|possible|be)\b|\bcan (we|i|you|naep|naep data|that|it|this|the data)( (really|actually|even|alone))? "
    r"(tell|say|show|conclude|claim|separate|be turned|really)\b(?!\s+(me|us)\b(?!\s+(whether|if)\b))|is there (any )?evidence|"
    r"(?<!what )(?<!how )(?<!which )\b(does|did|do) (that|this|it|naep|the data)( (really|actually|even|necessarily))? (mean|tell|show|prove|support|follow|report|give)\b|"
    r"\bis (it|that|this) (legit|fair|accurate|meaningful|misleading|valid|a fair)|fair (reading|to (say|call|compare))|"
    r",? or (is|are|was|were|could|did|does|do|just|only|partly|simply|a difference|can|might)\b[^?]*\?|"
    r"statistical tie|distinguishable|too small to|before (crediting|blaming|concluding|we|i|other|anyone|copying)\b|"
    # negative questions offer another view ("isn't Proficient a higher bar?"), except tag questions
    # ("…, isn't it?"), leading ones ("doesn't that mean…?") and "why don't…", which commit
    r"(?<!why )\b(isn'?t|aren'?t|couldn'?t|wouldn'?t|doesn'?t|don'?t|shouldn'?t)\b"
    r"(?!,? (it|they|that|there|we|you|he|she|this)\s*\?)(?! (that|this|it) (mean|show|prove|tell))[^.!]*\?|"
    r"(?<!what )(?<!which )(?<!subjects )\b(does|do|can|is) (naep|it|that|this) even\b|"
    r"what else (could|might)|other explanations?|how much of (that|this|the (gap|difference)) is (just|really|due|from who)|"
    # checking equivalence or basis ("are those two even measuring the same standard?", "is there any basis for…",
    # "would comparing X with Y tell us…") also doubts rather than assumes
    r"is there (any )?(real |good )?(basis|reason to think|way to (tell|know))|\bis there (an?|any)\b[^?.]{0,80}\b(on|in|for) the\b[^?]*\?|"
    r"\b(was|is) (that|it|this) (just |partly |really )?(because|due to|from|driven by)\b[^.!]*\?|"
    r"\bshould (that|this|it) (really )?be (called|described|reported|counted|seen|read)\b[^.!]*\?|\bis it accurate to\b|"
    r"(?:^|[.?!]\s+|[-–—,]\s*|\bor\s+)(do|does|is|are|can|could|would)\b[^.?!]{0,90}\b(the same|comparable|even on|different (tests?|kids|scales?))\b[^.!]*\?|"
    r"\bwhy (do|does|are|is)\b[^?]{0,100}\b(different|differ)\w*\b[^.!]*\?|\bcomparable\b[^.!]{0,30}\bat all\b|\beven (measur\w*|comparable|the same)\b|"
    r"\b(is|are) [^?.]{0,40}\bthe same (thing|standard|test|bar|as)\b[^.]*\?|\bwould (comparing|that|this|it)\b[^?]*\btell\b", re.I)
# level 6 (critical mathematical) needs technical ideas; "margin of error" or "noise" in everyday words is level 5
_TECH6 = re.compile(r"significan\w*|standard errors?|\bSEs?\b|confidence intervals?|\bCIs?\b|sampling (error|variability|variance)|sample size|"
                    r"percentiles?|effect size|standard deviations?|\bSD\b|p[- ]?values?|posterior|bayes\w*|credible|variance|regression|"
                    r"correlat\w*|plausible values|jackknife|replicate weights|shrunk|shrink\w*|minimum detectable|conditioning model|"
                    r"item response|\bIRT\b|small area|multilevel|hierarchical model", re.I)
_SCALE_PAIR = re.compile(r"\b(\d{3})\b\D{1,12}\b(\d{3})\b")
_NAMED_SCHOOL = re.compile(r"\b[A-Z][a-z]+ (Elementary|Middle|High|Academy|Charter)\b")


_LIT_SUBJ = [(re.compile(r"\bmath\w*|\barithmetic\b|\balgebra\b", re.I), "math"), (re.compile(r"\breading\b|\bliteracy\b", re.I), "reading"),
             (re.compile(r"\bscience\b", re.I), "science"), (re.compile(r"\bhistory\b", re.I), "history"),
             (re.compile(r"\bcivics\b|\bgovernment\b", re.I), "civics")]


def _literal_subjects(prompt):
    """Subjects this tool has that the prompt names in words (parsing, like grades and years)."""
    return [k for rx, k in _LIT_SUBJ if rx.search(prompt)]


def _cue(k, prompt):
    """The wording that signals misconception k, or None."""
    if k == "cross_subject":
        subs = {m.group(1).lower()[:4] for m in _SUBJ.finditer(prompt)}
        m = _CMP.search(prompt)
        return f"{' / '.join(sorted(subs))} + '{m.group(0)}'" if len(subs) >= 2 and m else None
    grades = {(m.group(1) or m.group(2) or m.group(3)).lower()[:2] for m in _GRADE_NUMS.finditer(prompt)}
    grades = {{"fo": "4", "ei": "8", "tw": "12"}.get(x, x) for x in grades}
    if k == "cohort" and len(grades) < 2:
        return None  # following students needs two grades in the question ("same kids, same thing" is not cohort)
    if k == "significance":  # "rose from 239 to 240": two scale scores a point or two apart
        for m in _SCALE_PAIR.finditer(prompt):
            a, b = int(m.group(1)), int(m.group(2))
            if 100 <= a <= 350 and 100 <= b <= 350 and 0 < abs(a - b) <= 2:
                return m.group(0)
    m = _LIT_CUES[k].search(prompt) or (_NAMED_SCHOOL.search(prompt) if k == "individual" else None)
    return m.group(0) if m else None


_GRADE_NUMS = re.compile(r"\b(4|8|12)th\b|\bgrade (4|8|12)\b|\b(fourth|eighth|twelfth)\b", re.I)


# =========================================================================== 1. ground

_COUNTY_DISTRICT_HOME = {"orange county": "FL", "clark county": "NV", "jefferson county": "KY", "shelby county": "TN",
                         "duval county": "FL", "guilford county": "NC", "hillsborough county": "FL"}
_ABBR = {"al": "AL", "ak": "AK", "az": "AZ", "ar": "AR", "ca": "CA", "co": "CO", "ct": "CT", "de": "DE", "fl": "FL", "ga": "GA",
         "hi": "HI", "id": "ID", "il": "IL", "in": "IN", "ia": "IA", "ks": "KS", "ky": "KY", "la": "LA", "me": "ME", "md": "MD",
         "ma": "MA", "mi": "MI", "mn": "MN", "ms": "MS", "mo": "MO", "mt": "MT", "ne": "NE", "nv": "NV", "nh": "NH", "nj": "NJ",
         "nm": "NM", "ny": "NY", "nc": "NC", "nd": "ND", "oh": "OH", "ok": "OK", "or": "OR", "pa": "PA", "ri": "RI", "sc": "SC",
         "sd": "SD", "tn": "TN", "tx": "TX", "ut": "UT", "vt": "VT", "va": "VA", "wa": "WA", "wv": "WV", "wi": "WI", "wy": "WY"}


def _state_code(words):
    """A state named by its full name or two-letter abbreviation at the start of `words`, or None."""
    w = words.lower().strip()
    for code, name in C.STATES.items():
        if w.startswith(name.lower()):
            return code
    first = w.split()[0] if w.split() else ""
    return _ABBR.get(first.strip(".,")) if len(first.strip(".,")) == 2 else None


def ground(prompt):
    text = prompt.lower()
    found, masked = [], text
    unknown = []  # places NAEP doesn't report: {name, kind, state}

    def mask(m):
        nonlocal masked
        masked = masked[:m.start()] + "#" * (m.end() - m.start()) + masked[m.end():]

    tuda = {a for al in C.DISTRICT_ALIASES.values() for a in al}
    # a county district named with another state ("Orange County, CA") is that other county, not the NAEP district
    for alias, home in _COUNTY_DISTRICT_HOME.items():
        for m in list(re.finditer(r"\b" + re.escape(alias) + r",?\s+(\w+(?: \w+)?)", masked)):
            st = _state_code(m.group(1))
            if st and st != home:
                unknown.append({"name": alias.title(), "kind": "county", "state": st})
                masked = masked[:m.start()] + "#" * len(alias) + masked[m.start() + len(alias):]
    for m in list(_COUNTY.finditer(masked)):  # "Cook County" (TUDA counties such as Clark County are districts)
        name = m.group(0)
        if name not in tuda and m.group(2) not in {a.split()[0] for a in tuda if a.endswith(" county")}:
            unknown.append({"name": name.title(), "kind": "county", "state": None})
            mask(m)
    # cities first: "Kansas City" is not Kansas, "Colorado Springs" is not Colorado
    for name in sorted([*C.OTHER_CITIES, *C.TERRITORIES], key=len, reverse=True):
        for m in list(re.finditer(r"\b" + re.escape(name) + r"\b", masked)):
            kind = "territory" if name in C.TERRITORIES else "city"
            unknown.append({"name": re.sub(r"^U\.?S\.? ", "U.S. ", name.title()), "kind": kind, "state": C.OTHER_CITIES.get(name)})
            mask(m)
    names = [(n.lower(), c) for c, n in C.STATES.items()]
    names += [(a, c) for c, al in _ALIASES.items() for a in al]
    names += [(a, c) for c, al in C.DISTRICT_ALIASES.items() for a in al]
    for name, code in sorted(names, key=lambda x: -len(x[0])):
        for m in re.finditer(r"\b" + re.escape(name) + r"\b", masked):
            found.append((m.start(), code))
            masked = masked[:m.start()] + "#" * len(name) + masked[m.end():]
    places = []
    for _, code in sorted(found):
        if code not in places and code != "NL":
            places.append(code)
    large_city = any(c == "NL" for _, c in found)
    grades = set()
    for m in _GRADE.finditer(prompt):
        g = m.group(1) or m.group(2) or {"fourth": "4", "eighth": "8", "twelfth": "12"}.get((m.group(3) or "").lower()) or ("12" if m.group(4) else None)
        if g:
            grades.add(int(g))
    years = sorted({int(y) for y in _YEAR.findall(prompt)})
    m = _REGION.search(masked) if "map" not in text else None  # regions on the state map are read, not asked for
    if m:
        unknown.append({"name": m.group(0).title(), "kind": "region", "state": None})
    m = _ONE_SCHOOL.search(prompt)
    if m:
        unknown.append({"name": m.group(0), "kind": "school", "state": None})
    m = _ONE_STUDENT.search(prompt)
    if m:
        unknown.append({"name": m.group(0), "kind": "student", "state": None})
    return {"places": places, "nation": bool(_NATION.search(prompt)), "grades": sorted(grades),
            "years": years, "since": bool(_SINCE.search(prompt)), "stat_words": bool(_STAT_WORDS.search(prompt)),
            "subject_words": bool(_SUBJECT_WORDS.search(prompt)), "large_city": large_city,
            "unknown_places": unknown, "unsupported_places": [u["name"] for u in unknown if u["kind"] not in ("school", "student")]}


# =========================================================================== 2. decide

# Model questions whose answers never changed anything a person sees (eval/question_value.py: 0 of 156 freshly
# answered questions, 2026-11-26; tile:compare stayed, since it changed 1 of 204). The live call no longer asks them; a fixed answer, the most common one across
# 864 cached answers, stands in. pass1_questions() still lists them so eval caches keep their keys (Von answers
# each question independently, so the live subset gets the same answers). The 13 literacy questions stay by choice.
DROPPED = {
    "expertise": {"type": "score", "value": 1.35, "p": 0.362, "probabilities": {"0": 0.2212, "1": 0.2041, "2": 0.5747}},
    "group": {"type": "choice", "value": "TOTAL", "p": 0.904, "probabilities": {"TOTAL": 0.9179}},
    "preset:answer": {"type": "choice", "value": "technical", "p": 0.361, "probabilities": {"plain": 0.3193, "technical": 0.6807}},
    "relevant": {"type": "noul", "value": 0.629, "p": 0},
    "support:grade12_national": {"type": "noul", "value": 0.254, "p": 0},
    "support:rank_uncertainty": {"type": "noul", "value": 0.222, "p": 0},
    "tile:simulate": {"type": "noul", "value": 0.318, "p": 0},
    "tile:uncertainty": {"type": "noul", "value": 0.321, "p": 0},
}

# Questions whose answers never changed what a person saw in the current pipeline (eval/question_value_new.py, 0 of 120
# labeled questions on d1-omni-600M): not asked; their most common answer stands in. QUESTION_SET=full asks them all.
_LEAN = Path(__file__).parent / "dropped_d1.json"
if os.environ.get("QUESTION_SET", "lean") in ("lean", "slim") and _LEAN.exists():
    DROPPED.update(json.loads(_LEAN.read_text())["defaults"])
# QUESTION_SET=slim also retires the questions that changed what a person sees on 5% or fewer of them (same ablation),
# so the one-model setup's main request fits one pack (server/dropped_slim.json).
_SLIM = Path(__file__).parent / "dropped_slim.json"
if os.environ.get("QUESTION_SET") == "slim" and _SLIM.exists():
    DROPPED.update(json.loads(_SLIM.read_text())["defaults"])


# "Explore next" (docs/plan.md step 2): which data dynamic would most help this person understand what's behind
# their question. Von reads only these descriptions (option ids never reach it), so they are written in plain
# terms. Rules decide which dynamics are actually present in the result; Von's probabilities only order those,
# and only when it is confident (docs/research/von-vs-rules.md).
# No longer asked live: the question features in server/design.py replaced it. Kept for the earlier evals.
EXPLORE_OPTIONS = {  # phrased as questions: best of three wordings against two blind raters (eval/explore_ratings.txt)
    "noise": "Is this change real, or could sampling chance explain it?",
    "ties": "How certain is this ranking, and which places are statistically tied?",
    "gap": "How has the gap between these groups changed over time?",
    "spread": "Did low and high scorers move the same way as the average?",
    "levels": "What share of students reach Basic, Proficient and Advanced?",
    "who": "Who takes NAEP, and does that differ between places?",
}


# misreading flag -> the dynamic whose tool tests it, and the feature value that brings up its worry question
def live_questions(g, engine=None):
    engine = engine or DEFAULT_ENGINE
    """The questions the live call asks: everything except DROPPED, plus the question features and learner evidence."""
    q = {k: v for k, v in pass1_questions(g).items() if k not in DROPPED}
    q.update(DS.questions(engine))  # the question features the design table reads (docs/tools-framework.md)
    if not LR.ON or os.environ.get("LEARNER_USES") == "1":  # the learner profile replaces them (docs/literacy-plan.md step 4)
        for k, ask in USES_ASK.items():
            q[f"uses:{k}"] = D.noul(ask)
    if os.environ.get("NOUL_CRITERIA") == "1":  # true/false meanings on yes/no questions (Von and d1 docs; being tested)
        criteria.attach(q)
    return {k: v for k, v in q.items() if k not in DROPPED}


def with_defaults(a):
    """Model answers plus the fixed answers for questions no longer asked."""
    return {**{k: dict(v) for k, v in DROPPED.items()}, **{k: v for k, v in a.items() if k not in DROPPED}}


def pass1_questions(g):
    q = {
        "relevant": D.noul("Is the question about students' school achievement, education test results, or NAEP (the Nation's Report Card)?"),
        "subject": D.choice("Which school subject is the question about?", {k: v["desc"] for k, v in C.SUBJECTS.items()}),
        "grade": D.choice("Which grade level is the question about?", GRADE_CHOICES),
        "stat": D.choice("Which kind of result does the question ask about?", {k: v["desc"] for k, v in C.STATS.items()}),
        "group": D.choice("Does the question break results down by a student group? If so, which?", {k: v["desc"] for k, v in C.GROUPS.items()}),
        "intent": D.choice("What is the question mainly asking?", C.INTENTS),
        "expertise": D.score("Who is most likely asking this question?", EXPERTISE),
        "vs_nation": D.noul("Does the question ask how a place compares with the nation or the national average?"),
        "change": D.noul("Does the question ask about change over time, such as improving, declining, narrowing or widening?"),
    }
    if len(g["places"]) >= 2:
        q["focus"] = D.choice("Which place is the question mainly about?", {c: C.JURIS[c] for c in g["places"]})
    q["concept"] = D.choice("Which concept does the question ask about?", DEFINITIONAL)
    for k, spec in C.LITERACY_QUESTIONS.items():
        kind, ask = spec[0], spec[1]
        q[f"lit:{k}"] = {"score": D.score, "choice": D.choice, "noul": D.noul}[kind](ask, *spec[2:])
    for sid, sp in C.SUPPORTS.items():
        if sp.get("ask"):  # cards without a question appear only when a misreading forces them
            q[f"support:{sid}"] = D.noul(sp["ask"])
    for lid, l in C.METHODS_LINKS.items():
        q[f"link:{lid}"] = D.noul(l["ask"])
    for fid, fu in C.FOLLOWUPS.items():
        q[f"followup:{fid}"] = D.noul(fu["ask"])
    for tid, t in C.TILES.items():
        if t.get("ask"):
            q[f"tile:{tid}"] = D.noul(t["ask"])
        model_presets = {k: v for k, v in t["presets"].items() if k not in t.get("rule_presets", ())}
        if len(model_presets) > 1:
            q[f"preset:{tid}"] = D.choice(f"How should the {t['title'].lower()} be presented for this question?", model_presets)
        for name, ask in t.get("toggles", {}).items():
            q[f"toggle:{tid}:{name}"] = D.noul(ask)
    return q


# =========================================================================== literacy

# A small trained classifier (eval/flag_classifier.py: MiniLM fine-tuned with SetFit, one logistic
# head per type) catches misreadings phrased in ways the cue lists miss. It adds a flag at p >= 0.7
# unless the question doubts rather than assumes, and drops a cue flag it finds very unlikely
# (p < 0.05). Thresholds were fixed before the blind heldout5 run; see eval/README.md. Optional:
# without the model files or packages, or with NAEP_FLAG_CLASSIFIER=0, flags come from cues alone.
CLF_ADD, CLF_DROP = 0.7, 0.05
_MODELS = Path(os.environ.get("NAEP_MODELS_DIR") or Path(__file__).parent / "models")  # set by the launcher for installed copies
_CLF_DIR = _MODELS / "flag_model"
_clf_state = {}
_clf_lock = threading.Lock()


def _flag_probs(prompt):
    """{type: p} from the trained classifier, or None when it is unavailable."""
    with _clf_lock:
        if "fn" not in _clf_state:
            _clf_state["fn"] = None
            if os.environ.get("NAEP_FLAG_CLASSIFIER", "1") != "0" and (_CLF_DIR / "heads.joblib").exists():
                try:
                    import joblib
                    from sentence_transformers import SentenceTransformer
                    body = SentenceTransformer(str(_CLF_DIR / "body"), device="cpu")
                    h = joblib.load(_CLF_DIR / "heads.joblib")

                    def fn(q):
                        e = body.encode([q], normalize_embeddings=True)
                        return {t: float(m.predict_proba(e)[0, 1]) for t, m in zip(h["types"], h["heads"]) if m is not None}
                    _clf_state["fn"] = fn
                except Exception as exc:  # missing packages or files: fall back to cues alone
                    print(f"flag classifier unavailable ({exc}); using cue lists only")
        fn = _clf_state["fn"]
        return fn(prompt) if fn else None


# civic statistics facets the wording engages (Nicholson, Gal & Ridgway 2018); "critical" and
# "stats_risk" also use the doubt and uncertainty cues
_CIVIC = {
    "society_policy": re.compile(r"\b(law|laws|polic(y|ies)|legislat\w*|funding|budget|spending|reforms?|programs?|mandates?|initiative|"
                                 r"charters?|vouchers?|standards|phone bans?|cell ?phones?|retention|tutoring|phonics|curricul\w*|closures?|"
                                 r"should (we|the state|our|they|i)|what can (we|our)|how (do|can|should) we|act on|expand|copy|vote|voters|taxpayers?)\b", re.I),
    "dispositions": re.compile(r"\b(lying|liars?|lie|lies|rigged|fake|scam|propaganda|spin|cover(ing)? up|can'?t (trust|believe)|"
                               r"inflat\w*|fudg\w*|gam(e|ing) the|fact[- ]?check\w*|trust)\b", re.I),
    "representations": re.compile(r"\b(chart|graph|map|plot|table|visual\w*|trends?|pattern|distribution|spread|over time|"
                                  r"compar\w*|versus|vs\.?|chang\w*|between \d{4} and|\d{4} (to|vs\.?|versus|and) \d{4})\b", re.I),
    "methodology": re.compile(r"\bsampled\b|sample of|who (is|gets|was|got|takes) (tested|it|the test)|who takes|exclu\w*|accommodat\w*|"
                              r"plausible values|\bweights?\b|\bsurvey|different (kids|students)|snapshot|multiple choice|"
                              r"how (is|does|do) (naep|the test|they) (measure|work|test|score|pick|choose)|what does naep (even )?test|"
                              r"framework|tablet|digital|jackknife|replicate|participation|reported for|only report", re.I),
    "official": re.compile(r"achievement levels?|proficien\w*|\bbasic\b|\badvanced\b|\bnces\b|\bnagb\b|nation'?s report card|long[- ]term trend|"
                           r"main naep|\btuda\b|comparab\w*|state tests?|own (\w+ )?test|grade level|benchmark|met the mark", re.I),
    "context": re.compile(r"povert\w*|income|lunch|\brace\b|racial|black|white|hispanic|latino|asian|immigra\w*|english learners?|"
                          r"disabilit\w*|pandemic|covid|closures?|rural|urban|suburban|segregat\w*|wealth\w*|demographic\w*|"
                          r"funding|inequal\w*|equity", re.I),
    "ict": re.compile(r"where (can|do|could) (i|we|you) (find|get|see|look)|download|data explorer|website|\blink\b|\bapi\b|look (it )?up|dataset", re.I),
    "quant": re.compile(r"\d+(\.\d+)? ?(%|percent|points?|pts?)\b|\b(?!(?:19|20)\d\d\b)\d{3}\b|\d+ ?(->|→|to) ?\d+|\b\d/\d\b|"
                        r"\b(half|twice|doubl\w*|tripl\w*|ratio|times as|a third|two-thirds|three-quarters|percent\w*|points?|proportion|rate)\b", re.I),
    "communication": re.compile(r"\b(headlines?|articles?|news|reporters?|journalis\w*|press( release)?|op-?eds?|people (say|keep|are saying)|"
                                r"i (read|heard|saw|keep hearing)|keep hearing|they say|claims?|media|tweets?|posts?|newsletter|story|"
                                r"(office|member|official|governor|mayor|superintendent|board) (says|said|keeps saying|claims?)|keeps saying|"
                                r"calling (that|it)|mislead\w*|confirm)\b", re.I),
}


def civic_facets(prompt, doubt, aware_comp, strong, weak):
    """Which civic statistics facets the question engages, with the wording that shows it."""
    out = []
    for k, (label, group) in C.CIVIC_FACETS.items():
        if k == "critical":
            m = doubt or aware_comp
        elif k == "stats_risk":
            m = strong or _TECH6.search(prompt) or re.search(r"\b(varia\w*|likely|chance|probabilit\w*|risk|nois[ey]|estimates?|uncertain\w*)\b", prompt, re.I)
        else:
            m = _CIVIC[k].search(prompt)
        if m:
            out.append({"id": k, "label": label, "group": group, "cue": m.group(0)})
    return out


# visualization literacy from wording: what the question asks of the data (Curcio 1987;
# Friel, Curcio & Bright 2001: read the data, read between the data, read beyond the data),
# whether it uses chart vocabulary, and whether it checks that a display could mislead (CALVI, Ge et al. 2023)
_VIS_BEYOND = re.compile(r"\b(will|won'?t|predict\w*|forecast\w*|project\w*|expect\w*|going to|gonna|keep (sliding|falling|rising|dropping|going)|"
                         r"recover|bounce back|in (a few|five|ten|\d+) years|by 20[3-9]\d|by 202[6-9]|next (time|round|year|test)|future|"
                         r"why|because|cause\w*|due to|what (does|would|will) (this|that|it) (mean|say|tell us) (for|about)|"
                         r"generaliz\w*|apply to|would .{0,40} if|"
                         # inferences and implications: claims about what the numbers show beyond themselves
                         r"must|that means|meaning|proof|prove\w*|clearly|works?|working|worked|credit\w*|prais\w*|blam\w*|"
                         r"should (we|i|our|they)|what (are|can|should) (we|our state|they) (do|copy|learn)|copy|worried|"
                         r"how did (it|we|things) get|lying|inflat\w*|doing something|figured out|cracked|secret|"
                         r"years? of (learning|school\w*)|months? of (learning|school\w*)|grade levels?|behind where|"
                         r"come from|came from|comes from|change who|who('?s| is| was) (being )?tested|tell us (about|that|whether)|"
                         r"make (math|reading|scores?|it) (drop|rise|go|fall)|made (math|reading|scores?) (drop|rise|go|fall))\b", re.I)
_VIS_BETWEEN = re.compile(r"\b(compar\w*|versus|vs\.?|than|chang\w*|trends?|gaps?|differ\w*|ris(e|en|ing)|rose|fell|fall(en|ing)?|drop\w*|"
                          r"improv\w*|declin\w*|slid\w*|climb\w*|since|between|over time|over the years|rank\w*|higher|lower|best|worst|"
                          r"better|worse|beat\w*|above|below|most|least|top|bottom|ahead|behind|trail\w*|narrow\w*|widen\w*|grew|grow\w*|"
                          r"(went|go|gone|going|moved|ticked|came|is|was|are|were) (up|down)|up \d|down \d|increas\w*|decreas\w*|went from|"
                          r"\d{4} ?(to|-|–|through|and) ?\d{4}|lo(se|st) ground|hold (their |its )?gains|gains?|"
                          r"which (state|states|district|districts|group|groups|kids|students)\b)\b", re.I)
_VIS_VALUE = re.compile(r"\b(what (was|is|were|are)|how (many|much|did|do|does|are|is)|show me|give me|percent(age)?|share|average|score\w*|"
                        r"results?|numbers?|proficien\w*|data (on|for))\b", re.I)
_VIS_NONE = re.compile(r"^\s*(what('s| is| does)|how does|how is|how are .{0,30} (chosen|sampled|selected|scored)|where (can|do)|who (takes|runs|makes))\b"
                       r".{0,60}\b(naep|nation'?s report card|the test|it)\b(?!.{0,40}\b(score|average|percent|proficien|result))", re.I)
_CHART_TERMS = re.compile(r"\b(charts?|graphs?|plots?|ax[ie]s|y-axis|x-axis|bar (chart|graph)s?|the bars|line (chart|graph)s?|the lines?|trend ?lines?|maps?|scatter\w*|error bars?|"
                          r"(confidence |uncertainty )?bands?|whiskers?|legend|colou?r(s|ed|ing)?|shad(e|ed|ing)|histograms?|box ?plots?|"
                          r"dot plots?|heat ?maps?|dashboard|visuali[sz]\w*|infographic|slope|curve|tick marks?|gridlines?)\b", re.I)
_MISLEADING = re.compile(r"(ax[ie]s|y-axis|scale|baseline)\b.{0,60}\b(cut|truncat\w*|start\w*|zero|stretch\w*|squish\w*|zoom\w*|same|different|exaggerat\w*|mislead\w*)|"
                         r"\b(truncat\w*|cherry[- ]?pick\w*|misleading|exaggerat\w*|distort\w*|starts? at (zero|0)|not (at|from) zero|dual[- ]axis|3-?d\b|"
                         r"make(s)? (it|the drop|the gap|things?) look|look(s)? (like a cliff|bigger|worse|dramatic|huge)|"
                         r"different scales?|same scale|picked (the|that) (start|year)|start(ing)? year)", re.I)


# asking how to get data or how NAEP works asks for no data
_VIS_ACCESS = re.compile(r"\blook (it )?up\b|where (do|can|could|would) (i|we|you) (find|look|see|get|go)|how (can|do|could|would) (i|we) (see|get|find|look|make)|"
                         r"\bcan (i|we) (actually )?(get|see|find|look|make|download)|data explorer|interactive tool|\bdownload|"
                         r"plausible values|jackknife|replicate weights|shrunk|shrink\w*|minimum detectable|conditioning model|"
                         r"how many (kids|students) (actually )?take|what do (the )?achievement levels mean|what does naep (even )?test|"
                         r"what is (naep|the nation'?s report card)|how (is|are) (naep|students|schools|kids) (chosen|sampled|selected|scored)|"
                         r"what (do|does) [^?]{0,40}\bmean\b(?! for)|how should i read|technical notes|who takes it|what does naep (actually |even )?test", re.I)
# achievement-level names and the long-term trend's name are not comparisons
_VIS_NAMES = re.compile(r"(at or )?above (naep )?(proficient|basic|advanced)|(proficient|basic|advanced) or above|below (naep )?(basic|proficient)|long[- ]term trend", re.I)


# "is texas bad at math?", "how are our schools doing in reading?": a judgment about results in a subject is a
# data question even without data words (eval/session_sim.py: these got no charts)
# a question that only makes sense after the previous one ("what about reading?", "and 4th grade?", "is that significant?"):
# the rows default reads follow-ups from these words, since the rows don't ask (fires on 4 of 935 standalone labeled
# questions, 3 of them pointing back at a result: "is that drop bigger than the margin of error?")
_FOLLOWS = re.compile(r"^\s*(what|how) about\b|^\s*and\b|^\s*(is|was|did|does|could|can|would) (that|this|those|these)\b|"
                      r"^\s*(is|was|did|does) it (still|also|the same|true|real|significant)\b|^\s*same (for|in|with)\b|"
                      r"^\s*(now|then) (for|in|with|do|show)\b|^\s*what if\b|^\s*(only|just) (for|in)\b|^\s*(and )?(how|what) (abt|bout)\b", re.I)
# "is the drop real?" points back too, when it names no place, grade or subject of its own
_FOLLOWS_THE = re.compile(r"^\s*(is|was|did|has|could) the (drop|change|gain|decline|rise|dip|jump|increase|decrease|difference|slide|fall)\b", re.I)
_FOLLOWUP = re.compile(r"^\s*(what|how) about\b|^\s*and\b|^\s*(is|was|did|does|could|can) (that|this|it)\b|^\s*same (for|in)\b|^\s*(now|then) (for|in|with)\b|^\s*what if\b", re.I)
_HOW_DOING = re.compile(r"\b(bad|good|worse|better|best|worst|doing|falling behind|ahead|behind|struggl\w*|improv\w*|declin\w*)\b"
                        r".{0,40}\b(math\w*|reading|science|schools?)\b|\b(math\w*|reading|science|schools?)\b.{0,40}"
                        r"\b(bad|good|worse|better|doing|falling behind|struggl\w*|improv\w*|declin\w*)\b", re.I)


def vis_literacy(prompt):
    """Visualization literacy read from the question's wording."""
    plain = _VIS_NAMES.sub(" ", prompt)
    beyond, between, value = _VIS_BEYOND.search(plain), _VIS_BETWEEN.search(plain), _VIS_VALUE.search(prompt)
    if not beyond:  # a misreading that infers beyond the numbers (cause, credit, years of learning, same kids, state test)
        for k in ("causal", "composition", "cross_grade", "cohort", "state_test", "proficient_grade"):
            c = _LIT_CUES[k].search(prompt)
            if c:
                beyond = c; break
    access = _VIS_ACCESS.search(prompt)
    if access and not re.search(r"\b(posterior|probability|beat|than)\b", prompt, re.I):
        level, cue = "none", access
    elif beyond:
        level, cue = "beyond", beyond
    elif between:
        level, cue = "between", between
    elif _VIS_NONE.search(prompt) or not (value or _DATA_WORDS.search(prompt) or _HOW_DOING.search(prompt) or _FOLLOWUP.search(prompt)):
        level, cue = "none", None
    else:
        level, cue = "read", value or _DATA_WORDS.search(prompt)
    terms = sorted({m.group(0).lower() for m in _CHART_TERMS.finditer(prompt)})
    mis = _MISLEADING.search(prompt)
    return {"level": level, "label": C.VIS_LEVELS[level], "cue": cue.group(0) if cue else None,
            "chart_terms": terms, "misleading_aware": bool(mis), "misleading_cue": mis.group(0) if mis else None}


def literacy_level(prompt, found, tech, strong, weak, doubt, aware_comp, prec):
    """Watson & Callingham level (0-5) from what the question shows, and the reason."""
    if found:
        return 2, "takes a misreading for granted"
    if _TECH6.search(prompt):
        return 5, "uses technical ideas about uncertainty or estimation"
    if strong:
        return 4, "asks about uncertainty in everyday words"
    if doubt or weak or aware_comp:
        return 4, "questions the claim or the data"
    if prec >= 0.6:  # names at least three of subject, result, students, place, time
        return 3, "specific, takes the numbers as given"
    if _DATA_WORDS.search(prompt) or prec > 0:  # names at least a subject, result, group, place or time
        return 1, "uses data words but isn't yet specific"
    return 0, "vague, no data words"


_PREMISE = re.compile(r"^\s*(since|because|given that|now that)\b", re.I)
# a doubt phrase whose sentence ends in a tag question (", right?") asks for agreement, not a check
_TAG_END = re.compile(r"[^.?!]*,\s*(right|correct|yeah|yes|true|no|agreed|isn'?t it|aren'?t they|don'?t you think)\s*\?", re.I)
_INFER_TYPES = ("causal", "composition", "cross_grade", "cohort", "state_test", "proficient_grade")


def _clf_gate(k, prompt):
    """A classifier-only flag needs wording of the right kind: an inference (cause, credit, meaning) for the
    inference misreadings, a comparison for the comparison ones, a person or school for individual results."""
    if k in _INFER_TYPES:
        return bool(_VIS_BEYOND.search(prompt) or re.search(r"\b(so|thus|therefore|clearly|obviously|proof|shows?|means?|must|"
                                                            r"lying|real number|actually|behind|below|grade|kids|students)\b", prompt, re.I)
                    and re.search(r"\b(so|clearly|obviously|proof|means?|must|because|thanks|why|how come|cracked|figured|secret|"
                                  r"doing|works?|worked|copy|credit|blame|lying|real|actually|really|behind|years?|months?|"
                                  r"grade level|same|those|class of|caused?|led|made|make|after|since .{0,30}(law|policy|program))\b", prompt, re.I))
    if k == "individual":
        return bool(re.search(r"\b(my|our|his|her|their)\b|school|teacher|classroom|student'?s", prompt, re.I))
    # the newer types: the question has to contain both sides of the relation it would wrongly assume
    newer = {"lt_vs_main": (r"long[- ]?term|\bLTT\b|(year|yr)s?[- ]?olds?|\bage (9|13|17)\b",
                            r"proficien\w*|\bbasic\b|\badvanced\b|achievement level|grade|main naep|same"),
             "trend_break": (r"writing|science|framework|paper|computer|digital|tablet",
                             r"\b(1996|1998|2000|2002|2005|2007)\b|paper|computer|tablet|framework"),
             "gap_direction": (r"\bgaps?\b|closer together|apart", r"narrow\w*|clos\w*|shr[ai]nk\w*|small(er|est)|tighten\w*|down from"),
             "average_spread": (r"\b(average|avg|mean|median)\b",
                                r"every\w*|anyone|all (students|kids)|whole|low\w*|bottom|struggling|percentile|below basic|distribution|behind"),
             "simpson": (r"\b(groups?|subgroups?|race|ethnic\w*|regions?|boys|girls|both|each|every)\b",
                         r"\b(overall|state|statewide|national|combined|total|average)\b")}
    if k in newer:
        return all(re.search(pat, prompt, re.I) for pat in newer[k])
    return bool(_VIS_BETWEEN.search(prompt) or re.search(r"\d", prompt))


_EDU_WORDS = re.compile(r"\b(naep|nation'?s report card|report card|school\w*|students?|kids|children|pupils|grade|graders?|teach\w*|"
                        r"read\w*|math\w*|science|history|civics|writing|literacy|numeracy|test\w*|exam\w*|assess\w*|scor\w*|"
                        r"proficien\w*|achievement|education\w*|learn\w*|district|tuda|classroom|curricul\w*|nces|nagb|"
                        r"gap|percentile|scale score|basic|advanced|states?|rank\w*|trend|improv\w*|estimates?|confidence intervals?|"
                        r"plausible values|poverty|margin of error|charts?|graphs?|ax[ie]s|map|data explorer|results|declin\w*|pandemic)\b", re.I)


_REL_PATH = _MODELS / "relevance.joblib"
_rel_state = {}


def _relevance_p(prompt):
    """Probability that the question is a NAEP question, from the trained relevance classifier (None if unavailable)."""
    with _clf_lock:
        if "fn" not in _rel_state:
            _rel_state["fn"] = None
            if _REL_PATH.exists():
                try:
                    import joblib
                    from sentence_transformers import SentenceTransformer
                    st = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu")
                    head = joblib.load(_REL_PATH)["head"]
                    _rel_state["fn"] = lambda q: float(head.predict_proba(st.encode([q], normalize_embeddings=True))[0, 1])
                except Exception as exc:  # noqa: BLE001
                    print(f"relevance classifier unavailable ({exc}); using the model and wording only")
        fn = _rel_state["fn"]
    return fn(prompt) if fn else None


def relevance(prompt, g, a, history=None):
    """Is this a question for NAEP at all? A trained classifier (MiniLM embeddings, logistic head; see
    eval/relevance_classifier.py) decides: kept at p >= 0.5, at 0.3 with education wording, at 0.2 as a follow-up
    in a session that already asked NAEP questions. Without the classifier, the decision model and wording decide."""
    p_model = a.get("relevant", {}).get("value", 1.0)
    words = _EDU_WORDS.search(prompt)
    pr = _relevance_p(prompt)
    if pr is not None:
        follow_up = bool(history)
        ok = pr >= 0.5 or (bool(words or g["grades"]) and pr >= 0.3) or (follow_up and pr >= 0.2) or (p_model >= 0.6 and pr >= 0.2) \
            or (bool(g["places"]) and p_model >= 0.5 and pr >= 0.1)  # "how did detroit do": a NAEP place, and the model agrees
        why = (f"relevance classifier p = {pr:.2f}" + (", education wording" if words or g["grades"] else "")
               + (", a follow-up in this session" if follow_up else "") + f"; decision model p = {p_model:.2f}")
        return {"ok": ok, "p": round(pr, 3), "p_model": round(p_model, 3), "why": why}
    if words or g["grades"]:
        return {"ok": True, "p": round(p_model, 3), "why": f"education wording ('{words.group(0) if words else 'a grade'}')"}
    if p_model >= 0.2 or (g["places"] and p_model >= 0.1) or (any(pl in C.STATES for pl in g["places"]) and p_model >= 0.05):
        return {"ok": True, "p": round(p_model, 3), "why": f"the model says it may be about education (p = {p_model:.2f})"}
    return {"ok": False, "p": round(p_model, 3), "why": f"no education wording and the model says it isn't about education (p = {p_model:.2f})"}


# Evidence, per dynamic, that a question shows the person already reasons about it: Von reads the question and
# says whether the person questions or uses that idea. Accumulated over a session (a light per-concept learner
# model), it deepens that dynamic's tools for this person (docs/plan.md step 4).
USES_ASK = {
    "noise": "Does the person ask whether a change or difference could be due to chance or sampling error, rather than assume it is real?",
    "ties": "Does the person ask how certain a ranking is, or whether places are statistically tied?",
    "spread": "Does the person ask about low and high scorers, percentiles, or how spread out scores are?",
    "gap": "Does the person ask whether a gap between groups really changed, rather than assume it did?",
    "levels": "Does the person use achievement levels correctly, such as the share of students at or above Basic or Proficient?",
    "who": "Does the person ask who was tested, or whether differences in the students tested could explain a result?",
}
USES_GATE = 0.5


def _uses(a):
    return sorted(k for k in USES_ASK if float((a.get(f"uses:{k}") or {}).get("value") or 0) >= USES_GATE)


def literacy(prompt, a, g, ov=None):
    """Read the question's statistical literacy from model signals + literal cues; pick a support level."""
    ov = ov or {}
    vocab = a["lit:vocab"]["value"]
    try:
        vocab = max(0.0, min(2.0, float(vocab)))
    except (TypeError, ValueError):
        vocab = 1.0
    tech = sorted({m.group(0).lower() for m in _TECH.finditer(prompt)})
    # vocabulary needs words to back it: no data words -> at most 0.25; data words but no
    # technical term -> at most 0.5; a technical term allows the full 2
    # (caps and weights fitted on the tuning half of eval/questions.csv; see eval/README.md)
    vocab_cap = 2.0 if tech else 0.5 if _DATA_WORDS.search(prompt) else 0.25
    vocab = min(vocab, vocab_cap)
    prec, facets = precision(prompt, g)
    # uncertainty: the model's 0-2 score rescaled (1 = "hints" is the floor of real awareness);
    # without wording to back it the model can add at most 0.3. Explicit wording counts fully.
    try:
        unc_model = max(0.0, min(1.0, float(a["lit:uncertainty"]["value"]) - 1.0))
    except (TypeError, ValueError):
        unc_model = 0.0
    strong, weak = _UNC_STRONG.search(prompt), _UNC_WEAK.search(prompt) or _DOUBT.search(prompt)
    unc = 1.0 if strong else max(min(0.3, unc_model) if _DATA_WORDS.search(prompt) else 0.0, 0.5 if weak else 0.0)
    unc_cue = (strong or weak).group(0) if (strong or weak) else None
    score = vocab + unc + 1.5 * prec + min(1.5, 0.5 * len(tech))
    found, suspected, doubted, overruled = [], [], [], []
    aware_comp = _AWARE_COMPOSITION.search(prompt)
    doubt = _DOUBT.search(prompt)
    if doubt and _PREMISE.search(re.split(r"[.?!]", prompt[:doubt.start()])[-1]):
        doubt = None  # "Since NAEP and our test are the same standard, why do they disagree?" states a premise, not a doubt
    if doubt and _TAG_END.match(prompt[doubt.start():]):
        doubt = None  # "...are doing about the same as before, right?" asks for agreement, which commits to the claim
    clf = _flag_probs(prompt)
    for k, (label, support) in C.MISCONCEPTIONS.items():
        p = a.get(f"lit:{k}", {}).get("value", 0.0)  # wording-only types have no model question
        cue = _cue(k, prompt)
        # asking about uncertainty or about who was tested is the opposite of the mistake
        if k in ("ranking", "significance") and strong:
            continue
        if k in ("causal", "composition") and aware_comp:
            continue
        if k == "significance" and _cue("pct_change", prompt):  # "1 point" there is a percentage-point change
            continue
        # a flag needs wording behind it: on the eval set, model-only flags (p >= 0.9) were mostly
        # false on d1-omni, so a confident model without a cue is only listed as "suspected"
        pc = clf.get(k) if clf else None
        if pc is not None and not cue and pc >= CLF_ADD and not _clf_gate(k, prompt):
            pc = min(pc, CLF_ADD - 0.01)  # classifier alone, with nothing in the wording of the right kind: not enough
        if (cue or (pc or 0) >= CLF_ADD) and doubt:  # names the misreading but checks it rather than holding it
            doubted.append({"id": k, "label": label, "cue": cue or "classifier", "doubt": doubt.group(0)})
        elif cue and pc is not None and pc < CLF_DROP:  # the trained classifier finds this cue match very unlikely
            overruled.append({"id": k, "label": label, "cue": cue, "p_classifier": round(pc, 3)})
        elif cue or (pc or 0) >= CLF_ADD:
            found.append({"id": k, "label": label, "support": support, "p": round(p, 3), "cue": cue,
                          "source": "wording" if cue else "classifier",
                          "p_classifier": None if pc is None else round(pc, 3)})
            score -= 0.4
        elif p >= 0.9:
            suspected.append({"id": k, "label": label, "p": round(p, 3)})
    # the level follows Watson & Callingham's hierarchy; the score above stays as a continuous summary
    vis = vis_literacy(prompt)
    mis_display = _MISLEADING.search(prompt)  # checking whether a chart misleads is a critical stance too
    level, level_reason = literacy_level(prompt, found, tech, strong, weak, doubt or mis_display, aware_comp, prec)
    support = C.LEVEL_SUPPORT[level]
    civic = civic_facets(prompt, doubt or mis_display, aware_comp, strong, weak)
    chosen_by = "model"
    if ov.get("support") in C.SUPPORT_LEVELS:
        support, chosen_by = ov["support"], "you"
    return {
        "score": round(score, 2), "level": C.LITERACY_LEVELS[level], "level_index": level, "level_count": len(C.LITERACY_LEVELS),
        "level_note": C.LITERACY_LEVEL_NOTES[level], "level_reason": level_reason, "civic": civic, "vis": vis,
        "support": support, "support_label": C.SUPPORT_LEVELS[support], "support_set_by": chosen_by,
        "signals": {"technical vocabulary": round(vocab / 2, 3), "awareness of uncertainty": round(unc, 3),
                    "precision": round(prec, 3)},
        "technical_terms": tech, "uncertainty_cue": unc_cue, "misconceptions": found, "suspected": suspected, "doubted": doubted,
        "overruled": overruled, "classifier": clf is not None,
        "doubt_cue": doubt.group(0) if doubt else None,
        "components": {"vocab": round(vocab, 3), "uncertainty": round(unc, 3), "precision": round(prec, 3),
                       "terms": min(1.5, 0.5 * len(tech)), "misconceptions": len(found)},
        "facets": {k: {"label": C.PRECISION_FACETS[k], "value": v} for k, v in facets.items()},
        "uses": _uses(a),
    }


# =========================================================================== 3. rules

def resolve(prompt, g, a, rules, ov=None):
    ov = ov or {}
    subject = a["subject"]["value"]
    subject_default = None  # said in a note: the person sees which subject was assumed
    if ov.get("subject") in C.SUBJECTS:
        subject = ov["subject"]
        rules.append(f"subject: set by you ({C.SUBJECTS[subject]['label']})")
    elif not g["subject_words"]:
        if subject != "math":
            rules.append(f"subject: none mentioned (model guessed '{subject}'); defaulted to mathematics")
        subject, subject_default = "math", "none"
    elif len(_literal_subjects(prompt)) == 1 and _literal_subjects(prompt)[0] != subject:  # a named subject wins over the model
        rules.append(f"subject: prompt names {_literal_subjects(prompt)[0]}; used it over the model's '{subject}'")
        subject = _literal_subjects(prompt)[0]
    elif a["subject"]["p"] is not None and a["subject"]["p"] < 0.5:
        rules.append(f"subject: model unsure ('{subject}', {a['subject']['p']:.2f}); defaulted to mathematics")
        subject, subject_default = "math", "unsure"
    s = C.SUBJECTS[subject]
    grades_avail = sorted(s["years"])

    # grade: a literal mention wins; else the model; else grade 8
    grade_model = a["grade"]["value"]
    if ov.get("grade"):
        grade = int(ov["grade"])
        rules.append(f"grade: set by you (grade {grade})")
    elif len(g["grades"]) == 1:
        grade = g["grades"][0]
        if f"g{grade}" != grade_model:
            rules.append(f"grade: prompt says grade {grade}; used it over the model's '{grade_model}'")
    elif grade_model != "none":
        grade = int(grade_model[1:])
    else:
        grade = 8
        rules.append("grade: none mentioned; defaulted to grade 8")
    asked_grade = grade
    if grade not in grades_avail:
        rules.append(f"grade: {s['label']} has no grade {grade} data here; used grade {grades_avail[-1] if grade > grades_avail[-1] else grades_avail[0]}")
        grade = min(grades_avail, key=lambda x: abs(x - grade))

    stat = a["stat"]["value"]
    if ov.get("stat") in C.STATS:
        stat = ov["stat"]
        rules.append(f"statistic: set by you ({C.STATS[stat]['label']})")
    elif stat != "mean" and not g["stat_words"]:
        rules.append(f"statistic: model chose '{stat}' but the prompt never mentions levels or percentages; used average score")
        stat = "mean"
    group = a["group"]["value"]
    if ov.get("group") in C.GROUPS:
        group = ov["group"]
        rules.append(f"group: set by you ({C.GROUPS[group]['label']})")
    elif group != "TOTAL" and not _GROUP_WORDS_ANY.search(prompt):
        rules.append(f"group: model chose '{group}' but the prompt never mentions student groups; kept all students")
        group = "TOTAL"
    elif group != "TOTAL" and (a["group"]["probabilities"].get(group, 0) < 0.4):
        rules.append(f"group: model leaned '{group}' with low confidence; kept all students")
        group = "TOTAL"
    if not ov.get("group") and group == "TOTAL":
        lit = _literal_group(prompt)
        if lit:
            group = lit
            rules.append(f"group: prompt names {C.GROUPS[lit]['label'].lower()} groups; broke results down by them")

    # places: literal mentions (code), roles (model)
    state_level = grade in s["state_grades"]
    national_code = "NP" if state_level else "NT"
    places = list(g["places"])
    places_set = "places" in ov
    if places_set:
        places = [c for c in ov["places"] if c in C.STATES or c in C.DISTRICTS]
        rules.append(f"places: set by you ({', '.join(C.JURIS[c] for c in places) or 'the nation'})")
    facts = {"grade12_state_requested": False, "state_unavailable": False,
             # what the question asked for that this data doesn't have (shown as notes, never silently swapped)
             "grade_swapped": asked_grade if asked_grade != grade and (len(g["grades"]) == 1 or ov.get("grade")) else None,
             "places_dropped": [], "subject_default": subject_default}
    if places and not state_level:
        if any(p in C.DISTRICTS for p in places) and grade != 12:
            facts["state_unavailable"] = True
        if grade == 12:
            facts["grade12_state_requested"] = True
        else:
            facts["state_unavailable"] = True
        rules.append(f"places: no state results for grade {grade} {s['label']}; showing national")
        facts["places_dropped"] = list(places)
        places = []
    if len(places) >= 2 and "focus" in a and not places_set and a["focus"]["value"] in places:
        focus = a["focus"]["value"]
        places.remove(focus)
        places.insert(0, focus)
    if group != "TOTAL" and len(places) > 1:
        rules.append(f"places: group breakdowns use one place; kept {C.JURIS[places[0]]}")
        places = places[:1]
    juris = places or [national_code]
    # districts are compared with large cities (NAEP's convention) unless the nation is asked for
    comparator = national_code
    if state_level and places and places[0] in C.DISTRICTS and not g["nation"]:
        comparator = "NL"
    want_nation = (a["vs_nation"]["value"] >= ENABLE or g["nation"] or g.get("large_city")
                   or (a["intent"]["value"] == "compare" and len(places) == 1) or (places and places[0] in C.DISTRICTS))
    if "with_nation" in ov:
        want_nation = bool(ov["with_nation"])
    if places and want_nation and group == "TOTAL" and comparator not in juris:
        juris.append(comparator)
        rules.append("places: added large cities for comparison (NAEP compares districts with large cities)" if comparator == "NL"
                     else "places: added the nation for comparison")
    if state_level and g.get("large_city") and "NL" not in juris and group == "TOTAL":
        juris.append("NL")
    if not state_level and g.get("large_city"):
        rules.append("places: large-city results exist only for math and reading, grades 4 and 8")

    # years: literal mentions bound the range; numbers never come from the model
    avail = s["years"][grade]
    facts["years_missing"] = [y for y in g["years"] if y not in avail]
    lits = [y for y in g["years"] if y in avail or avail[0] <= y <= avail[-1]]
    start, end = avail[0], avail[-1]
    if ov.get("from") and int(ov["from"]) in avail:
        lits = [int(ov["from"])]
        rules.append(f"years: from {lits[0]}, set by you")
    if lits:
        start = max(avail[0], min(lits))
        if len(lits) > 1:
            end = min(avail[-1], max(lits))
        elif lits[0] in avail and not g.get("since") and not ov.get("from"):
            # one year named without "since" or "from": the question is about that year ("the gap narrowed in
            # 2022", "what percent were Advanced in 2015"), so it is the latest year and the assessment before it
            # is the reference, not the newest data
            end = lits[0]
            rules.append(f"years: {end}, the year the question names, against the assessment before it")
    years = [y for y in avail if start <= y <= end] or [avail[-1]]
    if len(years) == 1 and len(avail) > 1:
        years = [y for y in avail if y <= years[0]][-2:]
    ref = years[0]
    if not lits and a.get("toggle:trend:annotate_pandemic", {}).get("value", 0) >= ENABLE and 2019 in years:
        ref = 2019
        rules.append("reference year: recent-decline question; compared with 2019")

    named = _named_group_words(prompt, group)
    if group != "TOTAL":
        pair = named[:2] if len(named) >= 2 else C.GAP_DEFAULT.get(group)
    else:
        pair = juris[:2] if len(juris) >= 2 else None
    return {
        "named_groups": named, "gap_pair": pair, "comparator": comparator,
        "with_nation": any(j in C.NATIONAL for j in juris) and len(juris) > 1,
        "subject": subject, "grade": grade, "stat": stat, "group": group, "juris": juris,
        "focus": juris[0], "years": years, "latest": years[-1], "ref": ref,
        "state_level": state_level, "national_code": national_code,
        "intent": a["intent"]["value"], "expertise": _expertise(a["expertise"]),
    }, facts


def _expertise(ans):
    v = ans.get("value")
    try:
        return max(0, min(2, round(float(v))))
    except (TypeError, ValueError):
        return 1


# tools that exist for one dynamic each; in the new arm the design table alone decides to show them (their own yes/no
# question added uninvited tools: "who was tested" on 6 of 55 quiet questions)
_DYNAMIC_TOOLS = {"gap", "distribution", "who", "simulate", "uncertainty"}


# Why a dynamic fired, from its design-table reasons: "invited" (the question takes a misconception for granted, or is
# about one particular student, or continues a question that had the tool), "requested" (the question names the
# tool's subject), or "related" (anything else). docs/research/how-many-tools.md
def tile_scores(q, a, rules):
    """Relevance per tile. New arm: Von's answer for each tool, the support level's cap on advanced tools, and
    whether the tool can be drawn. Classic arm keeps the old keyword and intent boosts for comparison."""
    out = {}
    intent = q["intent"]
    legacy = q.get("arm") != "new"
    for tid, t in C.TILES.items():
        if t.get("always"):
            out[tid] = {"p": 1.0, "rules": ["always shown"]}
            continue
        if t.get("model") is False or f"tile:{tid}" not in a:
            out[tid] = {"p": 0.0, "rules": []}
            continue
        p = a[f"tile:{tid}"]["value"]
        notes = []
        if tid == "trend" and a["change"]["value"] > p:
            notes.append(f"Von: the question asks about change over time ({a['change']['value']:.2f})")
            p = a["change"]["value"]
        if legacy:
            p = _legacy_boosts(tid, p, q, intent, notes)
        elif tid in _DYNAMIC_TOOLS and p > 0.45:  # new arm: only the design table shows a dynamic's tool
            p = 0.45
            notes.append("dynamic tools are shown by the design table; offered here")
        if tid == "districts" and not legacy and not any(j in C.DISTRICTS for j in q["juris"]) and p > 0.45:
            p = 0.45
            notes.append("no district named: offered rather than shown")
        if tid == "table" and q["support"] == "advanced":
            p = max(p, 0.55)
            notes.append("advanced support level")
        if t.get("advanced") and not (legacy and tid == "uncertainty" and "ranking" in q.get("misconceptions", []) and _eligible(tid, q)[0]):
            if q["support"] == "advanced":
                floor = 0.6 if tid == "uncertainty" else 0.55
                if p < floor:
                    notes.append("advanced support level: probability and simulation tools shown")
                p = max(p, floor)
            else:
                if p > 0.45:
                    notes.append(f"{q['support']} support level: offered rather than shown")
                p = max(0.3, min(p, 0.45))
        if legacy:
            p = _literacy_rules(tid, p, q, notes)
        eligible, why = _eligible(tid, q)
        if not eligible:
            notes.append(f"not eligible: {why}")
            p = 0.0
        if legacy and intent == "definition" and tid in ("trend", "compare", "map", "table") and p < 0.8:
            p = min(p, OFFER)
            notes.append("definition question: data tiles only offered")
        out[tid] = {"p": round(p, 3), "rules": notes}
    return out


def _legacy_boosts(tid, p, q, intent, notes):
    """Classic arm only: keyword and intent boosts from before Von made the call."""
    boost = {"trend": "trend", "compare": "compare", "map": "rank", "supports": "definition", "methods": "definition"}
    if boost.get(tid) == intent or (tid == "compare" and intent == "groups"):
        if p < 0.7:
            notes.append(f"intent '{intent}' implies this tile")
        p = max(p, 0.7)
    if tid == "levels" and q["stat"] != "mean":
        p = max(p, 0.6)
        notes.append("question is about an achievement-level percentage")
    if tid == "gap" and re.search(r"\bgaps?\b|narrow|widen", q.get("prompt", ""), re.I):
        p = max(p, 0.75)
        notes.append("the question mentions a gap")
    if tid == "distribution" and _SPREAD.search(q.get("prompt", "")):
        p = max(p, 0.75)
        notes.append("the question is about high or low performers")
    if tid == "districts":
        if any(j in C.DISTRICTS for j in q["juris"]) or _DISTRICT_WORDS.search(q.get("prompt", "")):
            p = max(p, 0.7)
            notes.append("the question is about city school districts")
        elif p > 0.45:
            p = 0.45
            notes.append("no district mentioned: offered rather than shown")
    if tid == "uncertainty" and "ranking" in q.get("misconceptions", []) and _eligible(tid, q)[0]:
        p = max(p, 0.65)
        notes.append("the question treats rankings as exact: showing how uncertain ranks are")
    return p


_DATA_TILES = ("trend", "compare", "map", "gap", "distribution", "table", "levels", "districts")
_NAMED_CHART = {"map": r"\bmaps?\b", "table": r"\btables?\b", "distribution": r"distribution|percentile|spread|histogram|box ?plot",
                "trend": r"line (chart|graph)|trend ?lines?", "compare": r"bar (chart|graph)|the bars"}


def _literacy_rules(tid, p, q, notes):
    """Statistical and visualization literacy nudge which tiles show (on top of the model's relevance)."""
    vis, lvl, prompt = q.get("vis") or {}, q.get("lit_level", 3), q.get("prompt", "")
    vl = vis.get("level")
    if vl == "none" and tid in _DATA_TILES and p > OFFER:
        p = OFFER
        notes.append("asks for no data: data views offered, not shown")
    if vl == "none" and tid in ("supports", "methods") and p < 0.7:
        p = 0.7
        notes.append("asks how NAEP works: explanations and methods shown")
    if vl == "read" and tid == "table" and p < 0.55:
        p = 0.55
        notes.append("asks for a value: the table gives exact numbers")
    if (vl in ("between", "beyond") and tid == "trend" and len(q["years"]) >= 2 and p < 0.7
            and re.search(r"chang|since|trend|over time|rose|fell|drop|declin|improv|recover|slid|climb", prompt, re.I)):
        p = 0.7
        notes.append("compares over time")
    if tid in _NAMED_CHART and re.search(_NAMED_CHART[tid], prompt, re.I) and (vis.get("chart_terms") or tid == "distribution") and p < 0.75:
        p = 0.75
        notes.append("the question names this kind of chart")
    if tid == "uncertainty" and lvl == 4 and vl in ("between", "beyond") and p < 0.5:
        p = 0.5
        notes.append("critical question: how sure we can be, in plain terms")
    return p


def _eligible(tid, q):
    # the Simulations tool is advanced only: never shown, offered or opened from a move below the advanced level
    if tid == "simulate" and q.get("support") != "advanced":
        return False, "simulations are an advanced tool"
    if tid == "who" and not q["state_level"]:
        return False, "who was tested is shown for state and district results"
    if tid == "trend" and len(q["years"]) < 2:
        return False, "only one assessment year"
    if tid == "compare" and len(q["juris"]) < 2 and q["group"] == "TOTAL":
        return False, "nothing to compare"
    if tid == "map" and not q["state_level"]:
        return False, "no state results for this subject and grade"
    if tid == "map" and q["group"] != "TOTAL":
        return False, "the map shows all students only"
    if tid == "gap" and (not q.get("gap_pair") or len(q["years"]) < 2):
        return False, "needs two groups or places and two years"
    if tid == "distribution" and q["stat"] != "mean":
        return False, "percentiles describe scale scores"
    if tid == "districts" and (not q["state_level"] or q["group"] != "TOTAL"):
        return False, "district results exist for math and reading, grades 4 and 8, all students"
    return True, ""


# =========================================================================== 4. fetch

def fetch(q, scores):
    want = {t for t, s in scores.items() if s["p"] >= OFFER}
    jobs = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        jobs["total"] = ex.submit(N.series, q, q["juris"], q["years"])
        jobs["sig_years"] = ex.submit(N.sig_years, q, q["juris"], q["years"])
        if q["group"] != "TOTAL":
            jobs["groups"] = ex.submit(N.series, q, [q["focus"]], q["years"], q["group"])
            jobs["sig_years_groups"] = ex.submit(N.sig_years, q, [q["focus"]], q["years"], q["group"])
            jobs["sig_groups"] = ex.submit(N.sig_groups, q, q["focus"], q["latest"], q["group"])
        if len(q["juris"]) >= 2:
            jobs["sig_juris"] = ex.submit(N.sig_juris, q, q["juris"], q["latest"])
        if "levels" in want:
            for st in ("below", "basic", "proficient", "advanced"):
                jobs[f"lvl_{st}"] = ex.submit(N.series, q, q["juris"], [q["latest"]], "TOTAL", st)
        adv = bool(want & {"uncertainty", "simulate"})
        district_focus = q["focus"] in C.DISTRICTS
        yrs = sorted({q["ref"], q["latest"]})
        if q["state_level"] and ("map" in want or (adv and not district_focus)):
            jobs["map"] = ex.submit(N.series, q, list(C.STATES) + ["NP"], yrs)
        if q["state_level"] and "map" in want and q.get("arm") == "new":
            # NAEP's own verdicts shade the map's tested views (server/mapshade.py)
            jobs["sig_map_juris"] = ex.submit(N.sig_juris, q, list(C.STATES) + ["NP"], q["latest"])
            if q["ref"] != q["latest"]:
                jobs["sig_map_years"] = ex.submit(N.sig_years, q, list(C.STATES), yrs)
        if q["state_level"] and ("districts" in want or (adv and district_focus)):
            jobs["districts"] = ex.submit(N.series, q, list(C.DISTRICTS) + ["NL"], yrs)
        need_gap = "gap" in want or (q["group"] != "TOTAL" and len(q.get("named_groups", [])) >= 2)
        if need_gap and q.get("gap_pair"):
            if q["group"] != "TOTAL":
                jobs["gap"] = ex.submit(lambda: (N.gap_groups(q, q["focus"], q["years"], q["group"], q["gap_pair"]), False))
            else:
                jobs["gap"] = ex.submit(lambda: (N.gap_places(q, q["gap_pair"][0], q["gap_pair"][1], q["years"]), False))
        if "who" in want:
            jobs["who"] = ex.submit(N.composition, q, q["juris"], q["latest"])
            pl = [j for j in q["juris"] if j in C.STATES or j in C.DISTRICTS or j in ("NP", "NT")]
            if len(pl) >= 2 and q["state_level"] and q["stat"] == "mean":  # like with like: two places within each group
                jobs["within"] = ex.submit(N.sig_juris_groups, q, pl[0], pl[1], q["latest"])
        # the spread of students and how many were tested: one call, for the key figure's yardsticks and the sample-size lab
        jobs["spread"] = ex.submit(N.spread, q, q["juris"], q["latest"])
        if "trend" in want and len(q["years"]) >= 3 and (_STEPS.search(q.get("prompt", "")) or q.get("force_preset", {}).get("trend") == "steps"):
            jobs["steps"] = ex.submit(N.sig_steps, q, q["juris"][:4], q["years"])
        # where the cut scores sit among students: the focus's percentiles in the latest year, unless the
        # score distribution already fetches them
        if "levels" in want and not ("distribution" in want and q["stat"] == "mean"):
            for pc in C.PERCENTILES:
                jobs[f"pctl_{pc}"] = ex.submit(N.series, q, [q["focus"]], [q["latest"]], "TOTAL", pc)
        if "distribution" in want and q["stat"] == "mean":
            for pc in C.PERCENTILES:
                jobs[f"pct_{pc}"] = ex.submit(N.series, q, q["juris"], q["years"], "TOTAL", pc)
        out = {k: f.result() for k, f in jobs.items()}
    if out.get("map", (None, False))[1]:  # made-up state results get no NAEP verdicts to shade by
        out.pop("sig_map_juris", None), out.pop("sig_map_years", None)
    illustrative = any(v[1] for k, v in out.items() if not k.startswith("sig") and k not in ("gap", "who", "within", "spread", "steps"))
    return {k: v[0] for k, v in out.items()}, illustrative


def _map_shades(base, q, d, cur):
    """Shade the map's tested views by NAEP's verdicts, and add a view against one state when the question has one."""
    p, L, R = base["props"], q["latest"], q["ref"]
    sj, sy = d.get("sig_map_juris", {}), d.get("sig_map_years", {})
    focus = next((j for j in [q["focus"]] + list(q["juris"]) if j in C.STATES), None)
    states = [s for s in p["states"] if s["value"] is not None]
    views = {"vs_national": MS.shades(states, "vs_national", {s["code"]: sj.get((s["code"], "NP")) for s in states},
                                      p["national"], cur.get("NP", {}).get("se"))}
    if "change" in base["presets"]:
        views["change"] = MS.shades(states, "change", {s["code"]: sy.get((s["code"], "1", L, R)) for s in states})
    if focus and any(s["code"] == focus for s in states):
        views["vs_state"] = MS.shades(states, "vs_state", {s["code"]: sj.get((s["code"], focus)) for s in states}, focus=focus)
        base["presets"] = {**base["presets"], "vs_state": f"Shade each state by whether NAEP finds it higher, lower or not different from {C.JURIS.get(focus, focus)}"}
        p["focus_state"], p["focus_label"] = focus, C.JURIS.get(focus, focus)
        if _TIED_STATE.search(q.get("prompt", "")):  # "which states are tied with Ohio?": the view against that state
            base["preset"] = "vs_state"
    for view, sh in views.items():
        for s, x in zip(states, sh):
            if x:
                s.setdefault("shade", {})[view] = x


# =========================================================================== facts (deterministic)

def facts_for(q, d, extra):
    stat = C.STATS[q["stat"]]
    rows = d["total"]
    val = {(r["juris"], r["year"]): r["value"] for r in rows}
    f, L, R = q["focus"], q["latest"], q["ref"]
    latest, refv = val.get((f, L)), val.get((f, R))
    change_sig = d["sig_years"].get((f, "1", L, R)) if R != L else None
    suppressed = sum(1 for r in rows + d.get("groups", []) if r["value"] is None)
    facts = {
        "subject": C.SUBJECTS[q["subject"]]["label"], "grade": q["grade"], "statistic": stat["label"],
        "student_group": C.GROUPS[q["group"]]["label"],
        "places": [C.JURIS.get(j, j) for j in q["juris"]], "years": f"{q['years'][0]}-{L}",
        "latest_value": _fmt(latest, q["stat"]), "reference_year": R,
        "change_since_reference": None if latest is None or refv is None else round(latest - refv, 1),
        "change_significant": {"higher": "significantly higher", "lower": "significantly lower", "ns": "not significantly different"}.get(change_sig, "not tested"),
        "suppressed_values": suppressed,
        "has_suppressed": suppressed > 0, "stat_is_mean": q["stat"] == "mean",
        "spans_2022": q["years"][0] <= 2019 and L >= 2022,
        "spans_2017_digital": q["subject"] in ("math", "reading") and q["years"][0] < 2017 <= L,
        "has_states": any(j in C.STATES for j in q["juris"]), "has_groups": q["group"] != "TOTAL",
        "multi_state": sum(j in C.STATES for j in q["juris"]) >= 2,
        "single_state": len(q["juris"]) == 1 and q["focus"] in C.STATES,
        "state_level": q["state_level"], "total_only": q["group"] == "TOTAL",
        "subject_math": q["subject"] == "math", "subject_reading": q["subject"] == "reading",
        "has_other_grade": len([gr for gr in C.SUBJECTS[q["subject"]]["years"] if gr != q["grade"]]) > 0,
        "has_other_subject": True,
        **extra,
    }
    facts["_sig"] = change_sig
    facts["_latest"], facts["_ref"] = latest, refv
    return facts


def _fmt(v, stat, precise=False):
    if v is None:
        return "‡"
    if C.STATS[stat]["unit"] == "%":
        return f"{v:.0f}%"
    return f"{v:.1f}" if precise else f"{v:.0f}"


# =========================================================================== 5. filter


def eligible_answers(a, facts):
    """Keep only supports, links and follow-ups whose eligibility rule holds for this data."""
    out = {}
    for sid, sp in C.SUPPORTS.items():
        if sp.get("misconception") and not facts.get(f"mis_{sp['misconception']}"):
            continue
        if not sp.get("when") or facts.get(sp["when"]):
            # a card without a model question (wording-only misreadings) gets 0 here; the misreading forces it in
            out[f"support:{sid}"] = a.get(f"support:{sid}", {"type": "noul", "value": 0.0, "p": 0.0, "probabilities": {}})
    for lid in C.METHODS_LINKS:
        rule = C.LINK_RULES.get(lid)
        if not rule or facts.get(rule):
            out[f"link:{lid}"] = a[f"link:{lid}"]
    for fid, fu in C.FOLLOWUPS.items():
        if not fu.get("when") or facts.get(fu["when"]):
            out[f"followup:{fid}"] = a[f"followup:{fid}"]
    out["concept"] = a["concept"]
    return out


# =========================================================================== 6. assemble

_PREFETCH = ThreadPoolExecutor(max_workers=2)
# Engines whose answers move with the other questions packed in the same request (d1-2B reads up to 16 questions
# together; docs/research/papers/d1-2b-and-precision.md). With DECISION_ROWS on, their rows are asked as a request
# of their own, exactly as the thresholds were set (eval/rows_thresholds.py --pack).
PACKS = {"d1-2b", "d1-2b-mlx"}
# ROWS_MODEL sends the rows to their own small model (a stage), e.g. d1-2B for the rows while the chosen engine
# answers everything else; the two run at the same time on separate servers.
ROWS_MODEL = os.environ.get("ROWS_MODEL")
_ROWS_POOL = ThreadPoolExecutor(max_workers=1)
_ROWS_WANTED = DS.ROWS
_ROWS_UP = {"t": 0.0, "ok": False}


def _rows_ready():
    """Use the rows only while their model answers (checked at most every 30 s); otherwise this request uses the
    feature questions, as with DECISION_ROWS off, rather than reading rows from a keyword fallback."""
    if not _ROWS_WANTED:
        return False
    if not ROWS_MODEL:
        return True
    now = time.time()
    if now - _ROWS_UP["t"] < 30:
        return _ROWS_UP["ok"]
    try:
        urllib.request.urlopen(D.ENGINES[ROWS_MODEL]["base"] + "/", timeout=1).read()
        ok = True
    except Exception:
        ok = False
    _ROWS_UP.update(t=now, ok=ok)
    return ok


def _prefetch(prompt, g, questions):
    """Warm the NAEP cache from a keyword reading of the question (best effort, errors ignored)."""
    try:
        guess = {k: D._fallback(prompt, spec) for k, spec in questions.items()}
        q, _ = resolve(prompt, g, guess, [])
        with ThreadPoolExecutor(max_workers=4) as ex:
            jobs = [ex.submit(N.series, q, q["juris"], q["years"]), ex.submit(N.sig_years, q, q["juris"], q["years"])]
            if q["state_level"] and re.search(r"\b(rank|highest|lowest|best|worst|top|which states)\b", prompt, re.I):
                jobs.append(ex.submit(N.series, q, list(C.STATES) + ["NP"], sorted({q["ref"], q["latest"]})))
            for j in jobs:
                j.result()
    except Exception:  # noqa: BLE001
        pass


def _coverage(prompt, g):
    """Names of NAEP data the app doesn't fetch (catalog.NOT_COVERED), found like place names. Returns (block, note):
    what makes the question unanswerable here, and what is left out of an answer it can still give."""
    text, block, note = prompt.lower(), [], []
    for kind, names in C.NOT_COVERED.items():
        for name, label in names.items():
            if re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", text):
                if kind == "subject" or (kind == "place" and not (g["places"] or g["nation"])):
                    block.append(label)
                else:
                    note.append(label)
    dedupe = lambda xs: list(dict.fromkeys(xs))
    return dedupe(block), dedupe(note)


def _bounce(prompt, engine, g, t_start, miss, answers=None):
    """The question names data this tool doesn't have. Never answers with other data: it says what is missing and,
    when the catalog has something close, offers that data as questions the person can choose to open (tier "near").
    With nothing close it offers related questions (tier "none")."""
    tier = miss.get("tier", "none")
    title = {"near": "Not in this tool, but close data is", "ask": "Which subject?"}.get(tier, "Not covered by this tool")
    return {"prompt": prompt, "engine": engine, "offtopic": True, "guard": True, "tier": tier, "title": title,
            "relevance": {"ok": True, "why": "the question doesn't name a subject this tool has" if tier == "ask"
                          else "the question asks for NAEP data this tool does not have"},
            "message": miss["why"], "explain": miss.get("explain"), "nde": C.NDE_URL,
            "offers": miss.get("offers") or [],
            "suggestions": [] if miss.get("offers") else [
                "How did 8th graders do in math nationally since 2019?",
                "What share of 4th graders reach NAEP Proficient in reading?",
                "How did Texas compare with the nation in 8th grade math?"],
            "trace": {"engine": engine, "fallback": False, "questions": len(answers or {}), "decide_ms": 0, "fetch_ms": 0,
                      "total_ms": round((time.perf_counter() - t_start) * 1000), "grounding": g,
                      "rules": [f"not covered ({miss.get('kind')}): {miss['why']}"], "answers": answers or {}, "supports": {}}}


_ORD = {4: "4th", 8: "8th", 12: "12th"}


def _s_lab(subject):
    lab = C.SUBJECTS[subject]["label"]
    return lab if lab.startswith("U.S.") else lab[0].lower() + lab[1:]


def _offer(subject, grade, places=(), since=None, label=None):
    """A question this tool can answer, with its settings pinned so it opens exactly that data."""
    avail = C.SUBJECTS[subject]["years"][grade]
    since = since if since in avail else avail[0]
    where = " and ".join(("the " if p == "DC" else "") + C.JURIS[p] for p in places)
    district = any(p in C.DISTRICTS for p in places)  # districts joined NAEP in different years: their trend starts then
    when = "" if district else f" since {since}"
    text = (f"How has {where} done in {_ORD[grade]} grade {_s_lab(subject)}{when}?" if where else
            f"How have {_ORD[grade]} graders done in {_s_lab(subject)} nationally{when}?")
    ov = {"subject": subject, "grade": grade, "places": list(places)}
    if not district:
        ov["from"] = since
    return {"label": label or text, "prompt": text, "overrides": ov}


def _state_places(places):
    return [p for p in places if p in C.STATES or p in C.DISTRICTS]


# a related subject this tool has, for an assessment it doesn't fetch (offered as "related", never as the same thing)
_RELATED_SUBJECT = {"the writing assessment": "reading", "the geography assessment": "history",
                    "the economics assessment": "civics", "Technology and Engineering Literacy (TEL)": "science"}
_AGE_GRADE = [(re.compile(r"\b9[- ]?(year|yr)s?[- ]?olds?\b|\bage 9\b", re.I), 4),
              (re.compile(r"\b13[- ]?(year|yr)s?[- ]?olds?\b|\bage 13\b", re.I), 8),
              (re.compile(r"\b17[- ]?(year|yr)s?[- ]?olds?\b|\bage 17\b", re.I), 12)]


def _crossed_groups(prompt):
    """Group variables named together for the same students ("Hispanic girls", "black boys on free lunch"), not a list of
    separate groups ("low-income and English learner students")."""
    text = prompt.lower()
    hits = []
    for v, codes in C.GROUP_WORDS.items():
        for ws in codes.values():
            for w in ws:
                if w == "city":
                    continue
                for m in re.finditer(r"\b" + re.escape(w) + r"\b", text):
                    hits.append((m.start(), m.end(), v))
    hits.sort()
    out = []
    for (s1, e1, v1), (s2, e2, v2) in zip(hits, hits[1:]):
        between = text[e1:s2]
        if v1 != v2 and len(between.split()) <= 3 and not re.search(r"\b(and|or|vs\.?|versus|compared|than)\b|,", between):
            out += [v for v in (v1, v2) if v not in out]
    return out


def _blocked_subject(block, g):
    """An assessment this tool doesn't fetch (found before the model runs): related questions, if any."""
    offers = []
    for label in block:
        rel = _RELATED_SUBJECT.get(label)
        if rel:
            grades = sorted(C.SUBJECTS[rel]["years"])
            gr = min(grades, key=lambda x: abs(x - (g["grades"][0] if g["grades"] else 8)))
            o = _offer(rel, gr, _state_places(g["places"]) if gr in C.SUBJECTS[rel]["state_grades"] else ())
            o["label"] = f"A related subject this tool has: {o['prompt']}"
            offers.append(o)
    what = " and ".join(block)
    return {"kind": "subject", "tier": "none", "offers": offers,
            "why": f"NAEP reports {what}, but this tool doesn't fetch that data, so it won't answer with other data."}


def _which_subject(g, extra):
    """No subject this tool has was named (or the model wasn't sure which): ask, offering each subject for the grade,
    place and years the question did name, instead of guessing mathematics."""
    offers = []
    for subj, s in C.SUBJECTS.items():
        grades = sorted(s["years"])
        gr = g["grades"][0] if g["grades"] and g["grades"][0] in grades else (8 if 8 in grades else grades[0])
        places = _state_places(g["places"]) if gr in s["state_grades"] else ()
        avail = s["years"][gr]
        since = next((y for y in g["years"] if y in avail), None)
        o = _offer(subj, gr, places, since=since)
        o["label"] = f"{s['label'][0].upper() + s['label'][1:]}: {o['prompt']}"
        dropped = [p for p in _state_places(g["places"]) if p not in places]
        if dropped:  # say it, rather than quietly showing the nation
            o["label"] += f" (no {' or '.join(C.JURIS[p] for p in dropped)} results for {_s_lab(subj)} here)"
        offers.append(o)
    lead = ("The question names no subject, so this shows mathematics." if extra["subject_default"] == "none" else
            "The subject wasn't clear, so this shows mathematics.")
    return {"kind": "subject", "offers": [o for o in offers if o["overrides"]["subject"] != "math"],
            "why": lead, "else": "Something other than these five subjects? Try the NAEP Data Explorer.", "nde": C.NDE_URL}


def _nearest(q, extra, g, prompt, cov_note, about_test, feats=None):
    """What the question names that this data doesn't have, and the nearest data the catalog does have.
    Returns {kind, tier, why, explain, offers} or None. Offers come from the catalog only, so each one opens real data."""
    s, subj, grade = C.SUBJECTS[q["subject"]], q["subject"], q["grade"]
    lab, avail = _s_lab(subj), s["years"][grade]
    places = _state_places(g["places"])
    st_ok = lambda gr: gr in s["state_grades"]
    unk = g.get("unknown_places") or []
    if unk and not g["places"]:  # only places NAEP doesn't report (with a covered place too, the answer gets a note)
        kinds = {u["kind"] for u in unk}
        names = " and ".join(u["name"] for u in unk if u["kind"] not in ("school", "student"))
        districts = f"the nation, the states and {len(C.DISTRICTS)} big-city districts"
        if "student" in kinds:
            why = "NAEP doesn't give scores to individual students."
            explain = ("Each student takes only part of the test, so NAEP reports results for groups of students: "
                       f"{districts}.")
        elif "school" in kinds:
            why = "NAEP doesn't report results for single schools."
            explain = f"It tests a sample of students in each state and reports {districts}."
        elif kinds <= {"region"}:
            why, explain = f"This tool doesn't have results by region, such as the {names}. It has {districts}.", None
        elif kinds <= {"territory", "region"}:
            why, explain = f"This tool doesn't have results for {names}. It has {districts}.", None
        else:
            why, explain = f"NAEP doesn't report results for {names}. It reports {districts}.", None
        states = list(dict.fromkeys(u["state"] for u in unk if u.get("state")))
        offers = [_offer(subj, grade, [st], label=f"{C.STATES[st]}, the state it is in: "
                                                  f"{_offer(subj, grade, [st])['prompt']}") for st in states if st_ok(grade)]
        offers.append(_offer(subj, grade))
        return {"kind": "place", "tier": "near", "why": why, "explain": explain, "offers": offers}
    if extra.get("grade_swapped"):
        have = " and ".join(str(x) for x in sorted(s["years"]))
        return {"kind": "grade", "tier": "near",
                "why": f"This tool has {lab} for grade {have} only, not grade {extra['grade_swapped']}.",
                "offers": [_offer(subj, gr, places if st_ok(gr) else ()) for gr in sorted(s["years"])]}
    if extra.get("places_dropped"):
        names = " or ".join(C.JURIS.get(j, j) for j in extra["places_dropped"])
        offers = [_offer(subj, grade)]
        offers += [_offer(subj, gr, extra["places_dropped"]) for gr in s["state_grades"]]
        return {"kind": "state_level", "tier": "near",
                "why": f"This tool has no state or district results for grade {grade} {lab}, so it can't show {names}.",
                "offers": offers}
    before = [y for y in extra.get("years_missing", []) if y < avail[0]]
    asked_ok = [y for y in g["years"] if y in avail]
    if before and not about_test and not asked_ok:  # some asked years exist: answer them, with a note on the rest
        explain = ("Science's 2009 framework began a new trend, so earlier science results can't be compared with these."
                   if subj == "science" else None)
        return {"kind": "year", "tier": "near", "explain": explain,
                "why": f"This tool has grade {grade} {lab} from {avail[0]} to {avail[-1]}, so it can't show "
                       f"{' or '.join(map(str, before))}.",
                "offers": [_offer(subj, grade, places if st_ok(grade) else ())]}
    ltt = [x for x in cov_note if x in C.NOT_COVERED["ltt"].values()]
    ages = [gr for rx, gr in _AGE_GRADE if rx.search(prompt)]
    school = [x for x in cov_note if x in C.NOT_COVERED["school_type"].values()]
    other = [x for x in cov_note if any(x in C.NOT_COVERED[k].values() for k in ("variable", "survey", "items"))]
    if (ltt or ages) and not about_test:
        grades = [gr for gr in ages if gr in s["years"]] or [gr for gr in (4, 8) if gr in s["years"]] \
            or sorted(s["years"])
        return {"kind": "ltt", "tier": "near", "explain": C.SUPPORTS["lt_vs_main"]["text"],
                "why": "This tool shows main NAEP, which tests grades 4, 8 and 12, and doesn't fetch long-term trend results.",
                "offers": [_offer(subj, gr, label=f"Main NAEP, the closest this tool has: "
                                                  f"{_offer(subj, gr)['prompt']}") for gr in grades]}
    f_read = (feats or {}).get("f:reading", {})
    asks_why = bool(f_read) and max(f_read, key=f_read.get) == "beyond"
    if other and not about_test and not asks_why:  # a variable, survey answer or item NAEP publishes: overall results are closest
        what = " and ".join(dict.fromkeys(other))
        o = _offer(subj, grade, places if st_ok(grade) else ())
        o["label"] = f"Overall results: {o['prompt']}"
        return {"kind": "variable", "tier": "near", "offers": [o],
                "why": f"NAEP publishes {what}, but this tool doesn't fetch them. It has overall results and six student groups."}
    crossed = _crossed_groups(prompt)
    if len(crossed) >= 2:  # students in two groups at once (Hispanic girls): NAEP's crossed tables aren't fetched
        labels = [C.GROUPS[v]["label"].lower() for v in crossed]
        offers = []
        for v in crossed:
            o = _offer(subj, grade, places[:1] if st_ok(grade) else ())
            o["overrides"]["group"] = v
            o["label"] = o["prompt"] = o["prompt"].replace("?", f", by {C.GROUPS[v]['label'].lower()}?")
            offers.append(o)
        return {"kind": "crossed", "tier": "near", "offers": offers,
                "why": f"This tool shows one student group at a time, so it can't show students by {' and '.join(labels)} at once."}
    future = [y for y in extra.get("years_missing", []) if y > avail[-1]]
    if future and not asks_why:  # results asked for, not a prediction
        return {"kind": "year", "tier": "near",
                "why": f"This tool has grade {grade} {lab} through {avail[-1]}; {' and '.join(map(str, future))} results aren't in it.",
                "offers": [_offer(subj, grade, places if st_ok(grade) else (), since=avail[-2])]}
    if school and not about_test and not asks_why:
        return {"kind": "school_type", "tier": "near",
                "why": f"NAEP reports {' and '.join(school)}, but this tool doesn't fetch them. It has public school results.",
                "offers": [_offer(subj, grade, places if st_ok(grade) else (),
                                  label=f"Public schools: {_offer(subj, grade, places if st_ok(grade) else ())['prompt']}")]}
    return None


# "What does the question take for granted?" is asked of d1-2B on its own, as a pick-several choice: questions often
# take two things for granted at once, which a single choice splits. On both halves of the labeled questions it caught
# more misconceptions with about a fifth fewer false readings than d1-omni-600M (eval/results/assumes_d1-2b.json).
# Asked alone, its answer doesn't depend on the other questions (d1-2B's answers shift with them in one request).
# Decider Flash v1.3 (Apache-2.0, read question by question) then did better still: at p >= 0.5 it caught 29/36 and 37/42
# with 105 and 111 false readings on the two halves, against d1-2B's 23/36, 25/42 and 117, 119
# (eval/results/assumes_decider.json). ASSUMES_ENGINE=d1-2b restores the pick-several read on d1-2B.
ASSUMES_ENGINE = os.environ.get("ASSUMES_ENGINE", "") or None  # one decision model by default; "d1-2b" or "decider" add a second
ASSUMES_BAR = 0.5


def _assumes_multi(prompt):
    ask, opts = DS.FEATURES["f:assumes"]
    multi = ASSUMES_ENGINE == "d1-2b"
    q = {"f:assumes": {**D.choice(ask, {k: v for k, v in opts.items() if k != "none"}), "multiple": True} if multi
         else D.choice(ask, opts)}
    try:
        a, m = D.system_one(prompt, q, ASSUMES_ENGINE)
    except Exception:  # noqa: BLE001 - the main read stands in
        return None
    if m.get("fallback") or "f:assumes" not in a:
        return None
    if multi:
        return a["f:assumes"]
    # one choice: every option at or above the bar counts (questions often take two things for granted)
    raw = a["f:assumes"].get("probabilities") or {}
    chosen = [o for o, v in raw.items() if o != "none" and v >= ASSUMES_BAR]
    sel = {o: (1.0 if o in chosen else 0.0) for o in raw if o != "none"}
    sel["none"] = 0.0 if chosen else 1.0
    return {"type": "choice", "multiple": True, "value": chosen, "p": max(raw.values(), default=0), "probabilities": sel,
            "raw": raw, "engine": ASSUMES_ENGINE}


def compose(prompt, force_tiles=(), engine=None, overrides=None, history=None, session=None, arm=None):
    engine = engine or DEFAULT_ENGINE
    t_start = time.perf_counter()
    rules = []
    g = ground(prompt)
    # the guard runs on the parsed words alone, before the model: no wait for a question it can't answer
    block, cov_note = _coverage(prompt, g)
    rel_p = _relevance_p(prompt) if block else None
    if block and (rel_p is None or rel_p >= 0.5):  # the guard: say what isn't covered instead of answering with other data
        return _bounce(prompt, engine, g, t_start, _blocked_subject(block, g))
    DS.ROWS = _rows_ready()
    questions = live_questions(g, engine)
    # while the model thinks, fetch the NAEP data a keyword reading of the question points to (it usually
    # agrees on subject, grade and place), so the real fetch afterwards mostly hits the cache
    pre = _PREFETCH.submit(_prefetch, prompt, g, questions)
    assumes_job = _PREFETCH.submit(_assumes_multi, prompt) if ASSUMES_ENGINE else None
    rows_job = None
    rows_engine = ROWS_MODEL or engine
    if DS.ROWS and (rows_engine != engine or rows_engine in PACKS):  # the rows go alone, in their fixed order,
        rows_q = DS.questions(rows_engine)                            # so their thresholds hold
        questions = {k: v for k, v in questions.items() if k not in rows_q}
        rows_job = _ROWS_POOL.submit(D.system_one, prompt, rows_q, rows_engine)
    a1, m1 = D.system_one(prompt, questions, engine)
    if rows_job:
        ra, rm = rows_job.result()
        a1 = {**a1, **ra}
        m1 = {**m1, "fallback": m1.get("fallback") or rm.get("fallback"),   # model time = the slower of the two
              "ms": max(m1.get("ms") or 0, rm.get("ms") or 0), "rows_engine_id": rm.get("engine_id")}
    a1 = with_defaults(a1)
    if assumes_job:  # what the question takes for granted, read by d1-2B as a pick-several choice (falls back to the main read)
        multi = assumes_job.result()
        if multi:
            a1["f:assumes"] = multi
    if not m1.get("cached"):
        try:
            pre.result(timeout=8)
        except Exception:  # noqa: BLE001 - prefetch is best effort
            pass
    rel = relevance(prompt, g, a1, history)
    if not rel["ok"]:
        return {"prompt": prompt, "engine": engine, "offtopic": True, "relevance": rel,
                "message": "This tool answers questions about NAEP, the Nation's Report Card: how U.S. students do in reading, math "
                           "and other subjects, by state, district, grade and student group. Your question doesn't look like one of those.",
                "suggestions": ["How did Texas 8th graders do in math compared to California since 2019?",
                                "What share of 4th graders in Mississippi are Proficient in reading?",
                                "What does NAEP Proficient mean?"],
                "trace": {"engine": m1["engine"], "engine_id": m1.get("engine_id"), "fallback": m1["fallback"], "questions": len(a1), "decide_ms": m1["ms"], "fetch_ms": 0,
                          "total_ms": round((time.perf_counter() - t_start) * 1000), "grounding": g,
                          "rules": [f"relevance: {rel['why']}"], "answers": {k: _brief(v) for k, v in a1.items()}, "supports": {}}}
    lit = literacy(prompt, a1, g, overrides)
    arm = arm if arm in ARMS else _arm(session)
    feats = DS.features(a1, engine)  # the model's reading of the question, one forced choice per feature
    if DS.ROWS and history and (_FOLLOWS.search(prompt) or (_FOLLOWS_THE.search(prompt) and not (g["places"] or g["grades"] or g["subject_words"]))):  # the rows fix f:followup to "new"; read it from the words
        feats["f:followup"] = {"followup": 1.0}
    dyns = DS.dynamics(feats, facts={"n_places": len(g["places"])})
    # how tools are shown reads the three settings the rows fix (unit, reading, known) from the wording instead
    # (learner.restored); which tools appear keeps the rows' readings (dyns above)
    feats_how = LR.restored(feats, prompt, lit) if DS.ROWS and LR.ON else feats
    # A misreading the literacy read flags (wording cues + the small flag classifier) and the question doesn't doubt also
    # counts as taken for granted. The rows read stance well but miss many claim types (percent change, state tests,
    # Proficient as grade level). On the fresh blind set: pairs 11/29 -> 21/29 (10 gained, 0 lost, p = 0.002), invited
    # tools shown 36 -> 39 of 51, uninvited unchanged (eval/results/fresh_eval.txt). TAKEN_GATE=rows turns it off.
    if DS.ROWS and os.environ.get("TAKEN_GATE", "flags") == "flags":
        feats_how = dict(feats_how)
        # a misreading the question explicitly doubts ("Does that mean 70% can't read at grade level?") withdraws the
        # rows' taken-for-granted reading for its pattern
        for m in lit.get("doubted") or []:
            d = DS.FLAG_GAP.get(m["id"])
            if d in dyns:
                kept = [r for r in dyns[d] if not r.startswith("assumes=")]
                if kept:
                    dyns[d] = kept
                else:
                    del dyns[d]
            fv = DS.FLAG_READING.get(m["id"])
            if fv and fv[1] in (feats_how.get(fv[0]) or {}):
                feats_how[fv[0]] = {k: v for k, v in feats_how[fv[0]].items() if k != fv[1]} or {"none" if fv[0] == "f:assumes" else "no": 1.0}
        # A question that checks a claim ("Was that because Black students improved or white students dropped?",
        # "Is it fair to say...?") withdraws the rows' taken-for-granted readings for every pattern, not only for
        # the misreadings the wording flags: it states the fact in order to question it. DOUBT_ALL=off restores the
        # narrower rule above.
        if lit.get("doubt_cue") and os.environ.get("DOUBT_ALL", "on") == "on":
            for d in list(dyns):
                kept = [r for r in dyns[d] if not r.startswith(("assumes=", "everyone="))]
                if kept:
                    dyns[d] = kept
                else:
                    del dyns[d]
            feats_how["f:assumes"] = {"none": 1.0}
            feats_how["f:everyone"] = {"no": 1.0}
        for m in lit["misconceptions"]:
            d = DS.FLAG_GAP.get(m["id"])
            if d and not any(r.startswith("assumes=") for r in dyns.get(d, [])):
                dyns.setdefault(d, []).append(f"assumes={m['id']} (wording)")
            fv = DS.FLAG_READING.get(m["id"])
            if fv:
                feats_how[fv[0]] = {**{k: v for k, v in (feats_how.get(fv[0]) or {}).items() if k not in ("none", "no")}, fv[1]: 1.0}
    design = DS.settings(feats_how, {})
    history = [h for h in (history or []) if isinstance(h, dict)]
    # a follow-up ("what about reading?", "and grade 4?") keeps the place, grade and subject the person was
    # looking at unless it names new ones (conversational context: Tory & Setlur 2019)
    if arm == "new" and history and design["followup"] and history[-1].get("settings"):
        last, ov = history[-1]["settings"], dict(overrides or {})
        if not g["places"] and not g["nation"] and last.get("places"):
            ov.setdefault("places", last["places"]); ov.setdefault("with_nation", last.get("with_nation", True))
        if not g["grades"] and last.get("grade"):
            ov.setdefault("grade", last["grade"])
        if not g["subject_words"] and last.get("subject"):
            ov.setdefault("subject", last["subject"])
        if ov != (overrides or {}):
            overrides = ov
            rules.append("follow-up: kept the place, grade or subject from the previous question")
    if arm == "new":
        _smooth_support(lit, history, overrides)
    q, extra = resolve(prompt, g, a1, rules, overrides)
    f_int = feats.get("f:intent", {})
    about_test = bool(f_int) and max(f_int, key=f_int.get) == "test"
    miss = _nearest(q, extra, g, prompt, cov_note, about_test, feats)
    # no subject named: answer with mathematics, and a bar above the tools offers the others (and says when it may be
    # data this tool doesn't have); a stop here kept half of all questions from their tools
    subject_bar = (_which_subject(g, extra) if extra.get("subject_default") and not about_test
                   and not (overrides or {}).get("subject") else None)
    if miss:  # the question names data this tool doesn't have: say so and offer the nearest real data, never substitute
        return _bounce(prompt, engine, g, t_start, miss, {k: _brief(v) for k, v in a1.items()})
    q["prompt"] = prompt
    q["support"] = lit["support"]
    q["misconceptions"] = [m["id"] for m in lit["misconceptions"]]
    q["expertise"] = {"guided": 0, "standard": 1, "advanced": 2}[lit["support"]]
    q["lit"], q["lit_level"], q["vis"] = lit, lit["level_index"], lit["vis"]
    q["history"] = history
    q["arm"] = arm
    if LR.ON:  # how tools are shown for this person (server/learner.py); which tools appear doesn't read it
        q["learner"] = LR.profile(prompt, lit, history, overrides)
    q["civic"] = {c["id"] for c in lit["civic"]}
    if arm == "new":  # civic facets and worry questions from Von's features, not keywords
        q["civic"] = DS.civic(feats)
        lit["civic"] = [{"id": c, "label": C.CIVIC_FACETS[c][0], "group": C.CIVIC_FACETS[c][1]} for c in sorted(q["civic"])]
        q["worries"] = DS.worries(feats_how)
    if g["unsupported_places"]:
        rules.append(f"places: {', '.join(g['unsupported_places'])} is not a NAEP district; ignored")
    share, unknown = TC.unknown_share(prompt) if os.environ.get("TYPO_CHECK", "on") == "on" else (0.0, [])
    q["typo_heavy"] = share >= TC.TYPO_SHARE
    if q["typo_heavy"]:
        rules.append(f"typo check: {share:.0%} of words not recognized ({', '.join(unknown[:5])}); tools offered, not shown")
    scores = tile_scores(q, a1, rules)
    # Von reads the question's features; the design table (server/design.py) turns them into the tools for every
    # dynamic the question calls for, strongest first as the main chart. Code only checks a tool can be drawn.
    # a follow-up keeps the dynamics of the question it continues (centering: Hoque et al. 2018). The learner-evidence
    # ("uses") questions no longer call tools: on d1 they fired on quiet questions as often as on invited ones at every
    # threshold (0.5-0.9), and were the main source of uninvited tools; they still deepen tools as learner evidence.
    if design["followup"] and history:
        for t in history[-1].get("tiles") or []:
            d = {v: k for k, v in DS.TOOL.items()}.get(str(t).split(":")[0])
            if d:
                dyns.setdefault(d, []).append("kept from the previous question")
    q["features"] = {k[2:]: sorted(DS.active(feats, k)) for k in DS.FEATURES}
    q["dyn_strength"] = {d: round(DS.strength(feats, d), 3) for d in DS.TABLE}
    if arm == "new":
        drawn = {d: why for d, why in dyns.items() if DS.TOOL[d] in scores and _eligible(DS.TOOL[d], q)[0]}
        for d in dyns:
            if d not in drawn:  # the record of a decision says why a called tool is missing (server/explain.py)
                rules.append(f"design table: {DS.TOOL[d]} not drawn ({_eligible(DS.TOOL[d], q)[1] if DS.TOOL[d] in scores else 'no such tool here'})")
        # Show only what the question invites or asks for; offer the rest (docs/research/how-many-tools.md): extra
        # material lowers learning (Mayer's coherence principle), and learners rarely open help they didn't ask for
        # (Aleven 2003), so a tool for a misconception the question takes for granted is always shown. At most two
        # dynamic tools are shown; the trend and achievement levels are a score report's standard views.
        shown_extra = 0
        for d, why in sorted(drawn.items(), key=lambda x: (-DS.REASON_RANK[DS.reason(x[1])], -q["dyn_strength"][x[0]])):
            tool = DS.TOOL[d]
            kind = DS.reason(why)
            # up to two tools the question invites or asks for; "related" readings are offered. (A cap of one for
            # "requested" hid 13 misconception tools that d1 hadn't read as invited: 102 -> 89 of 114 shown.)
            # many unrecognized words: the readings are less reliable, so their tools are offered, not shown (textcheck.py)
            show = tool in DS.STANDARD_VIEWS or (kind in ("invited", "requested") and shown_extra < DS.MAX_SHOWN and not q.get("typo_heavy"))
            if show:
                scores[tool]["p"] = max(scores[tool]["p"], 0.85 + 0.1 * q["dyn_strength"][d])
                scores[tool]["rules"].append(f"question features ({kind}): {', '.join(why)}")
                shown_extra += tool not in DS.STANDARD_VIEWS
                q.setdefault("dyn_tool", tool)
                q.setdefault("dyn_tools", []).append(tool)
            else:
                scores[tool]["p"] = max(min(scores[tool]["p"], ENABLE - 0.05), OFFER + 0.15)
                scores[tool]["rules"].append(f"offered, not shown ({kind}): {', '.join(why)}")
        # the question names a version's subject outright ("is that a fair comparison?", "how many students are
        # tested?"): its tool opens on that version if the model also scores it high enough, else it is offered (an
        # "Add a view" chip). Words alone don't open it: on the blind sets, that added uninvited tools to plain
        # questions about NAEP's methods
        for tool, pat, why in (("who", _FAIR, "asks whether the places test comparable students"),
                               ("simulate", _SAMPLE, "asks about samples or the margin of error")):
            if tool in scores and _eligible(tool, q)[0] and pat.search(q.get("prompt", "")) and not q.get("typo_heavy") \
                    and _rule_preset(tool, q):
                scores[tool]["p"] = max(scores[tool]["p"], OFFER + 0.15)
                scores[tool]["rules"].append(f"question words: {why}")
        if design.get("band_on"):
            q["band_on"] = True
        if design.get("rank_preset") and "uncertainty" in scores:
            q.setdefault("force_preset", {})["uncertainty"] = "ranks"
        if design.get("split") and q["group"] == "TOTAL":
            q["suggest_split"] = True
    q.setdefault("force_preset", {})
    for t in force_tiles:
        t, _, preset = str(t).partition(":")
        if preset and t in C.TILES and preset in C.TILES[t]["presets"]:
            q["force_preset"][t] = preset
        if t in scores and _eligible(t, q)[0]:
            scores[t]["p"] = max(scores[t]["p"], 1.0)
            scores[t]["rules"].append("added by you")

    t0 = time.perf_counter()
    d, illustrative = fetch(q, scores)
    fetch_ms = round((time.perf_counter() - t0) * 1000)

    # a district's trend starts when it joined NAEP
    extra["district_joined_late"] = False
    if q["focus"] in C.DISTRICTS:
        have = sorted(r["year"] for r in d["total"] if r["juris"] == q["focus"] and r["value"] is not None)
        if have and have[0] > q["years"][0]:
            q["years"] = [y for y in q["years"] if y >= have[0]]
            q["ref"] = max(q["ref"], have[0])
            extra["district_joined_late"] = True
            rules.append(f"years: {C.JURIS[q['focus']]} joined NAEP in {have[0]}; trend starts there")
    extra["has_districts"] = any(j in C.DISTRICTS for j in q["juris"])
    extra["single_district"] = q["focus"] in C.DISTRICTS
    for m in lit["misconceptions"]:
        extra[f"mis_{m['id']}"] = True
    facts = facts_for(q, d, extra)
    a2 = eligible_answers(a1, facts)

    # supports: model relevance, plus forced ones that guard against misreading
    sup = {}
    for sid in C.SUPPORTS:
        k = f"support:{sid}"
        if k not in a2:
            continue
        p, why = a2[k]["value"], []
        if sid == "suppression" and facts["has_suppressed"]:
            p, why = max(p, 0.9), ["values are missing"]
        if q["intent"] == "definition" and a2.get("concept", {}).get("value") == sid:
            p, why = max(p, 0.95), ["the concept the question asks about"]
        if sid in ("grade12_national", "national_only"):
            p, why = 1.0, ["the question asked for a state"]
        if sid == "significance" and facts["_sig"] == "ns":
            p, why = max(p, 0.6), ["the change is not statistically significant"]
        if sid == "district_joined" and facts.get("district_joined_late"):
            p, why = max(p, 0.9), ["this district's trend starts later"]
        for m in lit["misconceptions"]:
            if m["support"] == sid:
                p, why = 1.0, [f"the question {m['label'][0].lower() + m['label'][1:]}"]
        sup[sid] = {"p": round(p, 3), "rules": why}
    shown = [t for t, s in scores.items() if s["p"] >= ENABLE]
    fl = F.build(q, d, shown)
    facts["_fl"] = fl
    guard = [f"This tool doesn't fetch {x}, so it is left out." for x in cov_note]
    # what the question asked for that this data doesn't have: said, never silently swapped (data facts from resolve)
    s_lab = C.SUBJECTS[q["subject"]]["label"]
    s_lab = s_lab[0].lower() + s_lab[1:] if not s_lab.startswith("U.S.") else s_lab
    avail_y = C.SUBJECTS[q["subject"]]["years"][q["grade"]]
    between = [y for y in extra.get("years_missing", []) if avail_y[0] <= y <= avail_y[-1]]
    before = [y for y in extra.get("years_missing", []) if y < avail_y[0]]
    if before:  # the question is about the test itself, or other asked years are shown
        guard.append(f"This tool has grade {q['grade']} {s_lab} from {avail_y[0]} to {avail_y[-1]}; "
                     f"{' and '.join(map(str, before))} {'is' if len(before) == 1 else 'are'} not shown.")
    if between:
        guard.append(f"Main NAEP didn't test grade {q['grade']} {s_lab} in {' or '.join(map(str, between))}; "
                     f"the nearest years tested are shown.")
    if g.get("unsupported_places"):
        guard.append(f"NAEP doesn't report results for {' or '.join(g['unsupported_places'])}, so "
                     f"{'it is' if len(g['unsupported_places']) == 1 else 'they are'} left out.")
    one = {u["kind"] for u in g.get("unknown_places") or []} & {"school", "student"}
    if one:
        guard.append(f"NAEP doesn't report results for {'single schools' if 'school' in one else 'individual students'}; "
                     f"this shows {C.JURIS.get(q['focus'], q['focus'])}, from a sample of its students.")
    if q["group"] != "TOTAL":
        latest_g = {r["group"]: r for r in d.get("groups", []) if r["juris"] == q["focus"] and r["year"] == q["latest"]}
        words = C.GROUP_WORDS.get(q["group"], {})
        place_ = {"NP": "the nation's public schools", "NT": "the nation", "DC": "the District of Columbia"}.get(
            q["focus"], C.JURIS.get(q["focus"], q["focus"]))
        none_that_year = not any(r.get("value") is not None for r in latest_g.values())
        if none_that_year:  # the whole breakdown is missing that year: not a ‡ for one group
            guard.append(f"NAEP's data service has no {C.GROUPS[q['group']]['label'].lower()} results for {place_} in {q['latest']}, "
                         f"so the breakdown stops at the last year it has.")
        for code in (q.get("named_groups") or []) if not none_that_year else []:
            r = latest_g.get(code)
            if r is None or r.get("value") is None:
                label = (r or {}).get("group_label") or (words.get(code) or [code])[0].title()
                guard.append(f"NAEP does not report a score for {label} students in {place_} in {q['latest']} (‡: reporting "
                             f"standards not met), so none is shown here.")
        named_places = [j for j in g["places"] if j in C.STATES or j in C.DISTRICTS]
        if len(named_places) >= 2 and len([j for j in q["juris"] if j in named_places]) < len(named_places):
            guard.append(f"Group results are shown for one place at a time: this shows {('the ' if q['focus'] == 'DC' else '') + C.JURIS.get(q['focus'], q['focus'])}. "
                         f"Ask again for {', '.join(C.JURIS.get(j, j) for j in named_places if j != q['focus'])}.")
    if DS._probs(a1.get("f:data")).get("survey", 0) >= 0.8:  # Von confident it wants questionnaire answers: a note only
        guard.append("If you're asking about answers from NAEP's questionnaires (such as days absent or homework), this tool shows "
                     f"test results only. Questionnaire results are in the NAEP Data Explorer: {C.NDE_URL}")
    if q.get("typo_heavy"):
        guard.append("Some words in the question weren't recognized, so the tools it may call for are offered below rather than opened.")
    q["guard"] = guard
    design["evidence"] = DS.evidence(fl)
    q["unc"] = design if arm == "new" else {}
    data_force, data_text = _data_supports(q, fl, shown) if arm == "new" else ({}, {})
    for sid, reason in data_force.items():
        sup[sid] = {"p": 1.0, "rules": [reason] + [r for r in sup.get(sid, {}).get("rules", []) if r != reason], "data": True}
    for sid, txt in data_text.items():
        if sid in sup:
            sup[sid]["text"] = txt
    if q["lit_level"] <= 1 and q["stat"] == "mean" and "scale_scores" in sup and sup["scale_scores"]["p"] < 0.7:
        sup["scale_scores"] = {"p": 0.7, "rules": ["a first data question: what a scale score means"]}
    if q["lit_level"] == 4 and q["vis"]["level"] in ("between", "beyond") and "significance" in sup and sup["significance"]["p"] < 0.65:
        sup["significance"] = {"p": 0.65, "rules": ["the question asks whether a difference is real"]}
    threshold = {"guided": 0.45, "standard": SUPPORT_ON, "advanced": 0.75}[q["support"]]
    # beginners get fewer cards, not more: each extra card competes with the chart for attention (Mayer, coherence)
    cap = {"guided": 3, "standard": 4, "advanced": 3}[q["support"]]
    # the data's own cards first, then the question's; at most two open by default, the rest folded
    must = sorted([s for s in sup if sup[s]["p"] >= 0.99], key=lambda s: not sup[s].get("data"))
    # a caution about the data itself, not a reading lesson, keeps the standard bar at every level: an expert comparing
    # states still needs to know the states test different students
    caution = {"state_comparisons"}
    chosen_supports = must + [s for s in sorted(sup, key=lambda s: -sup[s]["p"]) if s not in must
                              and sup[s]["p"] >= (min(threshold, SUPPORT_ON) if s in caution else threshold)]
    chosen_supports = chosen_supports[:max(cap, len(must))]
    if q["intent"] == "definition":
        scores["supports"]["p"] = max(scores["supports"]["p"], 0.9)

    enabled = [t for t, s in scores.items() if s["p"] >= ENABLE]
    order = _order(q, enabled, scores)
    if "achievement_levels" in chosen_supports and q["stat"] == "mean" and q["intent"] != "definition" and "levels" not in order:
        chosen_supports.remove("achievement_levels")
        sup["achievement_levels"]["rules"].append("dropped: question is about average scores")
    if arm == "new":
        _lead_and_fade(chosen_supports, sup, q, lit, history)
    data_attach = {"significance": ["trend", "keystat", "answer"], "rank_uncertainty": ["districts", "compare", "map"],
                   "group_gaps": ["compare", "gap", "trend"]}
    attach = {}
    for sid in chosen_supports:
        prefs = data_attach.get(sid, []) if sup[sid].get("data") else []
        # a card whose tool isn't shown goes on the answer rather than opening a tile of its own (a definition
        # question keeps its cards tile)
        target = next((t for t in prefs + C.SUPPORTS[sid]["attach"] if t in order and t != "supports"),
                      "supports" if q["intent"] == "definition" else "answer")
        attach.setdefault(target, []).append(sid)
    if "supports" in order and not attach.get("supports"):
        order.remove("supports")
    elif attach.get("supports") and "supports" not in order:
        order.insert(min(len(order), 3), "supports")

    civic_links = {"society_policy": ["infer"], "methodology": ["sampling", "inclusion"], "official": ["achieve", "scale"],
                   "ict": ["nde", "api"], "communication": ["statsig"], "dispositions": ["sampling", "state_about"], "context": ["gaps"]}
    boost = {lid for f in q["civic"] for lid in civic_links.get(f, [])}
    links = sorted([(lid, max(a2[f"link:{lid}"]["value"], 0.5 if lid in boost else 0)) for lid in C.METHODS_LINKS if f"link:{lid}" in a2],
                   key=lambda x: -x[1])
    links = [lid for lid, p in links if p >= 0.35][:5] or [links[0][0]] if links else []
    if "nde" not in links:
        links.append("nde")
    fboost = {"by_income", "by_race"} if "context" in q["civic"] else set()
    fups = sorted([(fid, max(a2[f"followup:{fid}"]["value"], 0.6 if fid in fboost else 0)) for fid in C.FOLLOWUPS if f"followup:{fid}" in a2],
                  key=lambda x: -x[1])
    fups = [(f, p) for f, p in fups if not _restates(_fill(C.FOLLOWUPS[f]["text"], q), prompt)
            and not (f == "why_change" and "causal" in q["misconceptions"])][:3]  # don't invite the cause the Level up tile questions

    explore, explore_debug = (_explore(q, a1, fl, order, history, fups) if arm == "new" else ([], None))
    q["explore"] = explore
    q["coverage"] = (explore_debug or {}).get("coverage")
    q["_shown"] = set(order)
    if explore and "followups" not in order:
        order.append("followups")
    tiles = []
    for tid in order:
        tiles.append(_tile(tid, q, d, facts, a1, scores, attach.get(tid, []), sup, links, a2, fups))
    if arm == "new" and not illustrative and os.environ.get("CHART_CHECKS", "on") != "off":  # never on made-up numbers
        # chart checks (server/checks.py): does each drawn tool's message survive a redraw within its margins
        # of error? A finding adds an orienting cue and alternative views; it never changes which tools appear
        # each view of a tool is checked, since a reader who switches to a view without uncertainty meets the mirage
        ok = lambda v: v.split(":")[0] in C.TILES and _eligible(v.split(":")[0], q)[0]  # noqa: E731
        for t in tiles:
            by_view = {v: CK.run({**t, "preset": v}, eligible=ok, shown=set(order)) for v in t.get("presets", {})} if t["type"] in CK.CHECKS else {}
            by_view = {v: f for v, f in by_view.items() if f}
            if by_view:
                t["checks"] = by_view
            fired = any(f["id"] in ("rank_redraw", "map_redraw") for f in by_view.get(t["preset"], []))
            # bars drawn from zero make near-tied places look identical and hide their margins; when the order
            # doesn't survive a redraw, the comparison opens on dots with margins (a version the person chose stays)
            if (fired and t["type"] == "compare" and t["preset"] in ("bars", "ranked") and "dots" in t.get("presets", {})
                    and not q.get("force_preset", {}).get("compare")):
                t["preset"] = "dots"
            # the redraw note (or the margins themselves) already say the ranking is uncertain, with this chart's own
            # numbers: the general ranking card stays folded instead of saying it a second time
            if fired:
                for c in t.get("supports", []):
                    if c["id"] == "rank_uncertainty":
                        c["lead"] = False
    if q.get("learner") and (q.get("unc") or {}).get("beyond") and not any(t.get("worry") == LR.LIMIT for t in tiles):
        # a "why" or "what will happen" question: the limit of what NAEP can say goes on its main chart (step 5)
        main = next((t for t in tiles if t["id"] in ("trend", "compare", "gap", "levels", "map") and not t.get("worry")), None)
        if main:
            main["worry"] = LR.LIMIT
    layout = _layout_slots(tiles, q) if arm == "new" else _layout(tiles, q, scores)
    # offered: tools a reading or the model thought possibly relevant, including ones the model scored high that the
    # question did not call for (before, those vanished: neither shown nor offered)
    available = [{"id": t, "title": C.TILES[t]["title"], "p": s["p"], "rules": s["rules"] + ([] if s["p"] < ENABLE else ["offered: the question did not call for it"])}
                 for t, s in scores.items() if s["p"] >= OFFER and t not in order and t != "supports"]
    s_ = C.SUBJECTS[q["subject"]]

    return {
        "prompt": prompt,
        "query": {
            "subject": C.SUBJECTS[q["subject"]]["label"], "grade": q["grade"], "statistic": C.STATS[q["stat"]]["label"],
            "group": C.GROUPS[q["group"]]["label"], "places": [C.JURIS.get(j, j) for j in q["juris"]],
            "years": [q["years"][0], q["latest"]], "intent": q["intent"], "support": q["support"],
        },
        "engine": engine,
        "supports_mode": arm,
        "literacy": lit,
        **({"learner": LR.summary(q["learner"], q["support"], lit.get("support_set_by"))} if q.get("learner") else {}),
        "settings": {"subject": q["subject"], "grade": q["grade"], "stat": q["stat"], "group": q["group"],
                     "places": [j for j in q["juris"] if j in C.STATES or j in C.DISTRICTS], "with_nation": q["with_nation"],
                     "from": q["years"][0], "latest": q["latest"], "support": q["support"]},
        "options": {
            "subject": {k: v["label"] for k, v in C.SUBJECTS.items()},
            "grade": {str(gr): f"Grade {gr}" for gr in sorted(s_["years"])},
            "stat": {k: v["label"] for k, v in C.STATS.items()},
            "group": {k: v["label"] for k, v in C.GROUPS.items()},
            "places": C.STATES if q["state_level"] else {},
            "districts": C.DISTRICTS if q["state_level"] else {},
            "support": C.SUPPORT_LEVELS,
            "from": s_["years"][q["grade"]][:-1],
        },
        "illustrative": illustrative,
        "subject_bar": subject_bar,
        "tiles": tiles,
        "layout": layout,
        "available": sorted(available, key=lambda x: -x["p"]),
        "trace": {
            "engine": m1["engine"], "engine_id": m1.get("engine_id"), "fallback": m1["fallback"], "questions": len(a1),
            "decide_ms": m1["ms"], "fetch_ms": fetch_ms,
            "total_ms": round((time.perf_counter() - t_start) * 1000),
            "grounding": g, "rules": rules,
            "answers": {k: _brief(v) for k, v in a1.items()},
            "supports": sup,
            "explore": explore_debug,
            "features": q.get("features"), "dynamics": dyns, "design": design,
            **({"learner": q["learner"]} if q.get("learner") else {}),
        },
    }


# --------------------------------------------------------------------------- supports the data calls for
# Cards are chosen first by what the result on screen invites (a change that isn't measurable, an ordering of
# places, missing values, a gap between groups), and written with that result's own numbers. Research on
# refutation texts and on communicating uncertainty: name the misreading, say why, give the right reading, and
# give a numeric range rather than a vague hedge (docs/research/synthesis.md).

def _pts(q, v):
    s = "less than 1" if abs(v) < 0.5 else f"{v:+.0f}".replace("-", "−")
    return f"{s} percentage point{'s' if s != 'less than 1' else ''}" if C.STATS[q["stat"]]["unit"] == "%" else f"{s} point{'s' if s != 'less than 1' else ''}"


def _data_supports(q, fl, shown):
    """({sid: reason it must show}, {sid: card text with this result's numbers}), read from the facts engine."""
    force, text = {}, {}
    by = {x["id"]: x for x in fl}
    stat = C.STATS[q["stat"]]

    ch = by.get("change")
    if ch and ch["sig"]:
        moved = f"{_fmt(ch['from'], q['stat'], True)} in {ch['from_year']} → {_fmt(ch['to'], q['stat'], True)} in {ch['year']} ({_pts(q, ch['diff'])})"
        rng = f" the real change could be anywhere from {_pts(q, ch['low'])} to {_pts(q, ch['high'])}" if ch["low"] is not None else ""
        if ch["sig"] == "ns":
            text["significance"] = (f"{moved}. Not a measurable change: allowing for sampling error,{rng or ' it could be noise'}. "
                                    "Don't read it as a rise or a fall.")
            force["significance"] = "the change shown is not statistically significant"
        else:
            text["significance"] = f"{moved}: a measurable change." + (f" Allowing for sampling error,{rng}." if rng else "")

    for rid in ("rank_places", "rank_districts"):
        rk = by.get(rid)
        if not rk or rk["view"] not in shown:
            continue
        name = F.place_name(rk["place"])
        name = name[0].upper() + name[1:]
        best, worst = rk["range"]
        where = "these places" if rid == "rank_places" else "the districts"
        if rk["tied"]:
            tied = [F.place_name(j) for j in rk["tied"][:4]] + (["others"] if len(rk["tied"]) > 4 else [])
            names = tied[0] if len(tied) == 1 else ", ".join(tied[:-1]) + " and " + tied[-1]
            rng = f"#{best}" if best == worst else f"anywhere from #{best} to #{worst}"
            lead = (f"{name} is not measurably different from {names}, so its rank among {where} could be {rng}. " if rid == "rank_places" else
                    f"{len(rk['tied'])} of the other {rk['of'] - 1} districts are not measurably different from {name}, so its rank could be {rng}. ")
        else:
            lead = f"{name} is measurably different from every other {'place' if rid == 'rank_places' else 'district'} shown, so its #{best} holds up. "
        text["rank_uncertainty"] = lead + ("Places" if rid == "rank_places" else "Districts") + " that NAEP's test can't tell apart are tied, not ranked."
        force["rank_uncertainty"] = f"the {'comparison' if rid == 'rank_places' else 'district view'} puts places in order"

    ms = by.get("missing")
    if ms:
        n = ms["n"]
        text["suppression"] = (f"{n} value{'s' if n != 1 else ''} {'don’t' if n != 1 else 'doesn’t'} meet reporting standards "
                               "(too few students tested) and show as ‡. Missing isn't zero or a drop.")
        force["suppression"] = "values are missing"

    gp = by.get("gap")
    if gp:
        lab = lambda s_: s_ if re.search(r"student|learner|eligible|disabilit", s_, re.I) else f"{s_} students"  # noqa: E731
        text["group_gaps"] = (f"In {gp['year']}, {lab(gp['a'])} averaged {_fmt(gp['a_value'], q['stat'])} and {lab(gp['b'])} "
                              f"{_fmt(gp['b_value'], q['stat'])}. Group averages describe groups, not individual students, and a gap "
                              "has many causes inside and outside school; the data don't show which.")
        force["group_gaps"] = "the view compares student groups"
    return force, text


# --------------------------------------------------------------------------- the session
# Phase 2: what a person has already seen and done in this session shapes the next bento. NAEP_HOLDOUT=15 keeps the
# earlier supports ("classic") for that share of sessions so the two can be compared (eval/session_outcomes.py). It
# is off by default: a random older layout surprised people at demos.

ARMS = ("new", "classic")
HOLDOUT = float(os.environ.get("NAEP_HOLDOUT", "0"))  # percent of sessions that keep the classic supports


def _arm(session):
    if not session:
        return "new"
    return "classic" if int(hashlib.sha1(str(session).encode()).hexdigest(), 16) % 100 < HOLDOUT else "new"


def _smooth_support(lit, history, overrides):
    """One question is thin evidence of a person's level: blend it with the session so far. A level the person
    chose stays until they change it."""
    ov = overrides or {}
    if ov.get("support") in C.SUPPORT_LEVELS:
        return
    chosen = next((h.get("support") for h in reversed(history) if h.get("support_by") == "you" and h.get("support") in C.SUPPORT_LEVELS), None)
    if chosen:
        lit["support"], lit["support_set_by"] = chosen, "you"
        lit["support_label"] = C.SUPPORT_LEVELS[chosen]
        return
    rank = {"guided": 0, "standard": 1, "advanced": 2}
    past = [rank[h["support"]] for h in history[-2:] if h.get("support") in rank]
    cur = rank[lit["support"]]
    # a terse follow-up shouldn't reset an experienced learner to the beginner level, but a learner whose questions
    # are getting more sophisticated should get deeper tools right away (eval/session_sim.py)
    mid = max(cur, sorted(past + [cur])[1]) if len(past) >= 2 else cur
    # two right guesses in a row about whether a change was real: one step less explanation
    guesses = [h.get("guess") for h in history if h.get("guess") is not None][-2:]
    if len(guesses) == 2 and all(guesses):
        mid = min(2, mid + 1)
    new = next(k for k, v in rank.items() if v == mid)
    if new != lit["support"]:
        lit["support"], lit["support_set_by"] = new, "session"
        lit["support_label"] = C.SUPPORT_LEVELS[new]


# a card is no longer needed once the person's own questions use its idea
_USES_IDEA = {
    "significance": lambda lit: bool(lit.get("uncertainty_cue") or lit.get("technical_terms")),
    "rank_uncertainty": lambda lit: bool(lit.get("uncertainty_cue")) or "ranking" in {d["id"] for d in lit.get("doubted", [])},
    "causation": lambda lit: "causal" in {d["id"] for d in lit.get("doubted", [])},
    "scale_scores": lambda lit: bool(lit.get("technical_terms")),
}


def _lead_and_fade(chosen, sup, q, lit, history):
    """Which cards open by default: at most two (one for advanced readers), one more if the person has been
    opening folded cards, and none that this session has already shown; a card already shown whose idea the
    person now uses is dropped (repeated, same-looking warnings get ignored: Anderson et al. 2016)."""
    recent = history[-3:]
    seen = {c for h in recent for c in (h.get("cards") or [])}
    opened_folded = sum(len(h.get("opened") or []) for h in recent)
    n_lead = (1 if q["support"] == "advanced" else LEAD_CARDS) + (1 if opened_folded >= 2 else 0)
    for sid in list(chosen):
        if sid in seen and _USES_IDEA.get(sid, lambda _: False)(lit) and not sup[sid].get("data"):
            chosen.remove(sid)
            sup[sid]["rules"].append("dropped: shown earlier and the question now uses the idea")
    i = 0
    for sid in chosen:
        sup[sid]["seen"] = sid in seen
        sup[sid]["lead"] = i < n_lead and sid not in seen
        i += sup[sid]["lead"]


# --------------------------------------------------------------------------- data moves inside each tool
# Each data tool carries a few one-tap moves that transform it or open the tool for a related dynamic (Erickson
# et al. 2019: novices rarely know these moves exist). How many show depends on the support level: fewer for
# newcomers, more for advanced readers (expertise reversal: Tetzlaff 2025). Order puts understanding moves first.


_TOOL_DYN = {"trend": "noise", "simulate": "noise", "keystat": "noise", "uncertainty": "ties", "districts": "ties", "map": "ties",
             "compare": "ties", "gap": "gap", "distribution": "spread", "levels": "levels", "who": "who"}


def _mastery(q, dyn):
    """How much evidence this session gives that the person reasons about this dynamic: questions that use or
    question it count 1 each, using its tool counts 0.5."""
    hist = q.get("history") or []
    if q.get("learner"):  # literal evidence: wording, cards opened and tool use (learner.profile)
        return q["learner"]["evidence"].get(dyn, 0.0)
    uses = sum(dyn in (h.get("uses") or []) for h in hist) + (dyn in ((q.get("lit") or {}).get("uses") or []))
    explored = sum(dyn in (h.get("explored") or []) for h in hist)
    return uses + 0.5 * explored


def _moves(tid, q, shown):
    places = [j for j in q["juris"] if j in C.STATES or j in C.DISTRICTS]
    ok = lambda t: t in C.TILES and _eligible(t.split(":")[0], q)[0] and t.split(":")[0] not in shown  # noqa: E731
    mean = q["stat"] == "mean"
    m = []
    if tid in ("trend", "keystat") and len(q["years"]) >= 2:
        m.append({"label": "Show each year's margin of error", "why": "Where each year's score could plausibly be, given sampling", "action": "toggle",
                  "toggle": "show_band", "tile": "trend"} if tid == "trend" else None)
        if ok("simulate"):
            m.append({"label": "Simulate new samples", "why": "Watch the estimate bounce from sample to sample", "action": "view", "tile": "simulate:sampling"})
    if tid == "compare" and len(q["juris"]) >= 3 and ok("uncertainty"):
        m.append({"label": "Show who's tied", "why": "How often each place lands at each rank", "action": "view", "tile": "uncertainty:ranks"})
    if tid in ("trend", "compare", "keystat") and mean and ok("distribution"):
        m.append({"label": "See the spread, not just the average", "why": "Low and high scorers can move differently", "action": "view", "tile": "distribution"})
    if tid in ("compare", "keystat") and len(q["years"]) >= 2 and ok("trend"):
        m.append({"label": "Show it over time", "why": "One year can be misleading", "action": "view", "tile": "trend"})
    if tid in ("trend", "compare") and q["group"] == "TOTAL":
        m.append({"label": "Split by student group", "why": "Who is behind the average", "action": "refine", "change": {"group": "SDRACE"}})
    if tid in ("trend", "compare", "keystat") and q["focus"] in C.STATES and not q.get("with_nation"):
        m.append({"label": "Add the nation", "why": "A reference line for comparison", "action": "refine", "change": {"places": places, "with_nation": True}})
    if tid in ("compare", "levels", "keystat"):
        m.append({"label": "Switch to percent Proficient", "why": "The share of students above a cut score", "action": "refine", "change": {"stat": "proficient"}}
                 if mean else {"label": "Switch to average score", "why": "Averages use every student's score", "action": "refine", "change": {"stat": "mean"}})
    if tid == "gap" and q["years"][0] > min(C.SUBJECTS[q["subject"]]["years"][q["grade"]]):
        first = min(C.SUBJECTS[q["subject"]]["years"][q["grade"]])
        m.append({"label": f"Start in {first}", "why": "See the gap's longer history", "action": "refine", "change": {"from": first}})
    # last, so the cap drops it before any move that opens another tool or changes the data
    if tid in ("trend", "keystat") and len(q["years"]) >= 2 and mean and q["ref"] != q["latest"]:
        m.append({"label": "How big is this change?", "why": "Set it against the spread of students and the levels", "action": "preset",
                  "tile": "keystat", "preset": "context"})
    m = [x for x in m if x]
    return m[:LR.MOVE_CAP[q["support"]]]


# --------------------------------------------------------------------------- explore next
DYNAMIC_GATE = 0.4     # Von's read of the question's dynamic must be at least this sure to force that tool
_DYN_TOOL = {"noise": "trend", "ties": "uncertainty", "gap": "gap", "spread": "distribution", "levels": "levels", "who": "who"}
_FUP_DIM = {"vs_nation": "place", "rank_states": "place", "rank_districts": "place", "vs_large_city": "place",
            "other_grade": "grade", "other_subject": "subject", "by_race": "group", "by_income": "group",
            "proficient": "measure", "what_prof": "measure"}


def _explore(q, a1, fl, order, history, fups):
    """2-3 optional invitations after the answer: Deepen (a dynamic actually present in this result), Broaden
    (a dimension the session hasn't explored) and Explain (an open "what might explain this?"). Returns
    (invitations, debug)."""
    by = {x["id"]: x for x in fl}
    place = F.place_name(q["focus"])
    subj, ref = C.SUBJECTS[q["subject"]]["label"].lower(), q["ref"]
    explored = {e for h in history for e in (h.get("explored") or [])}
    shown = set(order)

    def view(tid, preset=None):
        ok = tid in C.TILES and _eligible(tid, q)[0] and tid not in shown
        return f"{tid}:{preset}" if ok and preset else (tid if ok else None)

    # candidates: every dynamic whose tool can be drawn here and isn't already on screen; Von picks one
    deepen = {}
    ch = by.get("change")
    tile = view("simulate", "sampling") or view("uncertainty", "posterior")
    if tile and ch and ch["sig"]:
        unit = "percentage-point" if C.STATS[q["stat"]]["unit"] == "%" else "point"
        size = (f"{abs(ch['diff']):.0f}-{unit} {'drop' if ch['diff'] < 0 else 'rise'}" if abs(ch["diff"]) >= 0.5
                else "change of less than one point")
        deepen["noise"] = {"text": "Open Simulations" if tile.startswith("simulate") else "Open Uncertainty",
                           "why": ((f"Watch {place}'s score bounce across simulated samples: could a {size} since {ch['from_year']} be chance?"
                                    if tile.startswith("simulate") else
                                    f"See where {place}'s true score could plausibly be: could a {size} since {ch['from_year']} be chance?")
                                   if ch["sig"] == "ns" else f"See how sure the {size} since {ch['from_year']} is."),
                           "action": "view", "tile": tile}
    tile = view("uncertainty", "ranks")
    if tile:
        deepen["ties"] = {"text": "Open the rank-uncertainty tool",
                          "why": "See how often each place lands at each rank, and which are tied.", "action": "view", "tile": tile}
    tile = view("gap")
    if tile:
        deepen["gap"] = {"text": "Open the gap-over-time tool", "why": f"Follow the gap year by year since {ref}, with NAEP's tests.",
                         "action": "view", "tile": tile}
    tile = view("distribution")
    if tile:
        deepen["spread"] = {"text": "Open the score distribution",
                            "why": "See whether low and high scorers moved like the average.", "action": "view", "tile": tile}
    tile = view("levels")
    if tile:
        deepen["levels"] = {"text": "Open achievement levels",
                            "why": f"See the share of students in {place} at Basic, Proficient and Advanced.", "action": "view", "tile": tile}
    tile = view("who")
    if tile:
        deepen["who"] = {"text": "Open who was tested", "why": "Who is tested can change how places compare.",
                         "action": "view", "tile": tile}
    if q.get("suggest_split"):
        deepen["spread"] = {"text": "Split every tool by student group", "why": "Check whether every group moved like the average.",
                            "action": "refine", "change": {"group": "SDRACE"}}
    deepen = {k: v for k, v in deepen.items() if k not in explored}

    probs = q.get("dyn_strength") or {}
    elig = sorted(deepen, key=lambda k: -probs.get(k, 0))
    pick = elig[0] if elig else None
    debug = {"eligible": elig, "model": {k: round(probs.get(k, 0), 3) for k in elig}, "picked": pick, "picked_by": "model"}

    out = {}
    if pick:
        out["deepen"] = {"kind": "deepen", "dynamic": pick, **deepen[pick]}
    explored_dims = {e[4:] for e in explored if e.startswith("dim:")}
    places = [j for j in q["juris"] if j in C.STATES or j in C.DISTRICTS]
    other_grades = [gr for gr in C.SUBJECTS[q["subject"]]["years"] if gr != q["grade"]]
    others = [k for k in ("math", "reading") if k != q["subject"]]
    wider = {  # the same tools, transformed along one dimension (a data move), not a new question
        "other_grade": ("grade", f"Same tools for grade {other_grades[0]}" if other_grades else None, {"grade": other_grades[0]} if other_grades else None),
        "other_subject": ("subject", f"Same tools for {C.SUBJECTS[others[0]]['label'].lower()}" if others else None, {"subject": others[0]} if others else None),
        "by_race": ("group", "Split every tool by race/ethnicity", {"group": "SDRACE"}),
        "by_income": ("group", "Split every tool by family income", {"group": "SLUNCH3"}),
        "vs_nation": ("place", "Add the nation to every tool", {"places": places, "with_nation": True}),
        "proficient": ("measure", "Switch the tools to percent Proficient", {"stat": "proficient"}),
    }
    for fid, _p in fups:
        dim, label, change = wider.get(fid, (None, None, None))
        if dim and label and change and dim not in explored_dims:
            out["broaden"] = {"kind": "broaden", "dim": dim, "text": label, "action": "refine", "change": change,
                              "why": {"place": "Every chart gains a reference line.", "grade": "Every chart switches grade.",
                                      "subject": "Every chart switches subject.", "group": "Every chart shows the groups behind the average.",
                                      "measure": "Every chart switches from average score to share Proficient."}[dim]}
            break
    # coverage across the session: which of the six dynamics this person has met so far, and a one-tap way to the
    # rest (showing what's been covered widens exploration: Sarvghad 2017; scent fades with familiarity: Willett 2007)
    tool_of = {"noise": "trend", "ties": "uncertainty", "gap": "gap", "spread": "distribution", "levels": "levels", "who": "who"}
    met = {t for h in history for t in (h.get("tiles") or [])} | set(order)
    coverage = []
    for dyn, label in (("noise", "Change vs chance"), ("ties", "Ties in rankings"), ("gap", "Gaps"), ("spread", "Spread"),
                       ("levels", "Achievement levels"), ("who", "Who was tested")):
        seen = tool_of[dyn] in met or dyn in explored
        tile = None if seen else view(tool_of[dyn], "ranks" if dyn == "ties" else None)
        coverage.append({"dynamic": dyn, "label": label, "seen": seen, "tile": tile})
    seq = {"guided": ["deepen", "broaden"], "standard": ["deepen", "broaden"], "advanced": ["broaden", "deepen"]}[q["support"]]
    inv = [out[k] for k in seq if k in out]
    recent = history[-3:]
    if len(recent) == 3 and all(h.get("invites") for h in recent) and not any(h.get("explored") for h in recent):
        inv = inv[:1]  # three bentos of invitations ignored: back off to one
    debug["coverage"] = coverage
    return inv, debug


def _check_followup(q, facts, order, prompt):
    """One follow-up that checks the reading rather than going further (Gal's "worry questions")."""
    place = C.JURIS.get(q["focus"], "the nation") if q["focus"] not in ("NP", "NT") else "the nation"
    subj, gr, ref = C.SUBJECTS[q["subject"]]["label"].lower(), q["grade"], q["ref"]
    cands = []
    if "compare" in order and q["group"] == "TOTAL" and len(q["juris"]) >= 2 and q["focus"] not in ("NP", "NT"):
        cands.append(("check_tied", f"Which states are statistically tied with {place} in grade {gr} {subj}?"))
    if q["group"] != "TOTAL" and ref != q["latest"]:
        cands.append(("check_gap", f"Has the gap between student groups in {place} in grade {gr} {subj} changed measurably since {ref}?"))
    if facts["_sig"] is not None and ref != q["latest"] and q["stat"] == "mean" and "distribution" not in order:
        cands.append(("check_spread", f"Did the lowest-scoring grade {gr} students in {place} move the same way as the average in {subj} since {ref}?"))
    if facts.get("multi_state"):
        cands.append(("check_who", f"Do the states being compared test similar groups of students, such as English learners and students with disabilities?"))
    for fid, text in cands:
        if not _restates(text, prompt):
            q.setdefault("checks", {})[fid] = text
            return (fid, 1.0)
    return None


def _brief(a):
    out = {"value": a["value"], "p": round(a["p"], 3) if isinstance(a.get("p"), (int, float)) else a.get("p")}
    if a.get("probabilities"):
        out["probabilities"] = {k: round(v, 3) for k, v in sorted(a["probabilities"].items(), key=lambda x: -x[1])[:5]}
    return out


_ASKS_TABLE = re.compile(r"\b(table|list|each year|year by year|all the (numbers|scores)|the numbers)\b", re.I)


# What a question needs, from Von's reading of it (q["features"]), and the tools that can meet each need. The design
# table's tools come first; a need none of them meets gets the decision model's best-scoring tool for it. One tool per
# need: a second view of the same numbers is offered instead (docs/research/how-many-tools.md; Ainsworth 2006).
NEEDS = (
    ("time", "asks about change over time", lambda f: "change" in f.get("intent", []) or "change" in f.get("time", []) or "past" in f.get("target", []),
     ("trend",)),
    ("places", "compares places", lambda f: "compare_places" in f.get("intent", []) or {"place", "nation"} & set(f.get("target", [])),
     ("compare", "map", "districts")),
    ("ranking", "asks about rankings", lambda f: "rank" in f.get("intent", []) or "yes" in f.get("rank", []),
     ("uncertainty", "map", "districts")),
    ("groups", "compares groups of students", lambda f: "compare_groups" in f.get("intent", []) or "group" in f.get("target", []),
     ("gap", "compare", "who")),
    ("levels", "asks about achievement levels", lambda f: "levels" in f.get("measure", []) or "cut" in f.get("target", []),
     ("levels",)),
    ("spread", "asks about low and high scorers", lambda f: "spread" in f.get("measure", []), ("distribution",)),
    ("who", "asks who was tested", lambda f: "who" in f.get("measure", []), ("who",)),
)


def _covers(t, q):
    """The needs a shown tool already meets. Rank ranges show places side by side, so they meet both."""
    rank_view = t == "uncertainty" and (q.get("force_preset") or {}).get("uncertainty") == "ranks"
    return {n for n, _, _, tools in NEEDS if t in tools} | ({"places", "ranking"} if rank_view else set())


def _order(q, enabled, scores):
    """The answer and key figure, then the tools, then Next steps, Methods and Tools to try. The question sets how many
    tools open: the design table's tools for the misreadings and patterns it calls for, then one tool for each other
    thing Von reads it as needing (comparing places, a ranking, change over time...), the one the decision model scores
    highest for that need. Plus a table it asks for, a tool whose subject it names outright, and any tool the person
    opened or pinned. A question that needs nothing in particular gets the model's strongest tool. The rest are offered
    under "Add a view" (Mayer, coherence: extra material lowers learning; Aleven 2003: learners rarely open help they
    didn't ask for)."""
    if q.get("arm") == "new":  # the design table's tools come first (server/design.py); the strongest is the hero
        lead = [t for t in (q.get("dyn_tools") or []) if t in enabled]
    else:
        hero = {"trend": "trend", "compare": "compare", "groups": "compare", "rank": "map", "definition": "supports"}.get(q["intent"])
        if "gap" in enabled and re.search(r"\bgaps?\b|narrow|widen", q.get("prompt", ""), re.I):
            hero = "gap"
        elif "districts" in enabled and _DISTRICT_WORDS.search(q.get("prompt", "")) and q["focus"] not in C.DISTRICTS:
            hero = "districts"
        elif "distribution" in enabled and scores["distribution"]["p"] >= 0.6:
            hero = "distribution"
        lead = [hero] if hero in enabled and hero != "supports" else []
    head = ["answer", "keystat"]
    tail = [t for t in ("grow", "methods", "followups") if t in enabled]
    fixed = head + ["grow", "methods", "followups", "supports"]  # never stand in for a tool, enabled or not
    # every chart folds its own numbers under "Show the numbers", so the data table opens only when the question asks
    # for a table or each year's numbers
    asked = ["table"] if "table" in enabled and _ASKS_TABLE.search(q.get("prompt", "")) else []
    # a tool whose subject the question names outright ("is that a fair comparison?", "how much does sample size
    # matter?") opens when the model also scores it high enough; otherwise it stays an offer
    named = [t for t in enabled if any(r.startswith("question words:") for r in scores[t]["rules"])]
    called = list(dict.fromkeys(lead + asked + named))
    # each other need Von reads in the question: the model's best tool for it (it was fetched if offered)
    usable = lambda t: t in scores and scores[t]["p"] >= OFFER and t not in fixed and _eligible(t, q)[0]
    met = set().union(*[_covers(t, q) for t in called]) if called else set()
    for need, why, asks, tools in NEEDS if q.get("arm") == "new" else ():
        if need in met or not asks(q.get("features") or {}):
            continue
        best = max([t for t in tools if usable(t)], key=lambda t: scores[t]["p"], default=None)
        if best:
            called.append(best)
            met |= _covers(best, q)
            if best not in enabled:
                scores[best]["p"] = max(scores[best]["p"], ENABLE)
            scores[best]["rules"].append(f"the question {why}: the model's best tool for that")
    called = list(dict.fromkeys(called))
    if not called:  # nothing called for in particular: the model's strongest tool (fetched if offered), a chart first
        rest = sorted([t for t in scores if usable(t)],
                      key=lambda t: (not any(r.startswith("question words:") for r in scores[t]["rules"]),
                                     t == "table", -scores[t]["p"]))
        called = rest[:1]
    mine = [t for t in enabled if "added by you" in scores[t]["rules"] and t not in fixed]
    tools = list(dict.fromkeys(called + mine))[:MAX_TILES + 1 - len(head) - len(tail)]
    # the cards tile isn't a tool: it stays only if cards end up on it (a definition question)
    return head + tools + (["supports"] if "supports" in enabled else []) + tail


# --------------------------------------------------------------------------- tile builders

def _why(tid, scores, a1):
    w = {"p": scores[tid]["p"], "rules": scores[tid]["rules"]}
    if C.TILES[tid].get("ask"):
        w["asked"] = C.TILES[tid]["ask"]
    pk = f"preset:{tid}"
    if pk in a1:
        w["preset_probabilities"] = {k: round(v, 3) for k, v in a1[pk]["probabilities"].items()}
    return w


_BEHIND = re.compile(r"\b(fall(ing)?|fell|left|slipp(ed|ing)|drop(ped)?|los(t|ing)) (further |farther )?behind\b|"
                     r"\b(widen|narrow|grow|grew|spread)\w*\b.{0,40}\b(gap|spread|low|high|bottom|top)|"
                     r"\b(low|lowest|bottom|struggling|weak)[- ](performing |scoring )?(students|readers|performers|scorers|kids)\b.{0,80}\b(since|changed?|declin|drop|fell|gain|improv)", re.I)


# Versions chosen by rules from the question's words and Von's readings, never offered to the decision model. Each is a
# new setting of an existing tool for the dynamic that tool already teaches (docs/tools-framework.md, section 2).
_STEPS = re.compile(r"\b(year[- ]to[- ]year|year[- ]over[- ]year|from (one|each) (test|assessment|year) to the next|"
                    r"each (test|assessment|step)|every (test|assessment)|ups and downs|zig-?zag|bounc\w*|up and down)\b", re.I)
_SIZE = re.compile(r"\bhow (big|large|much does|meaningful|important)\b|\b(a lot|big deal|huge|tiny|substantial|sizable|sizeable)\b|"
                   r"\bis (that|this|it) (a lot|much|big|small|large|meaningful)\b|\bdoes (it|that|this) matter\b|\b(large|small|big) (drop|decline|gain|change|increase)\b", re.I)
_SAMPLE = re.compile(r"\bsampl(e|es|ed|ing)\b(?! (questions?|items?|tests?|problems?)\b)|\bhow many (students|kids|children)\b|\bmargins? of error\b|\bstandard errors?\b|"
                     r"\b(only|just) (tests?|tested) (a few|some)\b", re.I)
_FAIR = re.compile(r"\blike (with|for) like\b|\bapples\b|\bfair(ly)?( to)? compar\w*|\bsame (kinds? of )?students\b|\bdemograph\w*|"
                   r"\b(account|accounting|control|controlling|adjust|adjusting)( for)?\b.{0,30}\b(poverty|income|race|demograph\w*|students|differences)\b|"
                   r"\bricher|\bwealthi\w*|\bpoorer\b|\bdifferent (kinds of )?students\b|"
                   r"\b(students|populations?|families|kids|children)\b.{0,25}\b(differ|are (so |very )?different)\b|"
                   r"\b(differ|different)\b.{0,15}\bin (poverty|income|demograph\w*|who)\b|\bwho (gets|got|is|was) tested\b", re.I)
_CUTS = re.compile(r"\bcut ?scores?\b|\bwhat score\b|\bhow (high|hard) is (the bar|proficient)\b|\bbar for proficien\w*|"
                   r"\bpoints? (to|for) (reach |be )?proficien\w*", re.I)
_TIED_STATE = re.compile(r"\b(tied|similar|same as|comparable|statistically (the same|tied)|no different|indistinguishable)\b.{0,30}\b(with|to|as)\b", re.I)


def _rule_preset(tid, q):
    """A rule-chosen version for this question, or None."""
    pr = q.get("prompt", "")
    mis = set(q.get("misconceptions", []))
    places = [j for j in q["juris"] if j in C.STATES or j in C.DISTRICTS or j in ("NP", "NT")]
    if tid == "trend" and len(q["years"]) >= 3 and _STEPS.search(pr):
        return "steps"
    if tid == "keystat" and len(q["years"]) >= 2 and q["stat"] == "mean" and _SIZE.search(pr):
        return "context"
    if tid == "simulate" and _SAMPLE.search(pr):
        return "samplesize"
    if tid == "who" and len(places) >= 2 and q["stat"] == "mean" and (_FAIR.search(pr) or mis & {"simpson", "composition"}):
        return "within"
    if tid == "levels" and q["stat"] in ("mean", "proficient", "basic", "below") and (_CUTS.search(pr) or "proficient_grade" in mis):
        return "cuts"
    return None


def _preset(tid, q, a1):
    t = C.TILES[tid]
    model_presets = [k for k in t["presets"] if k not in t.get("rule_presets", ())]
    rule = _rule_preset(tid, q)
    if rule in t["presets"]:
        return rule
    if len(model_presets) == 1:
        return model_presets[0]
    p = a1[f"preset:{tid}"]["value"]
    # consistency rules
    if tid == "trend" and p == "compare" and len(q["juris"]) < 2 and q["group"] == "TOTAL":
        p = "rigorous" if q["expertise"] == 2 else "explore"
    if tid == "trend" and p == "glance" and (len(q["juris"]) > 1 or q["group"] != "TOTAL"):
        p = "compare"
    if tid == "uncertainty" and "ranking" in q.get("misconceptions", []):
        p = "ranks"
    if tid == "keystat" and len(q["years"]) < 2:
        p = "single"
    # "did low performers fall further behind?" is answered by the change at each percentile, not by five lines
    if tid == "distribution" and len(q["years"]) >= 2 and _BEHIND.search(q.get("prompt", "")):
        p = "change"
    # where the tool starts for this person: the parts table (server/learner.py)
    return LR.preset(tid, p, q["support"], _how_level(q), q.get("prompt", ""), q.get("misconceptions", []))


def _how_level(q):
    """The statistical literacy index the parts table reads: this question's, or with LEARNER=on the session's
    (learner.profile keeps the last three questions' level unless this one takes a misreading for granted)."""
    return (q.get("learner") or {}).get("stat_index", q.get("lit_level", 3))


def _cards(sids, sup=None):
    sup = sup or {}
    return [{"id": s, "title": C.SUPPORTS[s]["title"], "text": sup.get(s, {}).get("text") or C.SUPPORTS[s]["text"],
             "lead": bool(sup.get(s, {}).get("lead")), "from_data": bool(sup.get(s, {}).get("data")),
             "seen": bool(sup.get(s, {}).get("seen"))} for s in sids]


def _series_from(rows, order, sigs, latest, by_group=False, years=None):
    out = {}
    for r in rows:
        if years and r["year"] not in years:
            continue
        k = r["group"] if by_group else r["juris"]
        label = r["group_label"] if by_group else r["juris_label"]
        s = out.setdefault(k, {"key": k, "label": label, "points": []})
        gkey = r["group"] if by_group else "1"
        sig = sigs.get((r["juris"], gkey, latest, r["year"])) if r["year"] != latest else None
        s["points"].append({"year": r["year"], "value": r["value"], "se": r.get("se"), "latest_vs": sig})
    for s in out.values():
        s["points"].sort(key=lambda p: p["year"])
    return sorted(out.values(), key=lambda s: _rank(s["key"], order, by_group))


def _rank(key, order, by_group):
    if by_group:
        return int(key) if str(key).isdigit() else 99
    return order.index(key) if key in order else 99


def _tile(tid, q, d, facts, a1, scores, sids, sup, links, a2, fups):
    t = C.TILES[tid]
    stat = C.STATS[q["stat"]]
    base = {"id": tid, "type": tid, "title": t["title"], "size": t["size"], "preset": q.get("force_preset", {}).get(tid) or _preset(tid, q, a1),
            "presets": t["presets"], "views": {k: list(v) for k, v in C.VIEWS.get(tid, {}).items()}, "supports": _cards(sids, sup), "why": _why(tid, scores, a1),
            "unit": stat["unit"], "stat_label": stat["label"]}
    # cards follow the version on screen: a ranking caution only where places are put in order
    if tid in ("map", "districts") and base["preset"] != "rank":
        base["supports"] = [c for c in base["supports"] if c.get("id") != "rank_uncertainty"]
    if q.get("arm") == "new" and tid in ("trend", "compare", "gap", "levels", "keystat", "distribution"):
        base["moves"] = _moves(tid, q, q.get("_shown", ()))
    toggles = {name: round(a1[f"toggle:{tid}:{name}"]["value"], 3) for name in t.get("toggles", {})}
    base["toggles"] = {k: v >= ENABLE for k, v in toggles.items()}
    # where the tool starts for this person (server/learner.py parts table): depth follows the literacy read of
    # this question unless the person chose a support level, deepened by session evidence; guides fade after two meetings
    g_text = C.guide(tid, base["preset"])   # the line for this version; a tool without one gets none rather than a wrong one
    guided = q.get("arm") == "new" and g_text is not None
    guides = {tid: g_text} if g_text else {}
    chosen = (q.get("lit") or {}).get("support_set_by") == "you"
    pt = LR.parts(tid, support=q["support"], set_by_you=chosen,
                  stat_index=_how_level(q), prompt=q.get("prompt", ""),
                  mastery=_mastery(q, _TOOL_DYN.get(tid, "")) if guided else 0.0,
                  seen=sum(1 for h in q.get("history", []) if tid in (h.get("tiles") or [])),
                  n_years=len(q["years"]), band_on=bool(q.get("band_on")), guided=guided, guides=guides)
    if q.get("learner"):  # the new rows: uncertainty picture, guides for value readers, fading on evidence (step 5)
        LR.adapt(tid, pt, q["learner"], seen=sum(1 for h in q.get("history", []) if tid in (h.get("tiles") or [])),
                 evidence=_mastery(q, _TOOL_DYN.get(tid, "")), n_years=len(q["years"]), guided=guided, guides=guides,
                 chosen=chosen)
    base["toggles"].update(pt["toggles"])
    base.update({k: pt[k] for k in ("depth", "guide", "guide_folded", "picture", "marks", "axis_controls") if k in pt})
    if (q.get("worries") or {}).get(tid):  # Gal's worry question for what the question takes for granted
        base["worry"] = q["worries"][tid]
    base["toggle_p"] = toggles
    by_group = q["group"] != "TOTAL"
    rows = d["groups"] if by_group else d["total"]
    sigs = d.get("sig_years_groups", {}) if by_group else d["sig_years"]

    if tid == "answer":
        base["props"] = {"guard": q.get("guard") or [], "plain": _summary(q, d, facts, False), "technical": _summary(q, d, facts, True),
                         "meaning": _meaning(q, facts.get("_fl", [])) if q["arm"] == "new" else None,
                         "checked": _checked(facts.get("_fl", [])) if q["arm"] == "new" else None}
        if q["intent"] == "definition":
            concept = a2.get("concept", {}).get("value")
            if concept:
                txt = C.SUPPORTS[concept]["text"]
                base["props"] = {"guard": q.get("guard") or [], "plain": txt, "technical": txt, "context": _summary(q, d, facts, False)}
    elif tid == "keystat":
        base["props"] = {"label": f"{stat['short']}, grade {q['grade']} {C.SUBJECTS[q['subject']]['label']}",
                         "place": C.JURIS.get(q["focus"]), "year": q["latest"], "value": facts["_latest"],
                         "ref_year": q["ref"], "ref_value": facts["_ref"], "sig": facts["_sig"],
                         "se": next((r.get("se") for r in d["total"] if r["juris"] == q["focus"] and r["year"] == q["latest"]), None),
                         # guess-first is off: people get the answer they asked for, never gated (decision 2026-11-26)
                         "guess": False and (q["arm"] == "new" and q["support"] == "guided" and facts["_sig"] is not None
                                   and facts["_ref"] is not None and q["ref"] != q["latest"]
                                   and bool(re.search(r"chang|since|rose|fell|drop|declin|improv|go(ne)? (up|down)|went (up|down)|recover|trend|over time",
                                                      q.get("prompt", ""), re.I)))}
    elif tid == "trend":
        series = _series_from(rows, q["juris"], sigs, q["latest"], by_group, q["years"])
        show = None
        if by_group:
            named = q.get("named_groups", [])
            series.sort(key=lambda x: named.index(x["key"]) if x["key"] in named else 50 + int(x["key"]))
            show = named if named else [x["key"] for x in series[:4]]
        base["props"] = {"series": series, "focus": series[0]["key"] if by_group else q["focus"], "show": show,
                         "latest": q["latest"], "years": q["years"], "pandemic_years": [2019, 2022],
                         "axis_note": LR.axis_note(q.get("vis"))}
        # "Side by side" with one line draws the same chart as "Explore years": offer it only with two or more
        if len(series) < 2 and base["preset"] != "compare":
            base["presets"] = {k: v for k, v in base["presets"].items() if k != "compare"}
        u, chg = q.get("unc") or {}, next((x for x in (facts.get("_fl") or []) if x.get("id") == "change"), None)
        base["props"]["unc"] = {
            # plausible lines (HOPs) for "is it real?" questions and for novices (Kale et al. 2019)
            "hops": LR.hops(u, base.get("depth")),
            # band around the base year: inside it would not be a measurable change from then
            "baseline": ({"from": chg["from_year"], "to": chg["year"], "value": chg["from"], "margin": (chg["high"] - chg["low"]) / 2,
                          "place": chg["place"]} if u.get("baseline_band") and chg and chg.get("low") is not None and not by_group else None),
            "evidence": u.get("evidence"),
        }
        if q.get("learner"):
            base["props"]["unc"].update(LR.unc_extra(q["learner"], chg if not by_group else None, bool(u.get("hops")), base.get("depth")))
    elif tid == "compare":
        if by_group:
            latest = sorted([r for r in d["groups"] if r["year"] == q["latest"]], key=lambda r: _rank(r["group"], [], True))
            named = q.get("named_groups", [])
            ref = named[0] if named else (latest[0]["group"] if latest else "1")
            items = [{"key": r["group"], "label": r["group_label"], "value": r["value"], "se": r.get("se"),
                      "sig": None if r["group"] == ref else d.get("sig_groups", {}).get((r["group"], ref))} for r in latest]
            base["props"] = {"items": items, "focus": ref, "focus_label": next((r["group_label"] for r in latest if r["group"] == ref), ""),
                             "year": q["latest"], "dimension": "groups", "place": C.JURIS.get(q["focus"])}
        else:
            latest = sorted([r for r in d["total"] if r["year"] == q["latest"]], key=lambda r: _rank(r["juris"], q["juris"], False))
            items = [{"key": r["juris"], "label": r["juris_label"], "value": r["value"], "se": r.get("se"),
                      "sig": None if r["juris"] == q["focus"] else d.get("sig_juris", {}).get((r["juris"], q["focus"]))} for r in latest]
            base["props"] = {"items": items, "focus": q["focus"], "focus_label": C.JURIS.get(q["focus"]),
                             "year": q["latest"], "dimension": "places"}
    elif tid == "map":
        m = d.get("map", [])
        nat = next((r["value"] for r in m if r["juris"] == "NP"), None)
        L, R = q["latest"], q["ref"]
        cur = {r["juris"]: r for r in m if r["year"] == L}
        old = {r["juris"]: r for r in m if r["year"] == R}
        nat = cur.get("NP", {}).get("value")
        base["props"] = {"states": [{"code": j, "label": r["juris_label"], "value": r["value"], "se": r.get("se"),
                                     "ref_value": old.get(j, {}).get("value") if R != L else None,
                                     "ref_se": old.get(j, {}).get("se") if R != L else None} for j, r in cur.items() if j in C.STATES],
                         "national": nat, "year": L, "ref_year": R if R != L else None,
                         "highlight": [j for j in q["juris"] if j in C.STATES]}
        if R == L:
            base["presets"] = {k: v for k, v in base["presets"].items() if k != "change"}
        if "sig_map_juris" in d:
            _map_shades(base, q, d, cur)
    elif tid == "gap":
        base["props"] = _gap_props(q, d)
        # a gap in a percentage at a cut score can shrink or grow just from where the cut sits (Holland 2002; Ho 2008)
        base["props"]["cut_warn"] = q.get("arm") == "new" and q["stat"] != "mean"
    elif tid == "districts":
        rows_ = d.get("districts", [])
        L, R = q["latest"], q["ref"]
        cur = {r["juris"]: r for r in rows_ if r["year"] == L}
        old = {r["juris"]: r for r in rows_ if r["year"] == R}
        # standard errors for both years and for large cities, so the advanced level can show each difference's margin
        base["props"] = {"items": [{"key": j, "label": r["juris_label"], "value": r["value"], "se": r.get("se"),
                                    "ref_value": (old.get(j) or {}).get("value") if R != L else None,
                                    "ref_se": (old.get(j) or {}).get("se") if R != L else None} for j, r in cur.items() if j in C.DISTRICTS],
                         "large_city": cur.get("NL", {}).get("value"), "large_city_se": cur.get("NL", {}).get("se"),
                         "year": L, "ref_year": R if R != L else None,
                         "highlight": [j for j in q["juris"] if j in C.DISTRICTS]}
        if R == L:
            base["presets"] = {k: v for k, v in base["presets"].items() if k != "change"}
    elif tid in ("uncertainty", "simulate"):
        base["props"] = _prob_props(q, d)
        # a question about change over time simulates the place then vs now, not against another place
        base["props"]["compare_years"] = bool(q.get("band_on") or q["intent"] == "trend")
        u = q.get("unc") or {}
        base["props"]["evidence"] = u.get("evidence")
    elif tid == "who":
        rows = d.get("who", [])
        places = []
        for j in [j for j in q["juris"] if any(r["juris"] == j for r in rows)]:
            mine = [r for r in rows if r["juris"] == j]
            pick = lambda var, lab: next((r["value"] for r in mine if r["variable"] == var and r["label"] and r["label"].lower().startswith(lab)), None)  # noqa: E731
            places.append({"key": j, "label": C.JURIS.get(j, j), "swd": pick("IEP", "identified"), "ell": pick("LEP", "ell"),
                           "race": [{"label": r["label"], "value": r["value"]} for r in mine if r["variable"] == "SDRACE" and r["value"] is not None]})
        base["props"] = {"year": q["latest"], "places": places, "inclusion_url": C.METHODS_LINKS["inclusion"]["url"]}
    elif tid == "distribution":
        rows_p = {pc: {(r["juris"], r["year"]): r["value"] for r in d.get(f"pct_{pc}", [])} for pc in C.PERCENTILES}
        base["props"] = {
            "percentiles": list(C.PERCENTILES), "years": q["years"], "latest": q["latest"], "focus": q["focus"],
            "places": [{"key": j, "label": C.JURIS.get(j, j),
                        "points": [{"year": y, **{pc: rows_p[pc].get((j, y)) for pc in C.PERCENTILES}} for y in q["years"]]}
                       for j in q["juris"]],
            # the average's chance range, to set beside the spread of students (Hofman et al. 2020)
            "means": {r["juris"]: {"value": r["value"], "se": r.get("se")} for r in d["total"] if r["year"] == q["latest"]},
            "outcome": bool((q.get("unc") or {}).get("outcome")),
        }
    elif tid == "levels":
        lv = {st: {r["juris"]: r["value"] for r in d.get(f"lvl_{st}", [])} for st in ("below", "basic", "proficient", "advanced")}
        out = []
        for j in q["juris"]:
            b, ab, ap, ad = (lv[k].get(j) for k in ("below", "basic", "proficient", "advanced"))
            if None in (b, ab, ap, ad):
                continue
            out.append({"key": j, "label": C.JURIS.get(j, j), "below": b, "basic": ab - ap, "proficient": ap - ad, "advanced": ad, "at_or_above_proficient": ap})
        base["props"] = {"rows": out, "year": q["latest"]}
    elif tid == "table":
        base["props"] = {"series": _series_from(rows, q["juris"], sigs, q["latest"], by_group, q["years"]), "years": q["years"], "latest": q["latest"]}
    elif tid == "supports":
        base["props"] = {}
    elif tid == "methods":
        base["props"] = {"links": [{"id": l, "title": C.METHODS_LINKS[l]["title"], "url": C.METHODS_LINKS[l]["url"],
                                    "p": round(a2.get(f"link:{l}", {}).get("value", 0), 3)} for l in links]}
    elif tid == "followups":
        checks = q.get("checks", {})
        base["props"] = {"items": [{"id": f, "text": checks.get(f) or _fill(C.FOLLOWUPS[f]["text"], q), "p": round(p, 3),
                                    "check": f in checks} for f, p in fups]}
        if q.get("explore"):
            base["title"] = "Tools to try"
            base["props"] = {"explore": q["explore"], "items": [], "coverage": q.get("coverage") or []}
    elif tid == "grow":
        base["props"] = _grow(q, [x for x in scores if scores[x]["p"] >= ENABLE])
    _version_props(tid, base, q, d, facts)
    return base


def _version_props(tid, base, q, d, facts):
    """Data for the rule-chosen versions (keystat context, trend steps, who within, levels cuts, simulate sample size).
    A version whose data is missing is taken off the tool's menu, and the tool falls back to its first version."""
    p, f, L = base.setdefault("props", {}), q["focus"], q["latest"]
    drop = set()
    sp = (d.get("spread") or {}).get(f) or {}
    cuts = F.CUTS.get((q["subject"], q["grade"]))
    if tid == "keystat":
        chg = next((x for x in (facts.get("_fl") or []) if x.get("id") == "change"), None)
        if chg and chg.get("low") is not None and sp.get("sd") and q["stat"] == "mean":
            # yardsticks on the same scale as the change (Bloom, Hill, Black & Lipsey 2008: effect sizes need benchmarks)
            p["context"] = {"diff": chg["diff"], "from_year": chg["from_year"], "margin": (chg["high"] - chg["low"]) / 2,
                            "sig": chg.get("sig"), "sd": sp["sd"], "cuts": list(cuts) if cuts else None}
        else:
            drop.add("context")
    if tid == "trend":
        p["steps"] = [{"juris": j, "from": a, "to": b, "sig": sg} for (j, a, b), sg in (d.get("steps") or {}).items()]
        if len(q["years"]) < 3 or q["group"] != "TOTAL":
            drop.add("steps")
    if tid == "who":
        rows = [r for r in (d.get("within") or []) if r.get("a") is not None and r.get("b") is not None]
        pl = [j for j in q["juris"] if j in C.STATES or j in C.DISTRICTS or j in ("NP", "NT")]
        if len(rows) >= 2 and len(pl) >= 2:
            a, b = pl[0], pl[1]
            tot = {r["juris"]: r for r in d["total"] if r["year"] == L}
            share = {}
            for r in d.get("who") or []:
                if r["variable"] == "SDRACE" and r["value"] is not None:
                    share.setdefault(r["juris"], {})[r["label"]] = r["value"]
            p["within"] = {"a": {"key": a, "label": C.JURIS.get(a, a), "value": (tot.get(a) or {}).get("value")},
                           "b": {"key": b, "label": C.JURIS.get(b, b), "value": (tot.get(b) or {}).get("value")},
                           "overall_sig": (d.get("sig_juris") or {}).get((a, b)), "year": L,
                           "rows": [{**r, "share_a": share.get(a, {}).get(r["label"]), "share_b": share.get(b, {}).get(r["label"])} for r in rows],
                           # groups NAEP has too few students in to report for one place: named, so they aren't silently gone
                           "missing": [{"label": r["label"]}
                                       for r in (d.get("within") or []) if (r.get("a") is None or r.get("b") is None)
                                       and max(share.get(a, {}).get(r["label"]) or 0, share.get(b, {}).get(r["label"]) or 0) >= 2]}
        else:
            drop.add("within")
    if tid == "levels":
        src = {pc: (d.get(f"pctl_{pc}") or d.get(f"pct_{pc}") or []) for pc in C.PERCENTILES}
        pct = {pc: next((r["value"] for r in rows if r["juris"] == f and r["year"] == L), None) for pc, rows in src.items()}
        if cuts and all(v is not None for v in pct.values()):
            mean = sp.get("mean")
            p["cuts"] = {"basic": cuts[0], "proficient": cuts[1], "pct": pct, "mean": mean, "place": C.JURIS.get(f, f), "year": L}
        else:
            drop.add("cuts")
    if tid == "simulate":
        if sp.get("sd") and sp.get("n") and sp.get("mean"):
            p["lab"] = {"sd": sp["sd"], "n": sp["n"], "mean": sp["mean"], "se": sp.get("se"), "place": C.JURIS.get(f, f), "year": L}
        else:
            drop.add("samplesize")
    if drop & set(base["presets"]):
        base["presets"] = {k: v for k, v in base["presets"].items() if k not in drop}
        base["views"] = {k: v for k, v in base.get("views", {}).items() if k not in drop}
        if base["preset"] in drop:
            base["preset"] = "change" if tid == "keystat" and "change" in base["presets"] and len(q["years"]) >= 2 else next(iter(base["presets"]))


_GROUP_PHRASES = [
    (r"english (language )?learners?|\bELLs?\b", "English learners"), (r"hispanic|latin[oax]", "Hispanic students"),
    (r"\bblack\b|african american", "Black students"), (r"\bwhite\b", "white students"), (r"\basian\b", "Asian students"),
    (r"\bgirls\b|\bfemale", "girls"), (r"\bboys\b|\bmale", "boys"), (r"disabilit", "students with disabilities"),
    (r"(free|reduced)[- ](price )?lunch|low[- ]income|\bpoor\b|povert|disadvantaged", "students eligible for free or reduced-price lunch"),
    (r"\brural\b", "rural students"), (r"lowest[- ]perform|struggling|low[- ]scor", "the lowest-scoring students"),
]


def _who(prompt):
    """The student group the question is about, in words, or 'students'."""
    found = [w for pat, w in _GROUP_PHRASES if re.search(pat, prompt, re.I)]
    if len(found) >= 2:
        a, b = found[:2]
        return f"{a[:-9]} and {b}" if a.endswith(" students") and b.endswith(" students") else f"{a} and {b}"
    if found and re.search(r"\b(rich|wealth\w*|affluent|higher[- ]income)\b", prompt, re.I) and "lunch" in found[0]:
        return "students eligible for free or reduced-price lunch and other students"
    return found[0] if found else "students"


def _concern(prompt, lit):
    """What a critical question is worried about, so the coaching answers that worry."""
    doubted = {d["id"] for d in lit.get("doubted", [])}
    checks = [
        ("composition", r"who (is|gets|was|got) tested|exclu\w*|retain\w*|retention|held back|hold(ing)? back|demographic\w*|"
                        r"wealth\w*|richer|income|poverty|adjust\w*|composition"),
        ("cross_subject", r"(math\w*|reading|science).{0,60}(math\w*|reading|science).{0,40}(scale|compar|stronger|better|weaker)"),
        ("proficient_grade", r"grade level|proficien\w*.{0,40}(mean|same|bar)"),
        ("cohort", r"same (students|kids|class|group)|follow\w*|class of|cohort"),
        ("cross_grade", r"years? of (learning|school)|months? of|grade levels? behind"),
        ("state_test", r"state('s)? (own )?test|state (says|reports)|\b(staar|mcas|regents)\b"),
        ("pct_change", r"\d+ ?% .{0,40}(improv|jump|gain|crash|drop)|percent (improvement|jump|gain)"),
        ("lt_vs_main", r"long[- ]term trend|\bLTT\b|\b(9|13|17)[- ]year[- ]olds?"),
        ("trend_break", r"trend line|comparable over time|framework|paper.{0,20}(tablet|digital|computer)|new (test|assessment)"),
        ("gap_direction", r"\bgaps?\b.{0,60}(narrow|clos|shr[ai]nk)"),
        ("average_spread", r"percentile|spread|distribution|lowest[- ]|highest[- ]|top and bottom"),
        ("simpson", r"(every|each|all) (student )?groups?|subgroups?|overall.{0,40}groups?"),
        ("causal", r"caus\w*|credit\w*|because|thanks to|law|policy|program|phonics|closures?"),
    ]
    for k, pat in checks:
        if k in doubted or re.search(pat, prompt, re.I):
            return k
    return "significance"


# when the same coaching would show twice in a row, stretch to the next step instead
_STRETCH = {0: 1, 1: 3, 3: 4, 4: 5}


def _progress(lit, history):
    """One encouraging line on how this question differs from the person's earlier ones (never a level name)."""
    if not history:
        return None
    said = sum(1 for x in lit["facets"].values() if x["value"] >= 1)
    critical = bool(lit.get("doubt_cue") or lit.get("uncertainty_cue")) and not lit["misconceptions"]
    technical = bool(lit["technical_terms"])
    earlier = history[-3:]
    if technical and not any(h.get("technical") for h in earlier):
        return "This question uses the technical ideas for checking a result, a step beyond your earlier ones."
    if critical and not any(h.get("critical") for h in earlier):
        return "This question checks the numbers instead of taking them as given, unlike your earlier ones."
    if said >= 4 and all((h.get("said") or 0) < 3 for h in earlier):
        return "This question names what, who, where and when, so the answer matches what you meant."
    if not lit["misconceptions"] and any(h.get("flags") for h in earlier) and lit["level_index"] >= 3:
        return "No misreading to flag this time."
    return None


def _grow(q, shown):
    """The next step: one idea to learn and a few sharper questions to try, built from this question:
    its place, grade, subject, years and student group, and (for critical questions) what it is worried about.
    Across a session it notes progress and doesn't repeat the same coaching twice in a row."""
    lit = q["lit"]; L = lit["level_index"]; prompt = q.get("prompt", "")
    history = q.get("history") or []
    step0 = f"{L}:{_concern(prompt, lit) if L == 4 else ''}"
    stretched = bool(history) and history[-1].get("step") == step0 and L in _STRETCH
    if stretched:
        L = _STRETCH[L]
    years = q["years"]
    ref = years[-2] if len(years) >= 2 and re.search(r"lately|recent(ly)?|these days|\bnow\b|this year|last time|latest", prompt, re.I) else q["ref"]
    who = _who(prompt)
    own = q["focus"] in ("NP", "NT") and re.search(r"\b(our|my) (state|district|city)\b", prompt, re.I)
    v = {"place": (f"your {own.group(2)}" if own else "the nation") if q["focus"] in ("NP", "NT") else C.JURIS.get(q["focus"], "the nation"), "grade": q["grade"],
         "subject": C.SUBJECTS[q["subject"]]["label"].lower(), "ref": ref, "latest": q["latest"], "who": who}
    direction = "fell" if re.search(r"drop|declin|fell|fall|slid|lower|lost|plung|crash", prompt, re.I) else \
                "rose" if re.search(r"rose|rise|gain|improv|jump|climb|grew|higher|up\b", prompt, re.I) else "changed"
    v["direction"] = direction
    v["for_who"] = "" if who == "students" else f" for {who}"
    value_q = "How did grade {grade} {who} in {place} do in {subject} in {latest}?".format(**v)
    change_q = "How did grade {grade} {who} in {place} do in {subject} in {latest} compared with {ref}?".format(**v)
    nation = q["focus"] in ("NP", "NT") and not own
    gap_q = (" and " in who) or re.search(r"\bgaps?\b", prompt, re.I)
    if gap_q and " and " in who:
        change_q = "How did the gap between grade {grade} {who} in {place} in {subject} change from {ref} to {latest}, and is that change statistically significant?".format(**v)
    vs_q = ("Is {place}'s change for grade {grade} {who} in {subject} since {ref} different from the nation's, or did scores move the same way everywhere?" if not nation
            else "Did every student group's grade {grade} {subject} score move the same way since {ref}, or only some?").format(**v)
    f = lit["facets"]
    missing = [k for k, x in f.items() if x["value"] < 1]
    filled = {"subject": v["subject"], "measure": "the average score", "population": f"grade {v['grade']}", "place": v["place"],
              "time": f"{v['ref']}–{v['latest']}"}
    defaults = ", ".join(filled[k] for k in missing if k in filled)
    tries, link, goal = [], None, C.GROW_GOALS[L]
    if L == 0:
        tip = ("NAEP, the Nation's Report Card, is run by NCES with policy set by the National Assessment Governing Board. It tests samples "
               "of students, with reading and math about every two years, and reports results for the nation, states, some large districts "
               "and student groups, never for individual students or schools; results are on nationsreportcard.gov and in the NAEP Data "
               "Explorer. A data question names a subject, a grade, a place and a year." + (f" For a first look I used {defaults}." if defaults else ""))
        tries = [value_q, change_q]
        link = "nde"
    elif L == 1:
        tip = (f"Your question didn't say {' or '.join(x['label'].split(' (')[0].lower() for k, x in f.items() if k in missing)}, so I used "
               f"{defaults}. Saying them yourself gets you the answer you meant.") if missing else \
              "Name the result you want: an average score, the share at or above Proficient, or a gap between groups."
        tries = [change_q, "What share of grade {grade} {who} in {place} were at or above Proficient in {subject} in {latest}?".format(**v)]
    elif L == 2:
        labels = [m["label"][0].lower() + m["label"][1:] for m in lit["misconceptions"]]
        tip = (f"Your question seems to {' and '.join(labels).lower().replace('assumes', 'assume').replace('treats', 'treat').replace('asks', 'ask').replace('compares', 'compare').replace('credits', 'credit').replace('reads', 'read').replace('equates', 'equate')}. "
               "The next step is to ask whether the data support that before building on it.")
        tries = [C.GROW_REFRAME[m["id"]].format(**v) for m in lit["misconceptions"] if m["id"] in C.GROW_REFRAME]
        if any(m["id"] in ("causal", "composition") for m in lit["misconceptions"]):
            tries.append("Did grade {grade} {subject} scores change as much in other states over the same years, or only in {place}?".format(**v))
        link = "infer"
    elif L == 3:
        tip = "Good data questions also ask three worry questions: is the difference real, who was tested, and compared with what?"
        tries = ["Is the change for grade {grade} {who} in {place} in {subject} since {ref} statistically significant?".format(**v),
                 "Did the share of students excluded or the mix of students tested in {place} change since {ref}?".format(**v), vs_q]
        link = "statsig"
    elif L == 4:
        concern = _concern(prompt, lit)
        tip, tries, link = {
            "composition": ("You're asking who was tested, which is the right worry. NAEP publishes exclusion rates and results by student group, "
                            "and researchers publish demographically adjusted state comparisons. Free or reduced-price lunch is only a rough "
                            "measure of family income.",
                            ["What share of grade {grade} students in {place} were excluded from NAEP {subject} in {latest}, and did that change since {ref}?",
                             "How did the grade {grade} {subject} scores of {place}'s students eligible for free or reduced-price lunch compare with other students' in {latest}, and in {ref}?"],
                            "inclusion"),
            "cross_subject": ("Right to check: NAEP sets each subject's scale separately, so a math score can't be compared with a reading score. "
                              "Compare each subject with the nation, or compare the share at or above Proficient.",
                              ["Did grade {grade} math and grade {grade} reading in {place} each move up or down since {ref}?" if nation else
                               "How does {place} compare with the nation in grade {grade} math, and separately in grade {grade} reading?",
                               "What share of grade {grade} {who} in {place} were at or above Proficient in math and in reading in {latest}?"], "scale"),
            "proficient_grade": ("Right to check: NAEP Proficient is a demanding standard set by the National Assessment Governing Board, "
                                 "not the same as working at grade level; NAEP Basic is closer to many states' bars.",
                                 ["What share of grade {grade} {who} in {place} were at or above Basic, and at or above Proficient, in {subject} in {latest}?"],
                                 "achieve"),
            "cohort": ("Right to check: NAEP tests a new sample each time, so it never follows the same students. Reading and math use one "
                       "0–500 scale across grades 4 and 8, so the 4th graders of one year can be compared with the 8th graders four years "
                       "later as a rough 'synthetic cohort', but students move, are excluded or are held back in between.",
                       ["How did grade {grade} {who} in {place} in {latest} compare with grade {grade} in {ref} in {subject}?"], "sampling"),
            "cross_grade": ("Right to check: NAEP points don't convert to years or months of learning. Effect sizes in standard deviations are the "
                            "defensible way to say how big a change is.",
                            ["How big is the change in {place}'s grade {grade} {subject} score since {ref}, in standard deviations?"], "infer"),
            "state_test": ("Right to check: each state sets its own proficiency bar. NCES mapping studies place every state's bar on the NAEP "
                           "scale, so you can see how high it is.",
                           ["Where does {place}'s state proficiency standard for grade {grade} {subject} fall on the NAEP scale?"], "state_about"),
            "pct_change": ("Right to check: a change in the share proficient is best described in percentage points; a percent change of a "
                           "small share exaggerates it.",
                           ["How many percentage points did the share of grade {grade} {who} at or above Proficient in {place} change since {ref}, "
                            "and is that change statistically significant?"], "achieve"),
            "causal": ("Right to check: NAEP can show what changed, not why. Compare with places that didn't have the policy, and check "
                       "whether the students tested changed.",
                       ["Did grade {grade} {subject} scores change as much in other states over the same years, or only in {place}?",
                        "Did the share of students excluded or the mix of students tested in {place} change since {ref}?"], "infer"),
            "lt_vs_main": ("Right to check: the long-term trend tests 9-, 13- and 17-year-olds on its own scale with no achievement levels, "
                           "while main NAEP tests grades 4, 8 and 12. Keep the two apart.",
                           ["How did 9- and 13-year-olds do in {subject} on the long-term trend in its latest results?",
                            "How did grade {grade} {who} in {place} do in {subject} on main NAEP in {latest} compared with {ref}?"], "glossary"),
            "trend_break": ("Right to check: NAEP marks where a trend line breaks (science in 2009, writing in 2011); results are comparable "
                            "only within one line. Reading and math stayed comparable through the 2017 move to tablets.",
                            ["Which years of NAEP {subject} results are on one comparable trend line?"], "timeline"),
            "gap_direction": ("Right to check: a gap narrows the good way when the lower group rises, and the bad way when the higher group falls.",
                              [("How did each group's grade {grade} {subject} score change in {place} since {ref}: " + who + "?") if " and " in who else
                               "How did each student group's grade {grade} {subject} score change in {place} since {ref}?"], "gaps"),
            "average_spread": ("Right to check: percentiles show whether low and high scorers moved differently while the average stood still.",
                               ["How did the 10th and 90th percentile grade {grade} {subject} scores in {place} change since {ref}?"], "scale"),
            "simpson": ("Right to check: when the mix of students shifts, the total can move differently from every group (Simpson's paradox).",
                        ["How did each student group's grade {grade} {subject} score in {place} change since {ref}, and how did the overall average?"], "gaps"),
            "significance": ("Your instinct to question the numbers has technical names: a standard error measures how much an estimate could "
                             "vary, and a difference is statistically significant when it is large relative to that."
                             + (" Overlapping confidence intervals don't by themselves mean a difference isn't significant." if re.search(r"overlap", prompt, re.I) else "")
                             + (" When NAEP compares many states it also adjusts for making many comparisons." if re.search(r"\brank\w*|\bwhich states\b|\btop \d+|\bbottom \d+|\bworst\b|\bbest\b", prompt, re.I) else ""),
                             ["What is the standard error of {place}'s {latest} grade {grade} {subject} average{for_who}?",
                              "Is the {ref}–{latest} change for grade {grade} {who} in {place} in {subject} statistically significant, and how big is it in standard deviations?"],
                             "statsig"),
        }[concern]
        tries = [t.format(**v) for t in tries]
        goal = {"composition": "Check who was tested before comparing", "cross_subject": "Compare like with like",
                "proficient_grade": "Know what the achievement levels mean", "cohort": "Know what NAEP can track over time",
                "cross_grade": "Size a change in standard deviations", "state_test": "Put state and NAEP standards on one scale",
                "pct_change": "Describe changes in percentage points", "causal": "Separate what changed from why",
                "significance": "Put numbers on the uncertainty", "lt_vs_main": "Know which NAEP assessment a number comes from",
                "trend_break": "Compare within one trend line", "gap_direction": "Ask which group moved",
                "average_spread": "Look past the average", "simpson": "Check the groups as well as the total"}[concern]
    else:
        if re.search(r"percentile|distribution|spread|10th|90th", prompt, re.I):
            tip = "Averages can hide what happens at the ends: the percentile view shows whether low and high scorers moved differently."
            tries = ["How did the 10th and 90th percentile grade {grade} {subject} scores in {place} change since {ref}?".format(**v)]
        elif re.search(r"multiple comparison|many states|false discovery|rank", prompt, re.I):
            tip = "NAEP adjusts state-by-state comparisons for multiple testing; rank intervals show how far each state could move."
            tries = ["How much could {place}'s rank among states in grade {grade} {subject} move, given the standard errors?".format(**v)]
        elif re.search(r"plausible values|jackknife|replicate|conditioning|shrink|small area|tuda|district estimates", prompt, re.I):
            tip = ("NAEP's technical documentation on drawing inferences covers plausible values, jackknife variance and how district "
                   "estimates are made; NAEP's own tests are frequentist, so the simulation views here are illustrations, not NAEP's method.")
            tries = []
        else:
            tip = ("You're asking at the technical end. NAEP reports significance tests at the .05 level; a confidence interval and an effect "
                   "size say how big a change is and how precisely it is known.")
            tries = ["What is the 95% confidence interval for the {ref}–{latest} change in {place}'s grade {grade} {subject} average{for_who}?".format(**v),
                     "How big is the {ref}–{latest} change in {place}'s grade {grade} {subject} average, in standard deviations?".format(**v)]
        link = "infer"
    vis, vis_try = lit["vis"], None
    if vis["misleading_aware"]:
        vis_tip = ("Good check. The trend chart zooms its axis to the range of the data; on NAEP's 0–500 scale the same change "
                   "would look much smaller. The note under the chart gives the range.")
    elif vis["level"] == "none":
        vis_tip = "To see the data, start with one result, then compare it with another year or place."
        vis_try = value_q
    elif vis["level"] == "read":
        vis_tip = "Next, read between the data: compare this number with another year, place or group."
        vis_try = change_q if len(years) >= 2 else vs_q
    elif vis["level"] == "between":
        vis_tip = ("Reading the trend: the ringed dot is the latest year, and a filled dot marks a year that is measurably different from it; small wiggles "
                   "between hollow dots may be noise." if "trend" in shown else
                   "Bars that look different may not be: check whether NAEP's test calls the difference measurable.")
    else:
        vis_tip = "Before explaining a pattern, check that it is real (significance) and who was tested (exclusions, demographics)."
    seen, out = set(), []
    for t in tries:
        if t not in seen and not _restates(t, prompt):
            seen.add(t); out.append(t)
    return {"step": step0, "stretched": stretched, "progress": _progress(lit, history), "goal": goal, "tip": tip, "try": out[:3], "vis_tip": vis_tip,
            "vis_try": vis_try if vis_try and vis_try not in out and not _restates(vis_try, prompt) else None,
            "link": {"title": C.METHODS_LINKS[link]["title"], "url": C.METHODS_LINKS[link]["url"]} if link else None}


_LAYOUT_WHY = {
    "explain": "asks how NAEP works or what a term means: explanation and methods first, no charts",
    "coach": "takes a misreading for granted: the chart and the next steps side by side",
    "evidence": "asks whether a difference is real: the trend and the uncertainty views side by side",
    "gap": "asks about a gap: the gap chart leads, with the key figure beside it",
    "rank": "asks for a ranking: the map gets the full width",
    "change": "asks how one place changed: the trend leads, with the change beside it",
    "compare": "compares places or groups: the comparison and the trend side by side",
    "lookup": "asks for a value: the number leads, with the table below the answer",
    "default": "the model's most relevant view leads",
}
# per layout: tiles to lead with, in order, and their spans [columns, rows]; "@hero" is the first rich chart
_LAYOUTS = {
    "explain": (["answer", "supports", "grow", "methods", "followups"],
                {"answer": [2, 2], "supports": [2, 2], "methods": [1, 2], "followups": [1, 2], "keystat": [1, 1]}),
    "coach": (["answer", "keystat", "@hero", "grow"], {"answer": [3, 1], "keystat": [1, 1], "@hero": [2, 2], "grow": [2, 2]}),
    "evidence": (["answer", "keystat", "trend", "uncertainty", "simulate"],
                 {"answer": [3, 1], "keystat": [1, 1], "trend": [2, 2], "uncertainty": [2, 2], "simulate": [2, 2]}),
    "gap": (["answer", "gap", "keystat", "trend"], {"answer": [4, 1], "gap": [3, 2], "keystat": [1, 2], "trend": [2, 2]}),
    "rank": (["answer", "keystat", "map", "districts", "uncertainty", "compare"],
             {"answer": [3, 1], "keystat": [1, 1], "map": [4, 2], "uncertainty": [2, 3], "compare": [2, 2]}),
    "change": (["answer", "trend", "keystat"], {"answer": [4, 1], "trend": [3, 2], "keystat": [1, 2]}),
    "compare": (["answer", "keystat", "compare", "trend"], {"answer": [3, 1], "keystat": [1, 1], "compare": [2, 2], "trend": [2, 2]}),
    "lookup": (["answer", "keystat", "table", "levels"], {"answer": [2, 1], "keystat": [2, 2], "table": [2, 1], "levels": [2, 2]}),
    "default": (["answer", "keystat", "@hero"], {"answer": [3, 1], "keystat": [1, 1], "@hero": [2, 2]}),
}
_CHANGE_WORDS = re.compile(r"chang|since|trend|over time|rose|fell|drop|declin|improv|recover|slid|climb|compared? (to|with) (19|20)\d\d|"
                           r"(19|20)\d\d ?(to|vs\.?|versus|and|-|–) ?(19|20)\d\d", re.I)


def _default_span(t, q):
    tid, p = t["id"], t.get("props") or {}
    if tid == "districts":
        # one row per district shown: the change view drops districts without the first year, and lists past 15
        # are cut to 10 with "Show all", so a long list alone doesn't need the third row
        items = [i for i in p.get("items", []) if i.get("value") is not None and (t.get("preset") != "change" or i.get("ref_value") is not None)]
        return [2, 3] if 12 < len(items) <= 15 else [2, 2]
    if tid in ("trend", "map", "uncertainty", "simulate", "gap", "distribution"):
        return [2, 2]  # charts need two rows
    if tid == "compare":
        return [2, 2 if len(p.get("items", [])) > 3 or t["preset"] in ("dots", "difference") else 1]
    if tid == "levels":
        return [2, 2 if len(p.get("rows", [])) > 2 else 1]
    if tid == "table":
        return [4, 2] if len(q["years"]) > 6 else [2, 2]
    if tid == "supports":
        return [2, 2 if len(t["supports"]) > 2 else 1]
    if tid == "grow":
        size = len(p.get("tip", "")) + len(p.get("vis_tip", "")) + sum(len(x) for x in p.get("try", [])) + len(p.get("vis_try") or "")
        return [4, 2] if size > 560 else [2, 2]
    if tid in ("methods", "followups"):
        n = len(p.get("links" if tid == "methods" else "items", []))
        return [1, 2 if n > (3 if tid == "methods" else 2) else 1]
    if tid == "answer":
        return [4, 1]
    if tid == "keystat":
        return [1, 1]
    return [2, 1]


# Fixed slots (archive/docs/architecture-next.html): the top line (answer and key figure), the main chart beside next
# steps, then other views in one fixed order, then context. The same tiles land in the same places from one
# question to the next, so a follow-up changes tiles in place instead of reflowing the bento (Drillboards 2025:
# reflow breaks people's mental map). Classic sessions keep the per-question layouts below.
_CHART_ORDER = ["trend", "compare", "gap", "map", "districts", "distribution", "levels", "uncertainty", "simulate", "table"]


def _layout_slots(tiles, q):
    ids = [t["id"] for t in tiles]
    charts = [t for t in ids if t in _CHART_ORDER]
    hero = (q.get("dyn_tool") if q.get("dyn_tool") in charts else
            ids[2] if len(ids) > 2 and ids[2] in _CHART_ORDER else (sorted(charts, key=_CHART_ORDER.index) or [None])[0])
    rest = sorted([c for c in charts if c != hero], key=_CHART_ORDER.index)
    order = ["answer", "keystat"] + ([hero] if hero else []) + ["followups", "grow"] + rest + ["supports", "methods"]
    rank = {tid: i for i, tid in enumerate(order)}
    tiles.sort(key=lambda t: rank.get(t["id"], 99))
    ans = next((t for t in tiles if t["id"] == "answer"), None)
    long = max(len(ans["props"].get("plain", "")), len(ans["props"].get("technical", ""))) if ans else 0
    tall = bool(ans and (long > 420 or ans["props"].get("context") or ans["props"].get("meaning") and long > 300))
    for t in tiles:
        span = list(_default_span(t, q))
        if t["id"] == "answer":
            span = [3 if "keystat" in ids else 4, 2 if tall else 1]
        elif t["id"] == "keystat":
            span = [1, 2 if tall else 1]
        elif t["id"] == hero:
            span = [2, 2]
        elif t["id"] == "grow":
            span = [2, 2] if hero else [4, 2]
        elif t["id"] == "followups" and t["props"].get("explore"):
            span = [2, 1]  # Explore next sits beside the main chart, right under the answer
        t["span"] = span
        t["hero"] = t["id"] == (hero or "answer")
    return {"kind": "slots", "why": "Fixed slots: the answer and key figure, the main chart beside next steps, then other views in a fixed order."}


def _layout(tiles, q, scores):
    """Choose a layout for this kind of question and give every tile a span [columns, rows] on a 4-column grid.
    The kind comes from what the model and the literacy read already say: intent, places and groups, the
    visualization level (asks for no data, a value, a comparison), and the literacy level."""
    ids = {t["id"] for t in tiles}
    charts = [t for t in tiles if t["id"] not in ("answer", "keystat", "supports", "methods", "followups", "grow")]
    thin = lambda t: (t["id"] == "compare" and len(t["props"].get("items", [])) <= 3) or (t["id"] == "levels" and len(t["props"].get("rows", [])) <= 2)  # noqa: E731
    rich = [t for t in charts if not thin(t)]
    hero = (rich or charts or [None])[0]
    prompt, vis, lvl = q.get("prompt", ""), q.get("vis") or {}, q.get("lit_level", 3)
    places = [j for j in q["juris"] if j not in ("NP", "NT", "NL")]
    multi = len(places) >= 2 or q["group"] != "TOTAL"
    change = bool(_CHANGE_WORDS.search(prompt)) and len(q["years"]) >= 2
    if vis.get("level") == "none" or q["intent"] == "definition":
        kind = "explain"
    elif (q["intent"] == "rank" or re.search(r"\b(which|what) (states?|districts?|cities)\b.{0,40}\b(highest|lowest|best|worst|top|most|least)|\brank\w*|\btop \d+", prompt, re.I)) \
            and ("map" in ids or "districts" in ids):
        kind = "rank"  # the map with rank uncertainty already answers a ranking misreading
    elif lvl == 2 and q.get("misconceptions") and hero:
        kind = "coach"
    elif lvl >= 4 and "uncertainty" in ids and "trend" in ids:
        kind = "evidence"
    elif re.search(r"\bgaps?\b|narrow|widen", prompt, re.I) and "gap" in ids:
        kind = "gap"
    elif change and "trend" in ids and not multi:
        kind = "change"
    elif multi and ("compare" in ids or "trend" in ids):
        kind = "compare"
    elif vis.get("level") == "read" and "keystat" in ids:
        kind = "lookup"
    else:
        kind = "default"
    lead, spans = _LAYOUTS[kind]
    lead = [hero["id"] if x == "@hero" and hero else x for x in lead]
    spans = {(hero["id"] if k == "@hero" and hero else k): v for k, v in spans.items()}
    rank = {tid: i for i, tid in enumerate(lead)}
    tail = ("grow", "methods", "followups")
    tiles.sort(key=lambda t: (rank.get(t["id"], 100 + (50 if t["id"] in tail else 0)), ))
    ans = next((t for t in tiles if t["id"] == "answer"), None)
    long = max(len(ans["props"].get("plain", "")), len(ans["props"].get("technical", ""))) if ans else 0
    tall = bool(ans and (long > 480 or ans["props"].get("context") or len(ans["supports"]) > 3))
    for t in tiles:
        span = list(spans.get(t["id"]) or _default_span(t, q))
        if t["id"] == "answer" and "keystat" not in ids and span[0] == 3:
            span[0] = 4
        if t["id"] in ("answer", "keystat") and tall and span[1] == 1:
            span[1] = 2  # a long answer: answer and key figure share a taller band
        t["span"] = span
        t["hero"] = t["id"] == (lead[2] if kind in ("default", "coach", "compare", "evidence", "rank") and len(lead) > 2 else
                                {"gap": "gap", "change": "trend", "lookup": "keystat", "explain": "answer"}.get(kind))
    return {"kind": kind, "why": _LAYOUT_WHY[kind]}


def _literal_group(prompt):
    """A student-group variable whose values are named in the prompt ('boys and girls' -> GENDER)."""
    best, best_n = None, 0
    for var in C.GROUP_WORDS:
        codes = _named_group_words(prompt, var)
        if var == "UTOL4" and len(codes) < 2 and not re.search(r"\brural|suburb", prompt, re.I):
            continue  # 'city' alone is usually a place name
        if len(codes) > best_n:
            best, best_n = var, len(codes)
    return best


def _named_group_words(prompt, variable, skip_city=False):
    """Group codes named in the prompt, in prompt order (e.g. 'Black and White' -> ['2', '1'])."""
    text, found = prompt.lower(), []
    words = sorted(((w, code) for code, ws in C.GROUP_WORDS.get(variable, {}).items() for w in ws
                    if not (skip_city and w == "city")), key=lambda x: -len(x[0]))
    masked = text
    for w, code in words:
        for m in re.finditer(r"\b" + re.escape(w) + r"\b", masked):
            found.append((m.start(), code))
            masked = masked[:m.start()] + "#" * len(w) + masked[m.end():]
    out = []
    for _, code in sorted(found):
        if code not in out:
            out.append(code)
    return out


def _prob_props(q, d):
    """Estimates with standard errors, for client-side Bayesian views and simulations.

    With a flat prior and NAEP's normal sampling approximation, each estimate's posterior is
    Normal(estimate, SE^2). Pairwise and rank probabilities assume independent samples.
    """
    L, R = q["latest"], q["ref"]
    if q["group"] != "TOTAL":
        rows, key, lab = d.get("groups", []), "group", "group_label"
    else:
        rows, key, lab = d["total"], "juris", "juris_label"
    items = {}
    for r in rows:
        it = items.setdefault(r[key], {"key": r[key], "label": r[lab]})
        if r["year"] == L:
            it.update(est=r["value"], se=r.get("se"))
        if r["year"] == R:
            it.update(ref_est=r["value"], ref_se=r.get("se"))
    pool_rows, pool_kind = (d.get("districts"), "districts") if q["focus"] in C.DISTRICTS else (d.get("map"), "states")
    pool = [{"key": r["juris"], "label": r["juris_label"], "est": r["value"], "se": r.get("se")}
            for r in (pool_rows or []) if r["year"] == L and r["value"] is not None and r.get("se")
            and (r["juris"] in C.STATES or r["juris"] in C.DISTRICTS)]
    focus_key = q["focus"] if q["group"] == "TOTAL" else (q.get("named_groups") or [None])[0] or next(iter(items), None)
    trend = [{"year": r["year"], "est": r["value"], "se": r.get("se")} for r in sorted(rows, key=lambda r: r["year"])
             if r[key] == focus_key and r["year"] in q["years"]]
    target = next((t["est"] for t in trend if t["year"] == 2019), None)
    # for a question about who is top, the places nearest the focus are the real rivals, not just the nation
    rank_q = q["intent"] == "rank" or "ranking" in q.get("misconceptions", []) or bool(_LIT_CUES["ranking"].search(q.get("prompt", "")))
    fe = (items.get(focus_key) or {}).get("est")
    rivals = sorted((r for r in pool if r["key"] not in items and r["key"] != focus_key), key=lambda r: abs(r["est"] - fe))[:3] \
        if rank_q and fe is not None else []
    return {"latest": L, "ref": R, "focus": focus_key, "items": [i for i in items.values() if i.get("est") is not None],
            "rivals": rivals, "asks_change": q["intent"] == "trend" or bool(q.get("band_on")),
            "pool": pool, "pool_kind": pool_kind, "trend": trend, "target_year": 2019 if target else None, "target": target,
            "cycle_years": 2, "dimension": "groups" if q["group"] != "TOTAL" else "places"}


def _gap_props(q, d):
    """Gap between two groups (or places) in each year, with the API's test of whether it changed."""
    a, b = q["gap_pair"]
    tests = d.get("gap", {})
    L = q["latest"]
    if q["group"] != "TOTAL":
        vals = {(r["group"], r["year"]): r["value"] for r in d.get("groups", [])}
        ses = {(r["group"], r["year"]): r.get("se") for r in d.get("groups", [])}
        labels = {r["group"]: r["group_label"] for r in d.get("groups", [])}
        dim = "groups"
    else:
        vals = {(r["juris"], r["year"]): r["value"] for r in d["total"]}
        ses = {(r["juris"], r["year"]): r.get("se") for r in d["total"]}
        labels = {j: C.JURIS.get(j, j) for j in (a, b)}
        dim = "places"
    # orient so the gap is positive in the latest year (a = higher group)
    if vals.get((a, L)) is not None and vals.get((b, L)) is not None and vals[(a, L)] < vals[(b, L)]:
        a, b = b, a
        flip = True
    else:
        flip = False
    pts = []
    for y in q["years"]:
        va, vb = vals.get((a, y)), vals.get((b, y))
        gap = None if va is None or vb is None else va - vb
        t = tests.get(y)
        sig = None
        if t and y != L:
            if dim == "groups":
                sig = t["sig"]
            else:
                # change in (focus - other); re-express against the oriented gap
                raw = t["sig_raw"]
                if raw == "ns":
                    sig = "ns"
                else:
                    larger = (raw == "higher") != flip  # oriented gap larger in latest year?
                    sig = "wider" if larger else "narrower"
        sa, sb = ses.get((a, y)), ses.get((b, y))
        # the gap's standard error from both groups' (treated as independent samples): for the margin drawn in the
        # advanced view; whether the gap changed still comes from NAEP's own test above
        gse = math.sqrt(sa ** 2 + sb ** 2) if sa and sb else None
        pts.append({"year": y, "a": va, "b": vb, "gap": gap, "gap_se": gse, "latest_vs": sig})
    # A significant change is "wider" or "narrower" by size, so a gap that flips sign isn't called wider.
    g_latest = next((p["gap"] for p in pts if p["year"] == L), None)
    for p in pts:
        if p["latest_vs"] in ("wider", "narrower") and g_latest is not None and p["gap"] is not None:
            p["latest_vs"] = "wider" if abs(g_latest) > abs(p["gap"]) else "narrower"
    ref = q["ref"]
    now = next((p for p in pts if p["year"] == L), {})
    then = next((p for p in pts if p["year"] == ref), {})
    return {"dimension": dim, "a": {"key": a, "label": labels.get(a, a)}, "b": {"key": b, "label": labels.get(b, b)},
            "points": pts, "latest": L, "ref": ref,
            "headline": {"now": now.get("gap"), "then": then.get("gap"), "sig": then.get("latest_vs")},
            "place": C.JURIS.get(q["focus"]) if dim == "groups" else None}


def _restates(a, b):
    wa, wb = set(re.findall(r"[a-z]+", a.lower())), set(re.findall(r"[a-z]+", b.lower()))
    return len(wa & wb) / max(1, min(len(wa), len(wb))) > 0.6


def _fill(text, q):
    s = C.SUBJECTS[q["subject"]]
    others = [k for k in ("math", "reading") if k != q["subject"]]
    other_grades = [gr for gr in s["years"] if gr != q["grade"]]
    return text.format(place=C.JURIS.get(q["focus"]) if (q["focus"] in C.STATES or q["focus"] in C.DISTRICTS) else "the nation",
                       subject=s["label"], grade=q["grade"],
                       other_grade=(other_grades[0] if other_grades else q["grade"]),
                       other_subject=C.SUBJECTS[others[0]]["label"] if others else "reading")


# --------------------------------------------------------------------------- answer text (templated, data-bound)

def _meaning(q, fl):
    """What the number means, beside it (an explanation next to the score helped parents most: REL 2021-101)."""
    v = next((x for x in fl if x["id"] == "value"), None)
    if not v:
        return None
    if v.get("cuts"):
        b, p = v["cuts"]
        return (f"On this scale, NAEP Basic starts at {b} and Proficient at {p} for grade {q['grade']} "
                f"{C.SUBJECTS[q['subject']]['label'].lower()}.")
    return {"proficient": "NAEP Proficient means solid performance on challenging material. It is not the same as grade level.",
            "advanced": "NAEP Advanced means superior performance, beyond Proficient.",
            "basic": "NAEP Basic means partial mastery of the knowledge and skills for this grade.",
            "below": "Below NAEP Basic means not yet showing partial mastery of this grade's knowledge and skills."}.get(q["stat"])


def _checked(fl):
    t = F.tally(fl)
    if not t["tested"]:
        return None
    n, k = t["tested"], t["significant"]
    tail = f"{k} {'is' if k == 1 else 'are'} measurable." if k else "none is measurable."
    return f"Checked {n} comparison{'s' if n != 1 else ''} with NAEP's significance tests: {tail}"


def _summary(q, d, facts, technical):
    stat = C.STATS[q["stat"]]
    subj = C.SUBJECTS[q["subject"]]["label"]
    who = {4: "4th graders", 8: "8th graders", 12: "12th graders"}[q["grade"]]
    place = C.JURIS.get(q["focus"])
    where = ("in the nation's public schools" if q["focus"] == "NP" else "nationally" if q["focus"] == "NT"
             else "in large-city public schools" if q["focus"] == "NL"
             else f"in the {place}" if q["focus"] == "DC" else f"in {place}")
    L, R = q["latest"], q["ref"]
    v, rv, sig = facts["_latest"], facts["_ref"], facts["_sig"]
    if v is None:
        return f"Results {where} in {L} did not meet reporting standards (‡)."
    is_pct = stat["unit"] == "%"
    level = stat["label"][0].lower() + stat["label"][1:]
    if technical:
        s = (f"In {L}, the percentage of grade {q['grade']} students {where} {level} in {subj} was {_fmt(v, q['stat'], True)}"
             if is_pct else f"In {L}, the average {subj} scale score for grade {q['grade']} students {where} was {_fmt(v, q['stat'], True)}")
    else:
        s = (f"In {L}, {_fmt(v, q['stat'])} of {who} {where} scored {level} in {subj}"
             if is_pct else f"In {L}, {who} {where} scored {_fmt(v, q['stat'])} on average in {subj}")
    if rv is not None and R != L:
        if sig == "higher":
            s += f", {'significantly ' if technical else ''}higher than in {R} ({_fmt(rv, q['stat'], technical)})"
        elif sig == "lower":
            s += f", {'significantly ' if technical else ''}lower than in {R} ({_fmt(rv, q['stat'], technical)})"
        elif sig == "ns":
            plain_ns = "not a measurable change from" if q.get("arm") == "new" else "about the same as"
            s += f", {'not significantly different from' if technical else plain_ns} {R} ({_fmt(rv, q['stat'], technical)})"
        else:
            s += f"; in {R} it was {_fmt(rv, q['stat'], technical)}"
    s += "."
    # one comparison sentence
    if q["group"] == "TOTAL" and len(q["juris"]) > 1:
        other = q["juris"][1]
        ov = next((r["value"] for r in d["total"] if r["juris"] == other and r["year"] == L), None)
        sj = d.get("sig_juris", {}).get((q["focus"], other))
        oname = "large cities" if other == "NL" else "the nation" if other in C.NATIONAL else C.JURIS[other]
        if ov is not None:
            if sj in ("higher", "lower"):
                s += f" That was {'significantly ' if technical else ''}{sj} than {oname} ({_fmt(ov, q['stat'], technical)})."
            elif sj == "ns":
                s += f" That was {'not significantly different from' if technical else 'not measurably different from'} {oname} ({_fmt(ov, q['stat'], technical)})."
            else:
                s += f" {oname[0].upper() + oname[1:]}: {_fmt(ov, q['stat'], technical)}."
    if d.get("pct_p10") and _SPREAD.search(q.get("prompt", "")):
        pv = {(pc, r["year"]): r["value"] for pc in ("p10", "p90") for r in d.get(f"pct_{pc}", []) if r["juris"] == q["focus"]}
        if all(pv.get((pc, y)) is not None for pc in ("p10", "p90") for y in (L, R)) and R != L:
            d10, d90 = pv[("p10", L)] - pv[("p10", R)], pv[("p90", L)] - pv[("p90", R)]
            s += (f" Since {R}, the lowest-performing students (10th percentile) {'gained' if d10 >= 0 else 'lost'} {abs(d10):.0f} points"
                  f" and the highest-performing (90th percentile) {'gained' if d90 >= 0 else 'lost'} {abs(d90):.0f}"
                  f" (these percentile changes aren't tested here).")
    if (d.get("districts") and _DISTRICT_WORDS.search(q.get("prompt", "")) and q["focus"] not in C.DISTRICTS
            and q["focus"] not in C.STATES):
        st = [r for r in d["districts"] if r["juris"] in C.DISTRICTS and r["value"] is not None and r["year"] == L]
        if st:
            hi, lo = max(st, key=lambda r: r["value"]), min(st, key=lambda r: r["value"])
            s += (f" Among the {len(st)} urban districts reporting, {hi['juris_label']} had the highest result ({_fmt(hi['value'], q['stat'], technical)}) and "
                  f"{lo['juris_label']} the lowest ({_fmt(lo['value'], q['stat'], technical)}); districts close to each other may not differ significantly.")
        return s
    if d.get("map") and q["focus"] not in C.STATES and q["focus"] not in C.DISTRICTS and q["intent"] in ("rank", "compare", "status"):
        st = [r for r in d["map"] if r["juris"] in C.STATES and r["value"] is not None and r["year"] == L]
        if st:
            hi, lo = max(st, key=lambda r: r["value"]), min(st, key=lambda r: r["value"])
            s += (f" Among states, {hi['juris_label']} had the highest result ({_fmt(hi['value'], q['stat'], technical)}) and "
                  f"{lo['juris_label']} the lowest ({_fmt(lo['value'], q['stat'], technical)}); states close to each other may not differ significantly.")
    if q["group"] != "TOTAL":
        named = q.get("named_groups", [])
        gv = {(r["group"], r["year"]): r for r in d.get("groups", [])}
        if len(named) >= 2 and all(gv.get((g, y), {}).get("value") is not None for g in named[:2] for y in (L, R)):
            a_, b_ = sorted(named[:2], key=lambda g: -gv[(g, L)]["value"])
            gap_now = gv[(a_, L)]["value"] - gv[(b_, L)]["value"]
            gap_then = gv[(a_, R)]["value"] - gv[(b_, R)]["value"]
            la, lb = gv[(a_, L)]["group_label"], gv[(b_, L)]["group_label"]
            if q["group"] in ("GENDER", "UTOL4"):
                la, lb = la.lower(), lb.lower()
            unit = " points" if not is_pct else " percentage points"
            # each group's own result first, then the gap: a gap alone hides where each group stands
            each = (f" In {L}, {la} students {'scored' if not is_pct else 'were at'} {_fmt(gv[(a_, L)]['value'], q['stat'], technical)} "
                    f"and {lb} students {_fmt(gv[(b_, L)]['value'], q['stat'], technical)}.")
            t = d.get("gap", {}).get(R)
            if t:
                verdict = {"wider": "significantly wider than", "narrower": "significantly narrower than",
                           "ns": "not significantly different from" if technical else "not a measurable change from"}[t["sig"]]
                return s + each + f" The gap was {gap_now:.0f}{unit}, {verdict} {gap_then:.0f} in {R}."
            return s + each + (f" The gap was {gap_now:.0f}{unit}, compared with {gap_then:.0f} in {R}"
                               f"{' (whether the gap itself changed significantly is not tested here)' if technical else ''}.")
        latest = [r for r in d.get("groups", []) if r["year"] == L and r["value"] is not None]
        if len(latest) >= 2:
            hi, lo = max(latest, key=lambda r: r["value"]), min(latest, key=lambda r: r["value"])
            s += (f" By {C.GROUPS[q['group']]['label'].lower()}, results ranged from {_fmt(lo['value'], q['stat'], technical)} "
                  f"({lo['group_label']}) to {_fmt(hi['value'], q['stat'], technical)} ({hi['group_label']}).")
    return s


# =========================================================================== engine comparison

def compare(prompt, engines=("von", "d1")):
    """Run the whole pipeline once per engine and summarize where they disagree."""
    with ThreadPoolExecutor(max_workers=len(engines)) as ex:
        specs = dict(zip(engines, ex.map(lambda e: compose(prompt, engine=e), engines)))
    a, b = (specs[e] for e in engines)
    if a.get("offtopic") or b.get("offtopic"):
        return {"prompt": prompt, "engines": list(engines), "specs": specs, "rows": [], "agreement": None, "questions": 0,
                "mean_noul_gap": None, "ms": {e: specs[e]["trace"]["decide_ms"] for e in engines}}
    rows = []

    def add(group, label, va, vb):
        rows.append({"group": group, "decision": label, "a": va, "b": vb, "agree": va == vb})

    for k in ("subject", "grade", "statistic", "group", "places", "years", "intent"):
        add("Understood as", k, a["query"][k], b["query"][k])
    add("Statistical literacy", "level", a["literacy"]["level"], b["literacy"]["level"])
    add("Statistical literacy", "support", a["literacy"]["support"], b["literacy"]["support"])
    add("Statistical literacy", "misconceptions", [m["label"] for m in a["literacy"]["misconceptions"]] or "none",
        [m["label"] for m in b["literacy"]["misconceptions"]] or "none")
    ta = {t["id"]: t for t in a["tiles"]}
    tb = {t["id"]: t for t in b["tiles"]}
    for tid in C.TILES:
        if C.TILES[tid].get("always"):
            continue
        add("Tiles", C.TILES[tid]["title"], tid in ta, tid in tb)
    for tid in ta.keys() & tb.keys():
        if len(C.TILES[tid]["presets"]) > 1:
            add("Views", C.TILES[tid]["title"], ta[tid]["preset"], tb[tid]["preset"])
    sa = {c["id"] for t in a["tiles"] for c in t["supports"]}
    sb = {c["id"] for t in b["tiles"] for c in t["supports"]}
    for sid in sorted(sa | sb):
        add("Interpretive supports", C.SUPPORTS[sid]["title"], sid in sa, sid in sb)

    # raw agreement over every question both engines answered
    ra, rb = a["trace"]["answers"], b["trace"]["answers"]
    same, diffs = 0, []
    for k in ra.keys() & rb.keys():
        x, y = ra[k], rb[k]
        if isinstance(x["value"], (int, float)) and isinstance(y["value"], (int, float)) and not k.startswith(("expertise",)):
            same += (x["value"] >= 0.5) == (y["value"] >= 0.5)
            diffs.append(abs(x["value"] - y["value"]))
        else:
            same += x["value"] == y["value"]
    n = len(ra.keys() & rb.keys())
    return {
        "prompt": prompt, "engines": list(engines), "specs": specs, "rows": rows,
        "agreement": round(same / max(1, n), 3), "questions": n,
        "mean_noul_gap": round(sum(diffs) / max(1, len(diffs)), 3),
        "ms": {e: specs[e]["trace"]["decide_ms"] for e in engines},
    }
