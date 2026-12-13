"""
The fixed catalog the decision model chooses from.

Nothing in here is generated. Every tile, preset, interpretive support,
methods link and follow-up is written by a person; the decision model only
scores how relevant each one is to the question. Descriptions are written
for the model to read, so keep them plain and distinct from each other.
"""

# --------------------------------------------------------------------------
# NAEP vocabulary (codes are the NAEP Data Service API's own)
# --------------------------------------------------------------------------

MAIN_YEARS = [2003, 2005, 2007, 2009, 2011, 2013, 2015, 2017, 2019, 2022, 2024]

SUBJECTS = {
    "math": {
        "label": "mathematics", "api": "mathematics",
        "desc": "Mathematics: math, numbers, algebra, geometry, arithmetic",
        "scale": {4: "MRPCM", 8: "MRPCM", 12: "MWPCM"},
        "years": {4: MAIN_YEARS, 8: MAIN_YEARS, 12: [2005, 2009, 2013, 2015, 2019, 2024]},
        "state_grades": [4, 8],
    },
    "reading": {
        "label": "reading", "api": "reading",
        "desc": "Reading: reading comprehension, literacy, understanding texts",
        "scale": {4: "RRPCM", 8: "RRPCM", 12: "RRPCM"},
        "years": {4: MAIN_YEARS, 8: MAIN_YEARS, 12: [2005, 2009, 2013, 2015, 2019, 2024]},
        "state_grades": [4, 8],
    },
    "science": {
        "label": "science", "api": "science",
        "desc": "Science: physical, life and earth science",
        "scale": {4: "SRPUV", 8: "SRPUV", 12: "SRPUV"},
        "years": {4: [2009, 2015, 2019], 8: [2009, 2011, 2015, 2019, 2024], 12: [2009, 2015, 2019]},
        "state_grades": [],
    },
    "history": {
        "label": "U.S. history", "api": "history",
        "desc": "U.S. history: American history, the past, historical events",
        "scale": {8: "HRPCM"},
        "years": {8: [2014, 2018, 2022]},
        "state_grades": [],
    },
    "civics": {
        "label": "civics", "api": "civics",
        "desc": "Civics: government, citizenship, democracy, the Constitution",
        "scale": {8: "CIVRP"},
        "years": {8: [2014, 2018, 2022]},
        "state_grades": [],
    },
}

STATS = {
    "mean":       {"code": "MN:MN",  "label": "Average scale score",          "short": "Average score", "unit": "",
                   "desc": "Average score, how well students did overall, scores"},
    "proficient": {"code": "ALC:AP", "label": "At or above NAEP Proficient",  "short": "% at or above Proficient", "unit": "%",
                   "desc": "Percentage of students at or above Proficient, share proficient, percent proficient"},
    "basic":      {"code": "ALC:AB", "label": "At or above NAEP Basic",       "short": "% at or above Basic", "unit": "%",
                   "desc": "Percentage of students at or above Basic, share with at least partial mastery"},
    "below":      {"code": "ALC:BB", "label": "Below NAEP Basic",             "short": "% below Basic", "unit": "%",
                   "desc": "Percentage of students below Basic, students struggling, falling behind"},
    "advanced":   {"code": "ALC:AD", "label": "At NAEP Advanced",             "short": "% at Advanced", "unit": "%",
                   "desc": "Percentage of students at Advanced, top performers, high achievers"},
}

PERCENTILES = {"p10": "PC:P1", "p25": "PC:P2", "p50": "PC:P5", "p75": "PC:P7", "p90": "PC:P9"}

# Literal words that name a group value in a prompt, and the default pair for a gap.
GROUP_WORDS = {
    "SDRACE": {"1": ["white"], "2": ["black", "african american"], "3": ["hispanic", "latino", "latina", "latinx"],
               "4": ["asian", "pacific islander"], "5": ["american indian", "alaska native", "native american"], "6": ["two or more", "multiracial"]},
    "GENDER": {"1": ["male", "boys", "boy", "men"], "2": ["female", "girls", "girl", "women"]},
    "SLUNCH3": {"1": ["eligible", "low-income", "low income", "poverty", "disadvantaged", "income gap", "poor kids", "poor students",
                      "poor children", "poor families", "poor and rich", "rich and poor"],
                "2": ["not eligible", "higher-income", "higher income", "affluent", "wealthier", "wealthy", "rich kids", "rich students", "rich families"]},
    "IEP": {"1": ["with disabilities", "disability", "disabled", "iep"], "2": ["without disabilities", "not identified"]},
    "LEP": {"1": ["english learners", "english learner", "ell"], "2": ["non-english learners", "not english learners", "native english"]},
    "UTOL4": {"1": ["city", "urban"], "2": ["suburb", "suburban"], "3": ["town"], "4": ["rural"]},
}
GAP_DEFAULT = {"SDRACE": ["1", "2"], "GENDER": ["1", "2"], "SLUNCH3": ["2", "1"], "IEP": ["2", "1"], "LEP": ["2", "1"], "UTOL4": ["2", "4"]}

GROUPS = {
    "TOTAL":   {"label": "All students", "desc": "All students together, no breakdown by student group"},
    "SDRACE":  {"label": "Race/ethnicity", "desc": "Race or ethnicity: White, Black, Hispanic, Asian students"},
    "GENDER":  {"label": "Gender", "desc": "Gender or sex: boys and girls, male and female students"},
    "SLUNCH3": {"label": "School lunch eligibility", "desc": "Family income or poverty: eligible for free or reduced-price school lunch"},
    "IEP":     {"label": "Disability status", "desc": "Students with disabilities, IEP or 504 plan, special education"},
    "LEP":     {"label": "English learner status", "desc": "English learners, English language learners, ELL"},
    "UTOL4":   {"label": "School location", "desc": "School location: city, suburban, town or rural schools"},
}

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
# Trial Urban District Assessment (TUDA) districts. Math and reading, grades 4 and 8.
DISTRICTS = {
    "XQ": "Albuquerque", "XA": "Atlanta", "XU": "Austin", "XM": "Baltimore City", "XB": "Boston",
    "XT": "Charlotte-Mecklenburg", "XC": "Chicago", "XX": "Clark County (NV)", "XV": "Cleveland", "XS": "Dallas",
    "XY": "Denver", "XR": "Detroit", "XW": "District of Columbia (DCPS)", "XE": "Duval County (FL)",
    "XZ": "Fort Worth (TX)", "XF": "Fresno", "XG": "Guilford County (NC)", "XO": "Hillsborough County (FL)",
    "XH": "Houston", "XJ": "Jefferson County (KY)", "XL": "Los Angeles", "XI": "Miami-Dade", "XK": "Milwaukee",
    "XN": "New York City", "XP": "Philadelphia", "XD": "San Diego", "YA": "Shelby County (TN)", "YB": "Orange County (FL)",
}
DISTRICT_ALIASES = {
    "XQ": ["albuquerque"], "XA": ["atlanta"], "XU": ["austin"], "XM": ["baltimore city", "baltimore"], "XB": ["boston"],
    "XT": ["charlotte-mecklenburg", "charlotte"], "XC": ["chicago"], "XX": ["clark county", "las vegas"], "XV": ["cleveland"],
    "XS": ["dallas"], "XY": ["denver"], "XR": ["detroit"], "XW": ["dcps", "dc public schools", "district of columbia public schools"],
    "XE": ["duval county", "duval", "jacksonville"], "XZ": ["fort worth"], "XF": ["fresno"],
    "XG": ["guilford county", "guilford", "greensboro"], "XO": ["hillsborough county", "hillsborough", "tampa"],
    "XH": ["houston"], "XJ": ["jefferson county", "louisville"], "XL": ["los angeles", "lausd", "la unified"],
    "XI": ["miami-dade", "miami dade", "miami"], "XK": ["milwaukee"], "XN": ["new york city", "nyc"],
    "XP": ["philadelphia", "philly"], "XD": ["san diego"], "YA": ["shelby county", "memphis"], "YB": ["orange county", "orlando"],
    "NL": ["large city", "large cities", "big cities", "big city", "large urban districts", "urban districts"],
}
# Cities whose names contain a state but are not TUDA districts; masked so "Kansas City" doesn't mean Kansas.
NOT_PLACES = ["kansas city", "oklahoma city", "jersey city", "iowa city", "carson city", "salt lake city", "atlantic city",
              "virginia beach", "nevada city", "indiana university"]
