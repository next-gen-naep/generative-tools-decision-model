"""Score the literacy read against labeled questions.

    .venv/bin/python eval/run_literacy_eval.py                 # Von, provisional labels
    .venv/bin/python eval/run_literacy_eval.py --engine d1
    .venv/bin/python eval/run_literacy_eval.py --labels eval/rater_sheet_filled.csv
    .venv/bin/python eval/run_literacy_eval.py --split tune      # only the tuning half
    .venv/bin/python eval/run_literacy_eval.py --questions eval/heldout.csv
    .venv/bin/python eval/run_literacy_eval.py --make-rater-sheet
    .venv/bin/python eval/run_literacy_eval.py --agreement eval/rater_a.csv eval/rater_b.csv
    .venv/bin/python eval/run_literacy_eval.py --questions eval/pairs.csv   # assume/doubt minimal pairs

Calls only grounding, the decision model and literacy() (no NAEP fetches), so a full
run takes about a minute per engine. Needs the engine's server running.
"""
import argparse, csv, hashlib, json, random, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import compose as X  # noqa: E402
import decide as D  # noqa: E402
import catalog as C  # noqa: E402

LEVELS = ["guided", "standard", "advanced"]
FLAGS = list(C.MISCONCEPTIONS)


def load(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def split(s):
    return {x.strip() for x in (s or "").split(";") if x.strip()}


def wilson(k, n, z=1.96):
    """95% Wilson interval for k/n: honest error bars at the small counts these sets have."""
    if not n:
        return (0.0, 0.0)
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return (max(0.0, c - h), min(1.0, c + h))


def ci(k, n):
    lo, hi = wilson(k, n)
    return f"{k}/{n} [{lo:.0%}–{hi:.0%}]"


def kappa(pairs, weights=None):
    """Cohen's kappa for a list of (a, b) labels; weights(a, b) in [0, 1] gives weighted kappa."""
    cats = sorted({x for p in pairs for x in p})
    w = weights or (lambda a, b: float(a != b))
    n = len(pairs)
    if not n:
        return float("nan")
    obs = sum(w(a, b) for a, b in pairs) / n
    pa = Counter(a for a, _ in pairs)
    pb = Counter(b for _, b in pairs)
    exp = sum(pa[a] * pb[b] * w(a, b) for a in cats for b in cats) / n / n
    return 1 - obs / exp if exp else 1.0


def agreement(path_a, path_b):
    """Agreement between two filled rater sheets (and the basis for adjudication)."""
    a = {r["id"]: r for r in load(path_a)}
    b = {r["id"]: r for r in load(path_b)}
    ids = sorted(set(a) & set(b))
    sup = [(a[i]["expected_support"], b[i]["expected_support"]) for i in ids
           if a[i]["expected_support"] in LEVELS and b[i]["expected_support"] in LEVELS]
    lin = lambda x, y: abs(LEVELS.index(x) - LEVELS.index(y)) / 2  # noqa: E731
    print(f"{len(ids)} shared items; support: raw agreement {sum(x == y for x, y in sup)}/{len(sup)}, "
          f"kappa {kappa(sup):.2f}, linear-weighted kappa {kappa(sup, lin):.2f}")
    print("flags (rare labels deflate kappa, so raw agreement and prevalence are shown too):")
    for fl in FLAGS:
        pr = [(fl in split(a[i]["expected_flags"]), fl in split(b[i]["expected_flags"])) for i in ids]
        pos = sum(x or y for x, y in pr)
        if pos:
            print(f"  {fl:<17} either rater {pos:>2}, both {sum(x and y for x, y in pr):>2}, "
                  f"raw agreement {sum(x == y for x, y in pr)}/{len(pr)}, kappa {kappa(pr):.2f}")
    dis = [i for i in ids if split(a[i]["expected_flags"]) != split(b[i]["expected_flags"])
           or a[i]["expected_support"] != b[i]["expected_support"]]
    print(f"to adjudicate ({len(dis)}): {', '.join(dis)}")


def make_rater_sheet(rows, out):
    rows = rows[:]
    random.Random(7).shuffle(rows)  # hide the category order from raters
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "question", "expected_support", "expected_flags", "notes"])
        for r in rows:
            w.writerow([r["id"], r["question"], "", "", ""])
    print(f"wrote {out} ({len(rows)} questions, shuffled, labels blank)")


CACHE = ROOT / "eval" / "results" / "answers_cache.json"


def ask(p, g, engine, cache):
    """Decision-model answers, cached by engine + question + the exact questions asked,
    so changes to code-side logic can be re-scored without re-querying the model."""
    qs = X.pass1_questions(g)
    key = hashlib.sha1(json.dumps([engine, p, qs], sort_keys=True).encode()).hexdigest()
    if cache is not None and key in cache:
        return cache[key], {"fallback": False}
    a, meta = D.system_one(p, qs, engine)
    if cache is not None and not meta.get("fallback"):
        cache[key] = a
    return a, meta


def run(rows, labels, engine, cache=None):
    out = []
    for r in rows:
        p = r["question"]
        g = X.ground(p)
        a, meta = ask(p, g, engine, cache)
        lit = X.literacy(p, a, g)
        out.append({**r, **labels.get(r["id"], {}), "got_support": lit["support"], "got_level": lit["level"],
                    "got_score": lit["score"], "got_flags": ";".join(m["id"] for m in lit["misconceptions"]),
                    "fallback": meta.get("fallback", False),
                    **{f"c_{k}": v for k, v in lit["components"].items()}})
        print(f"  {r['id']} {lit['support']:<8} {lit['score']:5.2f} {out[-1]['got_flags']:<26} {p[:60]}", flush=True)
    return out


