"""
Decision-model client for the System One wire protocol (`POST /v1/systemone`).

Von, OpenJev and TypeSafe's Jev all speak this protocol, so swapping models
is a matter of environment variables:

    DECISION_BASE_URL=http://127.0.0.1:8000   (Von, default)
    DECISION_MODEL=von-1.3.0
    DECISION_API_KEY=...                      (only for hosted services)

If the decision server can't be reached, a crude keyword fallback answers in
the same shape so the demo still runs; the trace says when that happened.
"""
import json
import os
import threading
from collections import OrderedDict
import re
import time
import urllib.request

BASE_URL = os.environ.get("DECISION_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
MODEL = os.environ.get("DECISION_MODEL", "von-1.3.0")
API_KEY = os.environ.get("DECISION_API_KEY", "")

# Engines selectable from the UI. All speak /v1/systemone.
ENGINES = {
    "von": {"label": "Von 1.3", "base": BASE_URL, "model": MODEL, "key": API_KEY},
    "d1": {"label": "d1-omni-600M", "base": os.environ.get("D1_BASE_URL", "http://127.0.0.1:8001").rstrip("/"),
           "model": "d1-omni-600M", "key": ""},
    "decider": {"label": "Decider Flash v1.3", "base": os.environ.get("DECIDER_BASE_URL", "http://127.0.0.1:8003").rstrip("/"),
                "model": "pplx-decider-flash-v1.3", "key": ""},
    "d1-2b": {"label": "d1-2B", "base": os.environ.get("D1B_BASE_URL", "http://127.0.0.1:8002").rstrip("/"),
              "model": "d1-2B", "key": ""},
    "d1-2b-mlx": {"label": "d1-2B (MLX 8-bit)", "base": os.environ.get("D1M_BASE_URL", "http://127.0.0.1:8004").rstrip("/"),
                  "model": "d1-2B-MLX-8bit", "key": ""},
}


def choice(instructions, criteria):
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


def noul(instructions, criteria=None):
    """A yes/no question. `criteria` ({"true": ..., "false": ...}) says what each answer means."""
    q = {"type": "noul", "instructions": instructions}
    if criteria:
        q["criteria"] = criteria
    return q


def score(instructions, levels):
    return {"type": "score", "instructions": instructions, "criteria": levels}


# recent answers, so a repeated question or a settings change doesn't wait for the model again
_ANSWERS = OrderedDict()
_ANSWERS_MAX = 256
_answers_lock = threading.Lock()


def system_one(state, questions, engine="von"):
    """Ask every question about one state. Returns (answers, meta). Identical requests are answered from memory."""
    t0 = time.perf_counter()
    key = (engine, json.dumps(state) if not isinstance(state, str) else state, json.dumps(questions, sort_keys=True))
    with _answers_lock:
        hit = _ANSWERS.get(key)
        if hit:
            _ANSWERS.move_to_end(key)
            answers, meta = hit
            return answers, {**meta, "ms": _ms(t0), "cached": True}
    answers, meta = _system_one(state, questions, engine, t0)
    if not meta.get("fallback"):
        with _answers_lock:
            _ANSWERS[key] = (answers, meta)
            while len(_ANSWERS) > _ANSWERS_MAX:
                _ANSWERS.popitem(last=False)
    return answers, meta


def _system_one(state, questions, engine, t0):
    if engine not in ENGINES:  # never answer an unknown engine with another one (an eval once recorded Von as d1-2B)
        raise ValueError(f"unknown decision engine {engine!r}; known: {', '.join(ENGINES)}")
    e = ENGINES[engine]
    body = {"model": e["model"], "state": state, "questions": questions}
    headers = {"Content-Type": "application/json"}
    if e["key"]:
        headers["Authorization"] = f"Bearer {e['key']}"
    try:
        req = urllib.request.Request(f"{e['base']}/v1/systemone", json.dumps(body).encode(), headers)
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
        answers = {k: _normalize(v) for k, v in data["answers"].items()}
        return answers, {"engine": f"{e['label']} @ {e['base']}", "engine_id": engine, "ms": _ms(t0), "fallback": False,
                         "input_tokens": data.get("usage", {}).get("input_tokens")}
    except Exception as err:  # noqa: BLE001 - any failure falls back
        answers = {k: _fallback(state, q) for k, q in questions.items()}
        return answers, {"engine": f"keyword fallback ({e['label']} unreachable)", "engine_id": engine, "ms": _ms(t0), "fallback": True, "error": str(err)}


def _ms(t0):
    return round((time.perf_counter() - t0) * 1000)


def _normalize(a):
    """Flatten an answer to {type, value, p, probabilities}."""
    t = a.get("type")
    if t == "choice" and a.get("multiple"):  # pick-several: code acts on the model's own selection; raw scores kept
        chosen = list(a.get("choices") or [])
        raw = {k: float(v) for k, v in (a.get("probabilities") or {}).items()}
        sel = {k: (1.0 if k in chosen else 0.0) for k in raw}
        sel["none"] = 0.0 if chosen else 1.0
        return {"type": t, "multiple": True, "value": chosen, "p": max(raw.values(), default=0), "probabilities": sel, "raw": raw}
    if t == "choice":
        return {"type": t, "value": a["choice"], "p": a.get("confidence"), "probabilities": a.get("probabilities", {})}
    if t == "noul":
        p = a.get("noul_raw", a.get("noul"))
        return {"type": t, "value": p, "p": p}
    if t == "score":
        return {"type": t, "value": a.get("score"), "p": a.get("confidence"), "probabilities": a.get("probabilities", {})}
    return a


_WORD = re.compile(r"[a-z0-9]+")


def _words(s):
    return set(_WORD.findall(str(s).lower())) - {"the", "a", "an", "of", "or", "and", "to", "in", "is", "does", "do", "what", "how"}


def _fallback(state, q):
    s = _words(json.dumps(state) if not isinstance(state, str) else state)
    if q["type"] == "choice":
        scores = {k: len(s & _words(k + " " + str(v))) for k, v in q["criteria"].items()}
        best = max(scores, key=scores.get)
        total = sum(scores.values()) or 1
        return {"type": "choice", "value": best, "p": scores[best] / total, "probabilities": {k: v / total for k, v in scores.items()}}
    if q["type"] == "noul":
        hit = len(s & _words(q["instructions"]))
        p = min(0.9, 0.3 + 0.15 * hit)
        return {"type": "noul", "value": p, "p": p}
    levels = q["criteria"]
    return {"type": "score", "value": (len(levels) - 1) / 2, "p": 0.3, "probabilities": {}}