# Places NAEP doesn't report, recognized like the places it does, so the reply can say so and offer the nearest real
# data (the state, or the nation). Cities: large U.S. cities that are not TUDA districts, with their state; names
# shared by several states' cities (Springfield, Columbia, Portland ME/OR...) are left out.
OTHER_CITIES = {
    "buffalo": "NY", "rochester": "NY", "yonkers": "NY", "syracuse": "NY", "albany": "NY",
    "san jose": "CA", "san francisco": "CA", "sacramento": "CA", "long beach": "CA", "oakland": "CA", "bakersfield": "CA",
    "anaheim": "CA", "santa ana": "CA", "riverside": "CA", "stockton": "CA", "irvine": "CA", "chula vista": "CA",
    "fremont": "CA", "san bernardino": "CA", "modesto": "CA", "oxnard": "CA", "huntington beach": "CA", "santa clarita": "CA",
    "oceanside": "CA", "berkeley": "CA", "san antonio": "TX", "el paso": "TX", "corpus christi": "TX", "plano": "TX",
    "laredo": "TX", "lubbock": "TX", "irving": "TX", "garland": "TX", "frisco": "TX", "mckinney": "TX", "amarillo": "TX",
    "brownsville": "TX", "killeen": "TX", "round rock": "TX", "phoenix": "AZ", "tucson": "AZ", "mesa": "AZ",
    "chandler": "AZ", "scottsdale": "AZ", "tempe": "AZ", "st. petersburg": "FL", "st petersburg": "FL", "hialeah": "FL",
    "tallahassee": "FL", "fort lauderdale": "FL", "gainesville": "FL", "cape coral": "FL", "columbus": "OH",
    "cincinnati": "OH", "toledo": "OH", "akron": "OH", "dayton": "OH", "indianapolis": "IN", "fort wayne": "IN",
    "evansville": "IN", "raleigh": "NC", "durham": "NC", "winston-salem": "NC", "seattle": "WA", "spokane": "WA",
    "tacoma": "WA", "eugene": "OR", "colorado springs": "CO", "henderson": "NV", "reno": "NV", "nashville": "TN",
    "knoxville": "TN", "chattanooga": "TN", "lexington": "KY", "st. louis": "MO", "st louis": "MO", "saint louis": "MO",
    "kansas city": "MO", "minneapolis": "MN", "st. paul": "MN", "st paul": "MN", "saint paul": "MN", "madison": "WI",
    "green bay": "WI", "omaha": "NE", "tulsa": "OK", "oklahoma city": "OK", "wichita": "KS", "overland park": "KS",
    "new orleans": "LA", "baton rouge": "LA", "shreveport": "LA", "birmingham": "AL", "huntsville": "AL",
    "montgomery": "AL", "savannah": "GA", "norfolk": "VA", "chesapeake": "VA", "virginia beach": "VA", "richmond": "VA",
    "pittsburgh": "PA", "allentown": "PA", "newark": "NJ", "jersey city": "NJ", "paterson": "NJ", "trenton": "NJ",
    "camden": "NJ", "atlantic city": "NJ", "worcester": "MA", "lowell": "MA", "hartford": "CT", "new haven": "CT",
    "bridgeport": "CT", "stamford": "CT", "providence": "RI", "grand rapids": "MI", "lansing": "MI", "ann arbor": "MI",
    "flint": "MI", "rockford": "IL", "naperville": "IL", "salt lake city": "UT", "provo": "UT", "boise": "ID",
    "santa fe": "NM", "las cruces": "NM", "honolulu": "HI", "anchorage": "AK", "little rock": "AR", "des moines": "IA",
    "iowa city": "IA", "billings": "MT", "sioux falls": "SD", "fargo": "ND", "cheyenne": "WY", "carson city": "NV",
}
TERRITORIES = ["guam", "u.s. virgin islands", "us virgin islands", "virgin islands", "american samoa",
               "northern mariana islands"]
# "U.S. public schools" reads as a place in a sentence ("higher than U.S. public schools"); NAEP's own name is "National public"
NATIONAL = {"NP": "U.S. public schools", "NT": "Nation", "NL": "Large city"}
JURIS = {**NATIONAL, **STATES, **DISTRICTS}

INTENTS = {
    "trend":      "How results changed over time, whether scores went up or down",
    "compare":    "Comparing two or more places, such as states or a state and the nation",
    "groups":     "Comparing groups of students, gaps between student groups",
    "rank":       "Which states are highest or lowest, rankings across all states",
    "status":     "How students are doing now, the latest result",
    "definition": "What a term, level or method means, how to interpret NAEP",
}

# --------------------------------------------------------------------------
# Tiles. `ask` is the yes/no relevance question; presets are coherent
# configurations, each described for the model; toggles are independent
# yes/no or choice questions asked only to configure an enabled tile.
# --------------------------------------------------------------------------

