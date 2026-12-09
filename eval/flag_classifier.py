"""A small trained flag classifier, compared with (and combined with) the wording rules.

Each misNAEPery type gets a one-vs-rest logistic head on sentence embeddings. Two
embedders: the frozen MiniLM model ("frozen") and MiniLM fine-tuned with SetFit's
contrastive pairs ("setfit"). The doubting versions in pairs.csv share almost every word
with their assuming twins and carry no flag, so they act as hard negatives.

  .venv/bin/python eval/flag_classifier.py cv              # grouped 5-fold CV on the labeled sets
  .venv/bin/python eval/flag_classifier.py test FILE ...   # train on all labeled sets, score FILE(s) once
  .venv/bin/python eval/flag_classifier.py train           # train on everything, save to server/models/flag_model (used by compose.py)

Hybrids scored: rules alone, classifier alone, rules + confident classifier ("union"),
rules minus flags the classifier finds very unlikely ("veto"), and both.
"""
import json, os, random, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import run_literacy_eval as R  # noqa: E402  (puts server/ on the path)

X, C = R.X, R.C
EV = Path(__file__).parent
TRAIN_SETS = ["questions.csv", "heldout.csv", "heldout2.csv", "heldout3.csv", "heldout4.csv", "heldout5.csv", "heldout6.csv", "pairs.csv", "train_new_types.csv"]
TYPES = list(C.MISCONCEPTIONS)
BASE = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_DIR = Path(os.environ.get("NAEP_MODELS_DIR") or EV.parent / "server" / "models") / "flag_model"
DUMMY = {f"lit:{k}": {"value": 0.0} for k in TYPES} | {"lit:vocab": {"value": 0}, "lit:uncertainty": {"value": 0}}


def rows_of(files):
    out = []
    for f in files:
        for r in R.load(EV / f if not Path(f).exists() else f):
            gid = r.get("pair_id") or f"{Path(f).stem}:{r.get('id')}"
            y = R.split(r["expected_flags"])
            # "mentions": the type a question is about, whether it assumes or doubts it
            m = y | ({r["type"]} if r.get("variant") == "doubts" else set()) | \
                ({"composition"} if r.get("category") == "composition_aware" else set())
            out.append({"q": r["question"], "y": y, "m": m, "group": gid, "file": Path(f).name,
                        "id": r.get("id") or f"{r['pair_id']}:{r['variant']}"})
    return out


def rules(q):
    return {m["id"] for m in X.literacy(q, DUMMY, X.ground(q))["misconceptions"]}


def Y(rows, target="y"):
    return np.array([[t in r[target] for t in TYPES] for r in rows], dtype=int)


def fit(rows, kind, seed=0, target="y"):
    """Return predict_proba(questions) -> (n, len(TYPES)) array."""
    from sklearn.linear_model import LogisticRegression
    random.seed(seed); np.random.seed(seed)
    texts, y = [r["q"] for r in rows], Y(rows, target)
    if kind == "setfit":
        from datasets import Dataset
        from setfit import SetFitModel, Trainer, TrainingArguments
        model = SetFitModel.from_pretrained(BASE, multi_target_strategy="one-vs-rest",
                                            head_params={"class_weight": "balanced", "max_iter": 2000})
        args = TrainingArguments(batch_size=32, num_epochs=1, num_iterations=8, seed=seed, show_progress_bar=False)
        Trainer(model=model, args=args, train_dataset=Dataset.from_dict({"text": texts, "label": y.tolist()})).train()
        emb = lambda qs: model.model_body.encode(qs, normalize_embeddings=True)  # noqa: E731
        body = model
    else:
        from sentence_transformers import SentenceTransformer
        st = SentenceTransformer(BASE)
        emb = lambda qs: st.encode(qs, normalize_embeddings=True)  # noqa: E731
        body = st
    E = emb(texts)
    heads = []
    for j in range(len(TYPES)):
        if y[:, j].sum() == 0:
            heads.append(None); continue
        h = LogisticRegression(class_weight="balanced", C=4.0, max_iter=2000).fit(E, y[:, j])
        heads.append(h)

    def proba(qs):
        e = emb(qs)
        return np.column_stack([h.predict_proba(e)[:, 1] if h is not None else np.zeros(len(qs)) for h in heads])
    proba.body, proba.heads = body, heads
    return proba


def combine(rule_sets, P, mode, hi=0.8, lo=0.1, qs=None):
    out = []
    for i, (rs, p) in enumerate(zip(rule_sets, P)):
        if mode == "hybrid":  # rules, minus flags the classifier finds very unlikely, plus confident
            doubt = X._DOUBT.search(qs[i])  # classifier flags unless the question doubts rather than assumes
            out.append({t for t in rs if p[TYPES.index(t)] >= lo} |
                       (set() if doubt else {t for t, v in zip(TYPES, p) if v >= hi})); continue
        if mode == "mention":  # classifier finds the type, the doubt cues decide the stance
            doubt = X._DOUBT.search(qs[i])
            out.append(rs | (set() if doubt else {t for t, v in zip(TYPES, p) if v >= hi})); continue
        clf = {t for t, v in zip(TYPES, p) if v >= hi}
        unlikely = {t for t, v in zip(TYPES, p) if v < lo}
        out.append({"rules": rs, "clf": {t for t, v in zip(TYPES, p) if v >= 0.5}, "union": rs | clf,
                    "veto": rs - unlikely, "union+veto": (rs - unlikely) | clf}[mode])
    return out