def report(res, engine):
    lab = [r for r in res if r.get("expected_support") in LEVELS]
    print(f"\n=== {engine}: {len(res)} questions, {len(lab)} with a support label")
    if any(r["fallback"] for r in res):
        print("  WARNING: engine unreachable for some questions; keyword fallback was used")
    hit = sum(r["got_support"] == r["expected_support"] for r in lab)
    near = sum(abs(LEVELS.index(r["got_support"]) - LEVELS.index(r["expected_support"])) <= 1 for r in lab)
    print(f"support exact {ci(hit, len(lab))}, within one level {near}/{len(lab)}")
    cm = Counter((r["expected_support"], r["got_support"]) for r in lab)
    print("confusion (rows = label, cols = system):  " + "  ".join(f"{c:>8}" for c in LEVELS))
    for e in LEVELS:
        print(f"  {e:<38}" + "  ".join(f"{cm[(e, c)]:>8}" for c in LEVELS))
    by_cat = defaultdict(lambda: [0, 0])
    for r in lab:
        by_cat[r.get("category", "")][0] += r["got_support"] == r["expected_support"]
        by_cat[r.get("category", "")][1] += 1
    print("by category: " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(by_cat.items())))

    print("\nmisconception flags (precision = flagged correctly / flagged; recall = caught / expected)")
    for fl in FLAGS:
        exp = {r["id"] for r in res if fl in split(r.get("expected_flags"))}
        got = {r["id"] for r in res if fl in split(r["got_flags"])}
        tp = len(exp & got)
        miss = sorted(exp - got)
        extra = sorted(got - exp)
        if not exp and not got:
            continue
        print(f"  {fl:<17} precision {tp}/{len(got)}  recall {tp}/{len(exp)}"
              + (f"  missed {','.join(miss)}" if miss else "") + (f"  false {','.join(extra)}" if extra else ""))

    tp = sum(len(split(r["got_flags"]) & split(r.get("expected_flags"))) for r in res)
    ng = sum(len(split(r["got_flags"])) for r in res)
    ne = sum(len(split(r.get("expected_flags"))) for r in res)
    print(f"  all types: precision {ci(tp, ng)}, recall {ci(tp, ne)} (95% Wilson intervals)")

    pairs = defaultdict(dict)
    for r in res:
        if r.get("pair_id"):
            pairs[r["pair_id"]][r["variant"]] = split(r["got_flags"]) == split(r.get("expected_flags"))
    if pairs:
        both = [p for p, v in pairs.items() if all(v.values())]
        print(f"\nminimal pairs: both versions right {len(both)}/{len(pairs)} (contrast consistency); "
              f"assumes right {sum(v.get('assumes', False) for v in pairs.values())}, "
              f"doubts right {sum(v.get('doubts', False) for v in pairs.values())}")
        print("  wrong: " + ", ".join(f"{p}[{'/'.join(k for k, ok in v.items() if not ok)}]" for p, v in sorted(pairs.items()) if not all(v.values())))

    types = defaultdict(list)
    for r in res:
        for t in split(r.get("misnaepery")):
            if t not in FLAGS:
                types[t].append(r)
    if types:
        print("\nmisNAEPery types the catalog has no flag for (what the system did instead)")
        for t, rs in sorted(types.items()):
            print(f"  {t:<20} " + ", ".join(f"{r['id']} {r['got_support']}" + (f" [{r['got_flags']}]" if r["got_flags"] else "")
                                            for r in rs))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="von", choices=["von", "d1", "both"])
    ap.add_argument("--questions", default=str(ROOT / "eval" / "questions.csv"))
    ap.add_argument("--labels", help="a filled rater sheet (id, expected_support, expected_flags); default: provisional labels")
    ap.add_argument("--split", default="all", help="tune, test or all (rows without a split column count as test)")
    ap.add_argument("--make-rater-sheet", action="store_true")
    ap.add_argument("--agreement", nargs=2, metavar=("RATER_A", "RATER_B"), help="agreement between two filled rater sheets")
    ap.add_argument("--out", default=str(ROOT / "eval" / "results"))
    ap.add_argument("--no-cache", action="store_true", help="always re-query the decision model")
    args = ap.parse_args()
    if args.agreement:
        return agreement(*args.agreement)
    rows = load(args.questions)
    for r in rows:  # minimal-pair files (pairs.csv) have pair_id + variant instead of id
        if "pair_id" in r and not r.get("id"):
            r["id"] = f"{r['pair_id']}:{r['variant']}"
    if args.split != "all":
        rows = [r for r in rows if (r.get("split") or "test") == args.split]
    if args.make_rater_sheet:
        return make_rater_sheet(rows, ROOT / "eval" / "rater_sheet.csv")
    labels = {}
    if args.labels:
        labels = {r["id"]: {k: r[k] for k in ("expected_support", "expected_flags") if k in r} for r in load(args.labels)}
    cache = None if args.no_cache else (json.loads(CACHE.read_text()) if CACHE.exists() else {})
    for eng in (["von", "d1"] if args.engine == "both" else [args.engine]):
        print(f"--- {eng}")
        res = run(rows, labels, eng, cache)
        if cache is not None:  # merge with what other runs wrote meanwhile
            CACHE.parent.mkdir(exist_ok=True)
            cache = {**(json.loads(CACHE.read_text()) if CACHE.exists() else {}), **cache}
            CACHE.write_text(json.dumps(cache))
        report(res, eng)
        Path(args.out).mkdir(exist_ok=True)
        path = Path(args.out) / f"literacy_{Path(args.questions).stem}_{args.split}_{eng}.csv"
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(res[0].keys()))
            w.writeheader()
            w.writerows(res)
        print(f"\nper-question results: {path}")


if __name__ == "__main__":
    main()