# What a reader sees in a tool's view menu: a short public name and a one-line purpose for each version. The preset
# descriptions in TILES are written for the decision model and stay there.
VIEWS = {
    "answer": {"plain": ("Plain answer", "In everyday words"), "technical": ("Technical answer", "With statistical wording")},
    "keystat": {"single": ("Latest number", "The most recent result"),
                "change": ("Number and change", "The latest result and its change since an earlier year"),
                "context": ("How big is it?", "The change set against its margin of error, the spread of students and the levels")},
    "trend": {"glance": ("Quick look", "The direction at a glance"),
              "explore": ("Explore years", "Pick a starting year and compare each year with it"),
              "rigorous": ("Measurable change?", "Which changes NAEP's test finds measurable (statistically significant)"),
              "compare": ("Side by side", "Several places or groups on one chart"),
              "slope": ("Start and end", "How much each one changed from the first year to the last"),
              "steps": ("Step by step", "Each change from one assessment to the next, and whether it was real")},
    "compare": {"bars": ("Bars", "The latest results side by side"), "ranked": ("Ranked", "Highest to lowest"),
                "significance": ("Tested differences", "Which differences NAEP finds significant"),
                "dots": ("Dots with margins", "How close the results are, with each margin of error"),
                "difference": ("Difference", "How far each one is above or below the main one")},
    "gap": {"line": ("Gap over time", "The size of the gap in each year"),
            "dumbbell": ("Both groups", "Each group's average, so you can see which one moved"),
            "bars": ("Gap bars", "One bar per year for the size of the gap")},
    "distribution": {"latest": ("Spread", "Low to high performers in the latest year"),
                     "trend": ("Spread over time", "How low, middle and high performers changed"),
                     "change": ("Change by level", "How much each percentile changed since the starting year")},
    "map": {"rank": ("Scores", "Each state shaded by its result"),
            "vs_national": ("Against the nation", "Above, below or not different from the nation"),
            "change": ("Change", "How much each state changed"),
            "vs_state": ("Against one state", "Higher, lower or not different from the state you asked about")},
    "districts": {"rank": ("All districts", "Each district's result with its margin of error"),
                  "vs_large_city": ("Against large cities", "Above or below the large-city average"),
                  "change": ("Change", "How much each district changed")},
    "uncertainty": {"posterior": ("Plausible values", "Where each true score could plausibly be"),
                    "probability": ("Who's higher?", "How likely each one is truly higher than another"),
                    "ranks": ("Rank ranges", "How firmly each place is ranked")},
    "simulate": {"sampling": ("Sampling", "Simulate new samples and see how often the order flips"),
                 "recovery": ("Recovery", "How long a return to an earlier score could take"),
                 "shrinkage": ("Small samples", "How results from small samples get pulled toward the average"),
                 "samplesize": ("Sample size", "Why a bigger sample gives a smaller margin of error")},
    "levels": {"stacked": ("All levels", "Below Basic through Advanced"),
               "proficient_focus": ("At or above Proficient", "The share reaching Proficient"),
               "cuts": ("Where the bars sit", "The Basic and Proficient cut scores across the spread of scores")},
    "who": {"bars": ("Who was tested", "The share of tested students in each group"),
            "within": ("Within groups", "Two places compared group by group, like with like")},
    "table": {"compact": ("Recent years", "Only the latest years"), "full": ("Every year", "With significance markers")},
}


TILES = {
    "answer": {
        "title": "Answer", "always": True, "size": "W",
        "presets": {
            "plain": "A short plain-language answer for a general reader",
            "technical": "A precise answer with statistical wording for an expert reader",
        },
    },
    "keystat": {
        "title": "Key figure", "always": True, "size": "S",
        "presets": {
            "single": "Just the latest number",
            "change": "The latest number and how much it changed since an earlier year",
            "context": "How big the change is, set against its margin of error, the spread of students and the achievement levels",
        },
        "rule_presets": ["context"],
    },
    "trend": {
        "title": "Trend over time", "size": "L",
        "ask": "Would a line chart of results across assessment years help answer this question?",
        "presets": {
            "glance": "A quick sense of direction for a casual reader; simple static line",
            "explore": "The reader wants to look closely at particular years or groups and interact with the chart",
            "rigorous": "The reader cares whether changes are real and statistically significant",
            "compare": "The reader is comparing several places or groups over time",
            "slope": "Just the start and the end: how much each place or group changed",
            "steps": "One bar per step from one assessment to the next, with NAEP's test of each step",
        },
        "rule_presets": ["steps"],
        "toggles": {
            "show_significance": "Does the question hinge on whether a change is real or statistically significant?",
            "annotate_pandemic": "Is the question about recent declines, recovery, or the COVID-19 period?",
        },
    },
    "compare": {
        "title": "Comparison", "size": "M",
        "ask": "Does the question compare places or groups of students with each other?",
        "presets": {
            "bars": "Simple side-by-side bars of the latest results",
            "ranked": "Bars sorted from highest to lowest",
            "significance": "Bars that mark which differences NAEP's test finds measurable",
            "dots": "Dots on one shared scale, for seeing how close results are",
            "difference": "How far each one is above or below the main place or group",
        },
    },
    "gap": {
        "title": "Gap over time", "size": "M",
        "ask": "Does the question ask about a gap between two groups or places, or whether a gap has narrowed or widened?",
        "presets": {
            "line": "A line of the gap's size in each year",
            "dumbbell": "Both results in each year joined by a bar, so the gap is visible",
            "bars": "One bar per year showing how big the gap was",
        },
    },
    "distribution": {
        "title": "Score distribution", "size": "M",
        "ask": "Does the question ask about high or low performers, students at the top or bottom, or how spread out scores are?",
        "presets": {
            "latest": "The spread of scores in the latest year, from the 10th to the 90th percentile",
            "trend": "How low, middle and high performers changed over time",
            "change": "How much each percentile changed since the starting year",
        },
        # chosen by a rule (a question about who fell behind), not offered to the decision model
        "rule_presets": ["change"],
    },
    "map": {
        "title": "All states", "size": "L",
        "ask": "Does the question ask how states rank, or how one state compares with all other states?",
        "presets": {
            "rank": "Shade each state by its result to show highs and lows",
            "vs_national": "Shade each state by how far it is above or below the national result",
            "change": "Shade each state by how much its result changed since an earlier year",
        },
        # "vs_state" (against the state the question names) is added by compose._map_shades when there is one
    },
    "districts": {
        "title": "Urban districts", "size": "M",
        "ask": "Does the question ask about large urban school districts or how big-city schools compare?",
        "presets": {
            "rank": "Every district's latest result with its margin of error, highest to lowest",
            "vs_large_city": "How far each district is above or below the large-city average",
            "change": "How much each district changed since an earlier year",
        },
    },
    "uncertainty": {
        "title": "Uncertainty", "size": "L", "advanced": True,
        "ask": "Does the reader want probabilities, margins of error or how certain the results are?",
        "presets": {
            "posterior": "The plausible range of each result as a probability curve",
            "probability": "The probability that each place or group is higher than each other one",
            "ranks": "How certain a ranking is, by simulating many plausible versions of the results",
        },
    },
    "simulate": {
        "title": "Simulations", "size": "L", "advanced": True,
        "ask": "Would the reader benefit from experimenting with what-if scenarios or simulated samples?",
        "presets": {
            "sampling": "Draw many simulated samples to see how much results could vary by chance",
            "recovery": "What-if: how long recovery would take at different rates of improvement",
            "shrinkage": "How estimates and rankings change when pulled toward the average (empirical Bayes)",
            "samplesize": "Draw samples of students of any size and watch the margin of error shrink as the sample grows",
        },
        "rule_presets": ["samplesize"],
    },
    "who": {
        "title": "Who was tested", "size": "M",
        "ask": "Could differences in which students take the test (poverty, English learners, students with disabilities) matter for this question?",
        "presets": {"bars": "The share of tested students in each group, place by place",
                    "within": "Two places compared within each student group, with NAEP's test of each"},
        "rule_presets": ["within"],
    },
    "levels": {
        "title": "Achievement levels", "size": "M",
        "ask": "Does the question ask about proficiency, achievement levels, or the share of students at Basic, Proficient or Advanced?",
        "presets": {
            "stacked": "The full distribution: below Basic, Basic, Proficient and Advanced",
            "proficient_focus": "Emphasize the share at or above Proficient",
            "cuts": "The Basic and Proficient cut scores drawn across the spread of students' scores",
        },
        "rule_presets": ["cuts"],
    },
    "table": {
        "title": "Data table", "size": "M",
        "ask": "Does the reader want the exact numbers in a table?",
        "presets": {
            "compact": "Only the latest years",
            "full": "Every year, with significance markers",
        },
    },
    "supports": {
        "title": "Reading these results", "size": "M",
        "ask": "Does the reader need help interpreting the results correctly?",
        "presets": {"cards": "Short explanation cards"},
    },
    "methods": {
        "title": "Methods and sources", "size": "S",
        "ask": "Would the reader benefit from links to official methods documentation and data tools?",
        "presets": {"list": "A list of links"},
    },
    "grow": {
        "title": "Next steps", "always": True, "size": "M",
        "presets": {"coach": "A next step for asking sharper data questions"},
    },
    "followups": {
        "title": "Ask next", "always": True, "size": "S",
        "presets": {"chips": "Suggested next questions"},
    },
}