def score(rows, preds):
    tp = fp = fn = ex = 0; pairs = {}
    for r, g in zip(rows, preds):
        e = r["y"]; tp += len(g & e); fp += len(g - e); fn += len(e - g); ex += g == e
        if r["file"] == "pairs.csv":
            pairs.setdefault(r["group"], []).append(g == e)
    return dict(tp=tp, fp=fp, fn=fn, exact=ex, n=len(rows),
                pairs=(sum(all(v) for v in pairs.values()), len(pairs)) if pairs else None)


def show(name, s):
    f1 = 2 * s["tp"] / max(1, 2 * s["tp"] + s["fp"] + s["fn"])
    pr = f"  pairs {s['pairs'][0]}/{s['pairs'][1]}" if s["pairs"] else ""
    print(f"  {name:<22} precision {R.ci(s['tp'], s['tp'] + s['fp']):<18} recall {R.ci(s['tp'], s['tp'] + s['fn']):<18}"
          f" F1 {f1:.2f}  exact {s['exact']}/{s['n']}{pr}")


MODES = [("rules", {}), ("clf", {})] + [("union", {"hi": h}) for h in (0.7, 0.8, 0.9)] + \
        [("veto", {"lo": l}) for l in (0.02, 0.05, 0.1)] + [("union+veto", {"hi": 0.8, "lo": 0.05})]
HYBRID_MODES = [("hybrid", {"hi": h, "lo": 0.05}) for h in (0.6, 0.7, 0.8, 0.9)]
MENTION_MODES = [("mention", {"hi": h}) for h in (0.5, 0.7, 0.8, 0.9)]


def cv(kinds=("frozen", "setfit"), k=5, seed=0):
    rows = rows_of(TRAIN_SETS); qs = [r["q"] for r in rows]
    groups = sorted({r["group"] for r in rows}); random.Random(seed).shuffle(groups)
    fold = {g: i % k for i, g in enumerate(groups)}
    rule_sets = [rules(q) for q in qs]
    oof = {}
    for kind in kinds:
        for target in ("y", "m"):
            P = np.zeros((len(rows), len(TYPES)))
            for i in range(k):
                tr = [r for r in rows if fold[r["group"]] != i]
                te = [j for j, r in enumerate(rows) if fold[r["group"]] == i]
                P[te] = fit(tr, kind, seed, target)([qs[j] for j in te])
                print(f"{kind}/{target}: fold {i + 1}/{k} done", file=sys.stderr)
            oof[f"{kind}_{target}"] = P
    (EV / "results").mkdir(exist_ok=True)
    np.savez(EV / "results" / "flag_cv_oof.npz", **oof)
    print(f"Grouped {k}-fold CV on {len(rows)} labeled questions ({', '.join(TRAIN_SETS)}); pairs kept in one fold")
    report(rows, rule_sets, {kind: (oof[f"{kind}_y"], oof[f"{kind}_m"]) for kind in kinds})


def report(rows, rule_sets, probs):
    qs = [r["q"] for r in rows]
    show("rules", score(rows, rule_sets))
    for kind, (Py, Pm) in probs.items():
        print(f"{kind} embeddings, trained on flags")
        for mode, kw in MODES[1:]:
            show(mode + "".join(f" {k}={v}" for k, v in kw.items()), score(rows, combine(rule_sets, Py, mode, **kw)))
        for mode, kw in HYBRID_MODES:
            show(mode + "".join(f" {k}={v}" for k, v in kw.items()), score(rows, combine(rule_sets, Py, mode, qs=qs, **kw)))
        print(f"{kind} embeddings, trained on the type mentioned (assumed or doubted); doubt cues decide")
        for mode, kw in MENTION_MODES:
            show(mode + "".join(f" {k}={v}" for k, v in kw.items()), score(rows, combine(rule_sets, Pm, mode, qs=qs, **kw)))


def test(files, kinds=("setfit",), seed=0):
    rows = rows_of(TRAIN_SETS)
    models = {kind: (fit(rows, kind, seed, "y"), fit(rows, kind, seed, "m")) for kind in kinds}
    for f in files:
        te = rows_of([f]); qs = [r["q"] for r in te]; rs = [rules(q) for q in qs]
        probs = {kind: (my(qs), mm(qs)) for kind, (my, mm) in models.items()}
        print(f"\n{Path(f).name} ({len(te)} questions); classifiers trained on all labeled sets")
        report(te, rs, probs)
        for kind, (Py, Pm) in probs.items():
            out = EV / "results" / f"flags_{Path(f).stem}_{kind}.json"
            out.write_text(json.dumps([{"id": r["id"], "question": r["q"], "expected": sorted(r["y"]), "rules": sorted(s),
                                        "p_flag": {t: round(float(v), 3) for t, v in zip(TYPES, p) if v >= 0.05},
                                        "p_mention": {t: round(float(v), 3) for t, v in zip(TYPES, m) if v >= 0.05}}
                                       for r, s, p, m in zip(te, rs, Py, Pm)], indent=1))
            print(f"  per-question probabilities: {out.relative_to(EV.parent)}")


def train(kind="setfit", seed=0):
    import joblib
    proba = fit(rows_of(TRAIN_SETS), kind, seed)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    if kind == "setfit":
        proba.body.model_body.save(str(MODEL_DIR / "body"))
    else:
        proba.body.save(str(MODEL_DIR / "body"))
    joblib.dump({"types": TYPES, "heads": proba.heads}, MODEL_DIR / "heads.joblib")
    print(f"saved to {MODEL_DIR}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "cv"
    if cmd == "cv":
        cv(tuple(sys.argv[2:]) or ("frozen", "setfit"))
    elif cmd == "test":
        test(sys.argv[2:], ("frozen", "setfit"))
    elif cmd == "train":
        train()