# Which tile a support card is placed in, in order of preference; falls back
# to the "supports" tile. `when` is an eligibility rule over computed facts.
SUPPORTS = {
    "significance": {
        "title": "Statistically significant?",
        "ask": "Could the reader mistake a small or non-significant difference for a real change?",
        "text": "NAEP is a sample, so every result has a margin of error. A difference is only reported as higher or lower when NAEP's test finds it measurable (statistically significant); differences that look large may not be.",
        "attach": ["trend", "compare", "keystat"],
    },
    "suppression": {
        "title": "Why some values are missing (‡)",
        "ask": "Are some results missing or not reported?",
        "text": "‡ means reporting standards were not met: too few students in the sample to produce a reliable estimate.",
        "attach": ["compare", "table", "trend"],
        "when": "has_suppressed",
    },
    "scale_scores": {
        "title": "What a scale score means",
        "ask": "Would the reader need to know what a NAEP scale score is?",
        "text": "Scale scores summarize performance on a subject-specific scale. Compare them across years within the same subject and grade, not across subjects.",
        "attach": ["keystat", "trend"],
        "when": "stat_is_mean",
    },
    "achievement_levels": {
        "title": "Basic, Proficient, Advanced",
        "ask": "Is the question about proficiency or achievement levels?",
        "text": "NAEP achievement levels describe what students should know and be able to do. NAEP Proficient means solid academic performance on challenging material; it is not the same as performing at grade level.",
        "attach": ["levels", "keystat"],
    },
    "pandemic": {
        "title": "The 2022 assessment",
        "ask": "Is the question about recent declines, recovery, or the pandemic period?",
        "text": "2022 was the first NAEP assessment after COVID-19 school disruptions. NAEP describes how results changed; it does not by itself explain why.",
        "attach": ["trend"],
        "when": "spans_2022",
    },
    "causation": {
        "title": "What NAEP can't tell you",
        "ask": "Does the question ask why results differ, or what caused a change?",
        "text": "NAEP shows what students know, not why. Differences between states, groups or years do not by themselves identify causes such as policies or programs.",
        "attach": ["answer"],
    },
    "state_comparisons": {
        "title": "Comparing states fairly",
        "ask": "Does the question compare states with each other?",
        "text": "States differ in student populations and in how many students with disabilities and English learners are included. Check NAEP's test before calling one state ahead of another.",
        "attach": ["compare", "map"],
        "when": "multi_state",
    },
    "group_gaps": {
        "title": "Reading group differences",
        "ask": "Does the question compare groups of students, such as by race, income or gender?",
        "text": "Group results are averages. They describe groups, not individual students, and reflect many factors inside and outside school.",
        "attach": ["compare", "trend"],
        "when": "has_groups",
    },
    "digital_transition": {
        "title": "Paper to digital in 2017",
        "ask": "Does the question span a long period of years?",
        "text": "Mathematics and reading moved from paper to digital assessment in 2017. NCES ran both modes side by side so trends stay comparable.",
        "attach": ["trend"],
        "when": "spans_2017_digital",
    },
    "grade12_national": {
        "title": "Grade 12 is national only",
        "ask": "Does the question ask about high school seniors in a particular state?",
        "text": "Grade 12 results are reported for the nation, not individual states, so this shows national results.",
        "attach": ["answer"],
        "when": "grade12_state_requested",
    },
    "districts_large_city": {
        "title": "Comparing districts",
        "ask": "Does the question ask about a large city school district?",
        "text": "TUDA districts are large urban districts invited to volunteer based on size and student demographics. NAEP compares them with \"large city\" schools (public schools in principal cities of 250,000 or more), which serve similar students, as well as with the nation.",
        "attach": ["districts", "compare", "answer"],
        "when": "has_districts",
    },
    "district_joined": {
        "title": "Joined NAEP later",
        "ask": "Does the question ask about a district's long-term trend?",
        "text": "Districts joined the Trial Urban District Assessment in different years, so a district's trend starts when it began participating.",
        "attach": ["trend", "answer"],
        "when": "district_joined_late",
    },
    "individual_results": {
        "title": "NAEP reports groups, not schools",
        "ask": "Does the question ask about individual students, teachers or schools?",
        "text": "NAEP reports results for the nation, states, some large districts and student groups. It never reports scores for individual students, teachers or schools.",
        "attach": ["answer"],
        "misconception": "individual",
    },
    "rank_uncertainty": {
        "title": "Rankings are uncertain",
        "ask": "Does the question ask which place is best or worst, or treat rankings as exact?",
        "text": "Places a few points apart often aren't statistically different, so a rank like \"#3\" is less certain than it looks. The ranks view of the Uncertainty tool shows how often each place lands at each rank.",
        "attach": ["map", "districts", "compare"],
        "misconception": "ranking",
    },
    "cross_subject": {
        "title": "Don't compare across subjects",
        "ask": "Does the question compare scores across different subjects?",
        "text": "Each subject has its own scale, so a reading score of 260 and a math score of 270 can't be compared directly. Compare changes over time or achievement levels instead.",
        "attach": ["answer", "keystat"],
        "misconception": "cross_subject",
    },
    "cohort": {
        "title": "Different students each time",
        "ask": "Does the question assume NAEP follows the same students over time?",
        "text": "NAEP tests a new sample of students each time. The 8th graders tested in 2024 are not the 4th graders of 2019 retested, so a change shows how this year's students compare with earlier students, not how much any student learned.",
        "attach": ["answer", "trend"],
        "misconception": "cohort",
    },
    "cross_grade": {
        "title": "Grade results aren't years of learning",
        "ask": "Does the question read differences between grades as growth or as a grade level?",
        "text": "Each grade's results describe different students measured against that grade's framework. The gap between 4th and 8th grade averages is not a measure of growth, and NAEP scores don't translate into claims like \"reading at an 8th grade level.\"",
        "attach": ["answer", "keystat"],
        "misconception": "cross_grade",
    },
    "state_test": {
        "title": "NAEP isn't your state test",
        "ask": "Does the question compare NAEP with a state's own test?",
        "text": "Each state writes its own test and sets its own cut score for \"proficient\", usually lower than NAEP's. Percent proficient on a state test and on NAEP measure different things, so a gap between them doesn't mean either one is wrong.",
        "attach": ["answer", "keystat", "levels"],
        "misconception": "state_test",
    },
    "pct_change": {
        "title": "Percent above a cut point",
        "ask": "Does the question compare changes in percent proficient?",
        "text": "The share of students above a cut point depends on how many sit just below it. The same rise in scores can move percent proficient by 1 point in one state and 3 in another, so compare average scores, or check whether each change is statistically significant.",
        "attach": ["levels", "answer", "keystat"],
        "misconception": "pct_change",
    },
    "composition": {
        "title": "Who is tested shapes the average",
        "ask": "Does the question credit or blame a place without considering which students are tested?",
        "text": "States differ in student poverty, English learners, students with disabilities, exclusion rates and grade retention. Raw averages mix those differences with school quality; demographically adjusted comparisons, such as the Urban Institute's, can rank states very differently.",
        "attach": ["map", "compare", "answer"],
        "misconception": "composition",
    },
    "lt_vs_main": {
        "title": "The long-term trend is a different test",
        "text": "The long-term trend assessment tests 9-, 13- and 17-year-olds with largely the same questions since the early 1970s, on its own scale and without achievement levels such as Proficient. Main NAEP tests grades 4, 8 and 12 with frameworks that are updated over time. Their scores and levels can't be mixed.",
        "attach": ["answer", "trend"], "misconception": "lt_vs_main",
    },
    "trend_break": {
        "title": "Where the trend line breaks",
        "text": "NAEP keeps trend lines comparable when it can, as it did when reading and math moved from paper to tablets in 2017, but some changes start a new line: science's 2009 framework began a new trend, and writing results from the 2011 computer-based assessment can't be compared with earlier paper-based writing. Compare only within one trend line.",
        "attach": ["trend", "answer"], "misconception": "trend_break",
    },
    "gap_direction": {
        "title": "Which group moved?",
        "text": "A gap can narrow because the lower-scoring group improved or because the higher-scoring group declined. Check each group's own trend before calling a narrower gap good news.",
        "attach": ["gap", "trend", "answer"], "misconception": "gap_direction",
    },
    "average_spread": {
        "title": "Averages hide the spread",
        "text": "An average can hold steady while the lowest-scoring students fall and the highest-scoring rise. Percentiles show how students at different points of the distribution moved.",
        "attach": ["distribution", "trend", "answer"], "misconception": "average_spread",
    },
    "simpson": {
        "title": "Overall and group trends can differ",
        "text": "When the mix of students changes, the overall average can move differently from every group's average (Simpson's paradox). Look at the groups as well as the total before concluding that everyone improved or declined.",
        "attach": ["compare", "trend", "answer"], "misconception": "simpson",
    },
    "national_only": {
        "title": "National results only",
        "ask": "Does the question ask about a particular state?",
        "text": "State results for this subject and grade aren't part of this demo, so this shows national results. The NAEP Data Explorer has more.",
        "attach": ["answer"],
        "when": "state_unavailable",
    },
}

METHODS_LINKS = {
    "nde": {"title": "NAEP Data Explorer", "url": "https://www.nationsreportcard.gov/ndecore",
            "ask": "Would the reader want to build their own tables or run their own significance tests?"},
    "statsig": {"title": "Guide: statistical significance", "url": "https://nces.ed.gov/nationsreportcard/guides/statsig.aspx",
                "ask": "Is the reader unsure whether differences are meaningful?"},
    "achieve": {"title": "About achievement levels", "url": "https://nces.ed.gov/nationsreportcard/about/achieve.aspx",
                "ask": "Is the question about proficiency or achievement levels?"},
    "scale": {"title": "About scale scores", "url": "https://nces.ed.gov/nationsreportcard/scale_scores/",
              "ask": "Is the question about average scores?"},
    "glossary": {"title": "NAEP glossary", "url": "https://nces.ed.gov/nationsreportcard/glossary.aspx",
                 "ask": "Does the question use or ask about a technical term?"},
    "sampling": {"title": "How schools and students are selected", "url": "https://nces.ed.gov/nationsreportcard/assessment_process/selection.aspx",
                 "ask": "Does the question ask how NAEP works or who takes it?"},
    "inclusion": {"title": "Including students with disabilities and English learners", "url": "https://nces.ed.gov/nationsreportcard/about/inclusion.aspx",
                  "ask": "Does the question involve students with disabilities, English learners, or comparing states?"},
    "state_about": {"title": "About NAEP state results", "url": "https://nces.ed.gov/nationsreportcard/about/state.aspx",
                    "ask": "Does the question focus on a particular state?"},
    "tuda": {"title": "About the Trial Urban District Assessment", "url": "https://nces.ed.gov/nationsreportcard/tuda/",
             "ask": "Does the question ask about a city school district?"},
    "district_profiles": {"title": "District profiles", "url": "https://www.nationsreportcard.gov/profiles/districtprofile",
                          "ask": "Does the question focus on a particular school district?"},
    "profiles": {"title": "State profiles", "url": "https://www.nationsreportcard.gov/profiles/stateprofile",
                 "ask": "Does the question focus on a particular state?"},
    "gaps": {"title": "Achievement gap dashboard", "url": "https://www.nationsreportcard.gov/dashboards/achievement_gaps.aspx",
             "ask": "Is the question about gaps between groups of students?"},
    "rc_math": {"title": "2024 Mathematics Report Card", "url": "https://www.nationsreportcard.gov/reports/mathematics/2024/g4_8/",
                "ask": "Is the question about recent mathematics results?"},
    "rc_reading": {"title": "2024 Reading Report Card", "url": "https://www.nationsreportcard.gov/reports/reading/2024/g4_8/",
                   "ask": "Is the question about recent reading results?"},
    "infer": {"title": "Technical documentation: drawing inferences", "url": "https://nces.ed.gov/nationsreportcard/tdw/analysis/infer.aspx",
              "ask": "Is the reader an expert or researcher who wants statistical methods detail?"},
    "api": {"title": "NAEP Data Service API", "url": "https://www.nationsreportcard.gov/api_documentation.aspx",
            "ask": "Is the reader a researcher or developer who wants raw data?"},
    "timeline": {"title": "NAEP assessment schedule", "url": "https://nces.ed.gov/nationsreportcard/about/timeline.aspx",
                 "ask": "Does the question ask when subjects were assessed or about missing years?"},
}

# Link eligibility rules (over computed facts); links without one are always eligible.
LINK_RULES = {
    "rc_math": "subject_math", "rc_reading": "subject_reading",
    "profiles": "has_states", "state_about": "has_states", "gaps": "has_groups",
    "tuda": "has_districts", "district_profiles": "has_districts",
}

# Follow-up templates. `when` is an eligibility rule; text is filled from the query.
FOLLOWUPS = {
    "vs_nation":   {"text": "How does {place} compare with the nation?", "ask": "Would comparing with the nation be a natural next question?", "when": "single_state"},
    "other_grade": {"text": "Show grade {other_grade} {subject} in {place}", "ask": "Would the other grade be a natural next question?", "when": "has_other_grade"},
    "other_subject": {"text": "How about {other_subject} in {place}?", "ask": "Would another subject be a natural next question?", "when": "has_other_subject"},
    "by_race":     {"text": "Break {place} {subject} down by race/ethnicity", "ask": "Would breaking results down by student group be a natural next question?", "when": "total_only"},
    "by_income":   {"text": "How do lower-income students in {place} do in {subject}?", "ask": "Would looking at family income be a natural next question?", "when": "total_only"},
    "rank_districts": {"text": "How do large city districts compare in grade {grade} {subject}?", "ask": "Would comparing urban districts be a natural next question?", "when": "single_district"},
    "vs_large_city": {"text": "How does {place} compare with other large cities?", "ask": "Would comparing with large cities be a natural next question?", "when": "single_district"},
    "rank_states": {"text": "Which states scored highest in grade {grade} {subject}?", "ask": "Would ranking all states be a natural next question?", "when": "state_level"},
    "proficient":  {"text": "What share of grade {grade} students in {place} are Proficient in {subject}?", "ask": "Would asking about proficiency be a natural next question?", "when": "stat_is_mean"},
    "what_prof":   {"text": "What does NAEP Proficient mean?", "ask": "Would the reader need to understand what Proficient means?"},
    "why_change":  {"text": "Why did {subject} scores change after 2019?", "ask": "Would the reader wonder why results changed?", "when": "spans_2022"},
}


# --------------------------------------------------------------------------
# Statistical literacy: what the question's wording reveals. Each signal is a
# typed question for the decision model; code adds literal cues.
# --------------------------------------------------------------------------
# Six levels after Watson & Callingham (2003), a Rasch-validated hierarchy of statistical
# literacy, read here from the question rather than from test answers.
LITERACY_LEVELS = ["Idiosyncratic", "Informal", "Inconsistent", "Consistent non-critical", "Critical", "Critical mathematical"]
LITERACY_LEVEL_NOTES = [
    "vague or personal, no data words",
    "everyday data words, not yet specific",
    "partly appropriate, but takes a misreading for granted",
    "specific and appropriate, takes the numbers as exact",
    "questions the claim, the data or its uncertainty in everyday words",
    "questions the claim with technical ideas: significance, error, effect size",
]
LEVEL_SUPPORT = ["guided", "guided", "guided", "standard", "standard", "advanced"]
# Visualization literacy: what the question asks of the data (Curcio 1987; Friel, Curcio & Bright 2001)
VIS_LEVELS = {
    "none": "asks for no data",
    "read": "reads the data: a single value",
    "between": "reads between the data: comparisons, trends, gaps",
    "beyond": "reads beyond the data: predicts, explains or generalizes",
}
# The "Level up" tile: the next rung for each literacy level (index into LITERACY_LEVELS)
GROW_NEXT = [3, 3, 4, 4, 5, None]
GROW_GOALS = [
    "Ask about a result: a subject, a grade, a place and a year",
    "Say what, who, where and when",
    "Ask whether the data support the claim",
    "Check whether a difference is real, who was tested, and compared with what",
    "Put numbers on the uncertainty",
    "Size the change: confidence intervals and effect sizes",
]
# a question that assumes misreading k, rewritten to ask whether the data support it
GROW_REFRAME = {
    "causal": "Can NAEP data show what caused the change in {place}'s grade {grade} {subject} scores, or only that they changed?",
    "proficient_grade": "Is NAEP Proficient the same thing as reading or doing math at grade level?",
    "individual": "Which groups of students does NAEP report results for in {place}?",
    "ranking": "Are the differences between the top-scoring states in grade {grade} {subject} statistically significant?",
    "cross_subject": "Can NAEP math and reading scores really be compared with each other?",
    "cohort": "Does NAEP follow the same students over time, or does it test a new sample each time?",
    "cross_grade": "Can a difference in NAEP scale scores really be turned into years of learning?",
    "state_test": "Is a state test's proficient the same bar as NAEP Proficient?",
    "significance": "Is the change in {place}'s grade {grade} {subject} score since {ref} statistically significant?",
    "pct_change": "How many percentage points did the share of proficient grade {grade} students in {place} change since {ref}, and is that change statistically significant?",
    "composition": "Would {place} still stand out among students from similar family backgrounds, or is it partly who gets tested?",
    "lt_vs_main": "Which NAEP assessment are these numbers from: the long-term trend for 9-, 13- and 17-year-olds, or main NAEP for grades 4, 8 and 12?",
    "trend_break": "Are the {subject} results from those years on the same NAEP trend line, or did the assessment change in between?",
    "gap_direction": "Did the gap between grade {grade} {who} in {place} narrow because the lower group rose, or because the higher group fell?",
    "average_spread": "How did the lowest- and highest-scoring grade {grade} students in {place} change in {subject} since {ref}, not just the average?",
    "simpson": "Did every student group in {place} move the same way as the overall grade {grade} {subject} average since {ref}, or only some?",
}
# The 11 facets of civic statistics (Nicholson, Gal & Ridgway 2018; Gal, Nicholson & Ridgway 2022)
CIVIC_FACETS = {
    "society_policy": ("Meaning for society and policy", "Engagement & action"),
    "critical": ("Critical evaluation and reflection", "Engagement & action"),
    "dispositions": ("Dispositions", "Engagement & action"),
    "stats_risk": ("Statistics and risk", "Knowledge"),
    "representations": ("Representations, patterns and models", "Knowledge"),
    "methodology": ("Methodology and enquiry processes", "Knowledge"),
    "official": ("Extensions in official statistics", "Knowledge"),
    "context": ("Contextual civic knowledge", "Knowledge"),
    "ict": ("ICT and search", "Enabling processes"),
    "quant": ("Quantitative core", "Enabling processes"),
    "communication": ("Literacy and communication", "Enabling processes"),
}
SUPPORT_LEVELS = {
    "guided": "Guided: plain answers, more explanation cards, simpler views",
    "standard": "Standard: the default balance",
    "advanced": "Advanced: technical answers, significance views, probability and simulation tools",
}
LITERACY_QUESTIONS = {
    "vocab": ("score", "How statistically technical is the wording of the question?",
              ["No statistical terms at all", "Everyday data words like average, percent or compare",
               "Technical terms like statistical significance, standard error, percentile or confidence interval"]),
    "uncertainty": ("score", "How much does the question attend to statistical uncertainty?",
                    ["Takes the numbers as exact", "Hints that numbers could vary or be imprecise",
                     "Explicitly asks about significance, margin of error, confidence or sampling error"]),
    # Each yes/no question says what "yes" and "no" mean. Von's documentation calls a yes/no question without these
    # its weakest mode (surface cues win, and it leans toward yes when the topic is merely mentioned), so the
    # definitions spell out the polarity: asking whether a reading holds is "no", not "yes". causal, ranking and
    # state_test have none: two sets of definitions made them worse on held-out questions (eval/README.md).
    "causal": ("noul", "Does the question assume one thing caused another, such as a policy causing scores to change?"),
    "proficient_grade": ("noul", "Does the question treat being proficient as the same as performing at grade level?", {
        "true": "The question treats NAEP Proficient as meaning at grade level or passing, or reads students below Proficient "
                "as behind grade level.",
        "false": "The question uses Proficient without equating it with grade level, or asks what Proficient means or whether "
                 "it means grade level."}),
    "individual": ("noul", "Does the question ask about individual students, teachers or schools?", {
        "true": "The question asks for results of a particular student, teacher, classroom or school.",
        "false": "The question asks about the nation, states, districts or groups of students."}),
    "ranking": ("noul", "Does the question ask which place is best or worst, or treat rankings as exact?"),
    "cross_subject": ("noul", "Does the question compare scores across different subjects?", {
        "true": "The question compares scores from different subjects directly, as if a math score and a reading score "
                "were on the same scale.",
        "false": "The question stays within one subject, or asks whether scores from different subjects can be compared."}),
    "cohort": ("noul", "Does the question assume NAEP follows the same students over time as they move from grade to grade?", {
        "true": "The question assumes NAEP tracks the same students over time, for example treating this year's 8th graders "
                "as the 4th graders tested four years earlier.",
        "false": "The question compares grades or years without assuming the same students, or asks whether NAEP follows students."}),
    "cross_grade": ("noul", "Does the question read differences between grades as years of learning or as a grade level?", {
        "true": "The question reads the difference between grade 4 and grade 8 or 12 scores as years of learning, or "
                "converts score points into grade levels.",
        "false": "The question looks at each grade separately, or asks whether scores from different grades can be compared."}),
    "state_test": ("noul", "Does the question compare NAEP results with a state's own test results?"),
    "significance": ("noul", "Does the question treat a change or difference of a point or two as real?", {
        "true": "The question treats a small change or difference, a point or two, as real without asking whether it is "
                "statistically significant.",
        "false": "The question is about larger differences, or asks whether a difference is significant or within the "
                 "margin of error."}),
    "pct_change": ("noul", "Does the question compare changes in percent proficient as if they were proportional gains?", {
        "true": "The question treats changes in percent proficient as proportional gains, for example calling a rise from "
                "20% to 25% a 25% improvement.",
        "false": "The question reports percent proficient or percentage-point changes without treating them as proportional."}),
    "composition": ("noul", "Does the question credit or blame a place for its scores without considering which students are tested?", {
        "true": "The question credits or blames a place's schools for its scores without considering which students are "
                "tested, such as poverty, demographics or exclusions.",
        "false": "The question asks about scores without crediting or blaming anyone, or it takes into account which "
                 "students are tested."}),
}
# Precision is not asked of the model: code checks which facets of a well-formed data
# question the wording specifies (after PICO's population/outcome/comparison/time and
# the SELECT/FROM/WHERE slots used in underspecified table-QA work).
PRECISION_FACETS = {
    "subject": "what subject",
    "measure": "which result (average score, percent proficient, gap…)",
    "population": "which students (grade or group)",
    "place": "where (nation, state or district)",
    "time": "when (a year or period)",
}
MISCONCEPTIONS = {
    "causal": ("Assumes a cause", "causation"),
    "proficient_grade": ("Treats Proficient as grade level", "achievement_levels"),
    "individual": ("Asks for school or student results", "individual_results"),
    "ranking": ("Treats rankings as exact", "rank_uncertainty"),
    "cross_subject": ("Compares across subjects", "cross_subject"),
    "cohort": ("Assumes the same students are followed", "cohort"),
    "cross_grade": ("Reads grade differences as years of learning", "cross_grade"),
    "state_test": ("Equates NAEP with state tests", "state_test"),
    "significance": ("Treats a small difference as real", "significance"),
    "pct_change": ("Compares percent-proficient changes as proportional", "pct_change"),
    "composition": ("Credits or blames a place without asking who is tested", "composition"),
    # wording-only types (no decision-model question; their cards appear only when the misreading is detected)
    "lt_vs_main": ("Mixes the long-term trend with main NAEP", "lt_vs_main"),
    "trend_break": ("Compares across a break in the trend line", "trend_break"),
    "gap_direction": ("Celebrates a narrower gap without asking which group moved", "gap_direction"),
    "average_spread": ("Treats the average as everyone", "average_spread"),
    "simpson": ("Assumes groups move with the overall average", "simpson"),
}


# How to read each tool, in one line, shown inside the tool for readers whose questions show less statistical
# experience, and dropped once they've seen that tool a couple of times (fading support: Renkl 2002; Kalyuga 2005).
TOOL_GUIDE = {
    # one line per version, describing only the marks that version draws; overlap never settles a difference, so
    # every line that mentions ranges points to NAEP's own test (the overlap rule misleads: Schenker & Gentleman 2001)
    "trend": {
        "glance": "The line joins the average from each assessment year. The shaded box marks results within the margin of error of the first year: a later year inside it is not a measurable change.",
        "explore": "Each dot is one assessment year. Pick a starting year: the shaded box marks results within the margin of error of it, so a later dot inside the box is not a measurable change.",
        "rigorous": "Each dot is one assessment year. A filled dot differs measurably from the latest year by NAEP's own test; a hollow one doesn't. The shaded box is measured from the starting year.",
        "compare": "Each line is one place or group. Lines a few points apart are often not measurably different, so check NAEP's test before ranking them.",
        "slope": "Each line joins a result's first and latest year, so its slant shows how much it changed.",
        "steps": "Each bar is the change from one assessment to the next. A solid bar is a step NAEP's test finds measurable; an outlined one isn't.",
    },
    "compare": {
        "bars": "Each bar is one result, drawn from zero so the lengths compare fairly. Small differences are often not measurable by NAEP's test; the note says which are.",
        "ranked": "Each bar is one result, sorted from highest to lowest and drawn from zero. A higher place is not always a measurably higher one; the note says which are.",
        "significance": "Bars are sorted from highest to lowest. ▲ and ▼ mark results NAEP finds measurably higher or lower than the first place named; = means no measurable difference.",
        "dots": "Each dot is one result and the line through it is its margin of error. NAEP's test, not whether the lines overlap, decides whether two results differ.",
        "difference": "Each bar is how far a result is above or below the first place named, with its margin of error. Grey bars are differences NAEP's test doesn't find measurable.",
    },
    "gap": {
        "line": "The line is the distance between the two groups in each year. A filled dot means that year's gap differs measurably from the latest.",
        "dumbbell": "Each row joins the two groups' averages in one year, so you can see which group moved when the gap changed.",
        "bars": "Each bar is the size of the gap in one year. A filled bar means that year's gap differs measurably from the latest.",
    },
    "distribution": {
        "latest": "Each box holds the middle half of students; the whiskers reach the 10th and 90th percentiles, and the line inside is the middle student.",
        "trend": "Each line follows one point of the range over time, from the lowest-scoring students (10th percentile) to the highest (90th).",
        "change": "Each bar is how much one point of the range changed since the starting year. Bars of different sizes mean the average hides students moving apart.",
    },
    "levels": {
        "stacked": "Each bar splits students into the four achievement levels; the figure beside it is the share at or above Proficient.",
        "proficient_focus": "The dark part of the bar is the share of students at or above NAEP Proficient; the rest scored below it.",
        "cuts": "The band is the spread of students' scores, from the 10th to the 90th percentile. The two lines are where NAEP Basic and Proficient begin.",
    },
    "uncertainty": {
        "posterior": "Each curve shows where a result's true value plausibly lies; higher means more likely. Two curves can overlap and one can still very probably be higher.",
        "probability": "Each cell is the chance that the result in its row is truly higher than the result in its column.",
        "ranks": "Each row shows how often a place landed at each rank across many plausible versions of the results. A place spread over several ranks isn't firmly ranked.",
    },
    "simulate": {
        "sampling": "Each dot is a result NAEP might have found with a different sample of students; the black line is the real result. Count how often the order flips.",
        "recovery": "The line projects the result forward at the pace you choose; the band shows how far chance alone could move it.",
        "samplesize": "Each dot is one student drawn at random. The black line is the sample's average; draw again and watch how much it moves at each sample size.",
        "shrinkage": "Each state's result is pulled toward the average, more when its result is less precise. Ranks that change were less certain than they looked.",
    },
    "answer": {
        "plain": "This is the answer in words. The tools below show the numbers behind it; the ? on each one says why it was picked.",
        "technical": "This is the answer with its statistics: the ± is the margin of error, and \"measurable\" means NAEP's test finds the difference real.",
    },
    "table": {
        "compact": "Each row is a place or group and each column a year; the numbers are average scores. ‡ means NAEP tested too few students to report.",
        "full": "Each row is a place or group and each column a year. A * marks a year NAEP's test finds measurably different from the latest one.",
    },
    "methods": {"list": "Each link opens NAEP's own explanation. Start with how schools and students are picked: it is why every result has a margin of error."},
    "supports": {"cards": "Each card explains one thing that often trips readers up with results like these. Open the others below it."},
    "grow": {"coach": "A next question to try, picked from what your question took for granted. Press Ask to see its answer."},
    "followups": {"chips": "Each button asks a related question about the same data. Press one to see its answer."},
    "keystat": {
        "single": "The big number is the average score. The ± is its margin of error: the true average is very likely within that many points.",
        "change": "The arrow and number are the change since the year named. The words say whether NAEP's test finds the change measurable.",
        "context": "Each bar is a yardstick on the same scale as the change: its margin of error, the spread of students, and the distance between achievement levels.",
    },
    "who": {
        "within": "Each row is one student group, with both places' averages. Compare the gaps inside groups with the gap overall: much of an overall gap can come from who is tested.",
        "bars": "Each bar is the share of tested students in a group, on a scale from 0 to 100 percent. Places that test different students can differ for that reason alone.",
    },
    "districts": {
        "rank": "Each dot is a district's result and the line its margin of error. NAEP's test, not whether the lines overlap, decides whether two districts differ.",
        "vs_large_city": "Each bar is how far a district is above or below the large-city average. NAEP doesn't test these differences here.",
        "change": "Each bar is how much a district changed since the starting year. NAEP doesn't test these changes here.",
    },
    "map": {
        "rank": "Darker states scored higher. Neighbouring shades are often not measurably different, so the order is less certain than it looks.",
        "vs_national": "Each shade is NAEP's own test of a state against the nation: ▲ above, ▼ below, and a neutral tile means no measurable difference.",
        "change": "Each shade is NAEP's own test of a state's change since the starting year: ▲ up, ▼ down, and a neutral tile means no measurable change.",
        "vs_state": "Each shade is NAEP's own test of a state against the one you chose: ▲ higher, ▼ lower, and a neutral tile means no measurable difference.",
    },
}


def guide(tid, preset):
    """The how-to-read line for this version of a tool, or None when there isn't one (better none than a wrong one)."""
    g = TOOL_GUIDE.get(tid)
    return g.get(preset) if isinstance(g, dict) else g


# NAEP data this app does not fetch, named the way people write them. Recognized like place names (parsing), so the
# app can say it doesn't cover them instead of answering with other data. "block" means the question can't be
# answered here at all: only subjects it doesn't fetch, and places when no covered place is named. Long-term trend and
# school types get a note, since the app still shows the main-NAEP results those questions are usually about.
NOT_COVERED = {
    "subject": {
        "technology and engineering literacy": "Technology and Engineering Literacy (TEL)",
        "(tel)": "Technology and Engineering Literacy (TEL)",
        "tel assessment": "Technology and Engineering Literacy (TEL)",
        "naep writing": "the writing assessment", "writing assessment": "the writing assessment",
        "writing test": "the writing assessment", "writing score": "the writing assessment",
        "writing scores": "the writing assessment", "writing results": "the writing assessment",
        "tech test": "Technology and Engineering Literacy (TEL)", "tel": "Technology and Engineering Literacy (TEL)", "engineering literacy": "Technology and Engineering Literacy (TEL)",
        "geography": "the geography assessment", "economics": "the economics assessment",
        "naep arts": "the arts assessment", "arts assessment": "the arts assessment", "music": "the arts assessment",
        "visual arts": "the arts assessment", },
    # notes only: the app still has the main-NAEP context (and explainer cards) these questions are about
    "ltt": {"long-term trend": "long-term trend results (it shows main NAEP)", "long term trend": "long-term trend results (it shows main NAEP)",
            "ltt": "long-term trend results (it shows main NAEP)"},
    "school_type": {
        "private school": "results by type of school (private, Catholic, DoDEA and others)",
        "private schools": "results by type of school (private, Catholic, DoDEA and others)",
        "catholic": "results by type of school (private, Catholic, DoDEA and others)",
        "charter school": "results by type of school (charter and others)",
        "charter": "results by type of school (charter and others)", "charters": "results by type of school (charter and others)",
        "charter schools": "results by type of school (charter and others)",
        "type of school": "results by type of school", "school type": "results by type of school",
        "bureau of indian education": "results for Bureau of Indian Education schools",
        "bie schools": "results for Bureau of Indian Education schools", "bie": "results for Bureau of Indian Education schools",
    },
    # reporting variables, survey answers and test items NAEP publishes but this tool doesn't fetch: answered with the
    # closest data (overall results), never with other data in their place
    "variable": {
        "parents' education": "results by parents' education", "parental education": "results by parents' education",
        "parents education": "results by parents' education", "parent education": "results by parents' education",
        "title i": "results by Title I status",
        "subscale": "subscale results (such as algebra or geometry)", "subscales": "subscale results (such as algebra or geometry)",
        "geometry": "subscale results (such as algebra or geometry)", "algebra subscale": "subscale results (such as algebra or geometry)",
        "informational text": "reading subscale results (literary and informational)",
        "literary vs informational": "reading subscale results (literary and informational)",
        "accommodations": "results by testing accommodations", "exclusion rate": "exclusion rates", "exclusion rates": "exclusion rates",
    },
    "survey": {
        "homework": "survey answers such as homework", "screen time": "survey answers such as screen time",
        "read for fun": "survey answers such as reading for fun", "reading for fun": "survey answers such as reading for fun",
        "days absent": "survey answers such as days absent", "absences": "survey answers such as days absent",
        "computer use": "survey answers such as computer use", "spoken at home": "survey answers such as language spoken at home",
        "experienced teachers": "teacher survey answers such as experience", "teacher experience": "teacher survey answers such as experience",
        "like math": "survey answers such as liking math", "enjoy reading": "survey answers such as enjoying reading",
        "books at home": "survey answers such as books at home", "take algebra": "survey answers such as course taking",
        "algebra i": "survey answers such as course taking",
    },
    "items": {
        "sample questions": "released test questions", "released questions": "released test questions",
        "actual questions": "released test questions", "practice questions": "released test questions",
        "test questions": "released test questions", "released items": "released test questions",
    },
    "place": {
        "puerto rico": "Puerto Rico", "dodea": "Department of Defense (DoDEA) schools",
        "department of defense": "Department of Defense (DoDEA) schools",
        "military base": "Department of Defense (DoDEA) schools", "military bases": "Department of Defense (DoDEA) schools",
        "army base": "Department of Defense (DoDEA) schools", "army bases": "Department of Defense (DoDEA) schools",
        "air force base": "Department of Defense (DoDEA) schools", "navy base": "Department of Defense (DoDEA) schools",
        "base schools": "Department of Defense (DoDEA) schools",
    },
}
NDE_URL = "https://www.nationsreportcard.gov/ndecore/xplore/NDE"

