"""A small relevance classifier for the off-topic gate: is this a question for NAEP at all?

Logistic regression on sentence embeddings (MiniLM). Positives: every labeled NAEP question in
eval/ (all sets, pairs, chart questions, training items for the newer misreadings, and NAEP
questions phrased without education words). Negatives: eval/offtopic_train.csv and heldout6's
off-topic rows.

  .venv/bin/python eval/relevance_classifier.py cv      # 5-fold CV: frozen MiniLM vs the flag model's body
  .venv/bin/python eval/relevance_classifier.py train   # fit on everything, save server/models/relevance.joblib
"""
import os, random, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import run_literacy_eval as R  # noqa: E402

EV = Path(__file__).parent
POS = ["questions.csv", "heldout.csv", "heldout2.csv", "heldout3.csv", "heldout4.csv", "heldout5.csv", "pairs.csv",
       "vis_questions.csv", "train_new_types.csv", "naep_context_train.csv"]
MODELS = Path(os.environ.get("NAEP_MODELS_DIR") or EV.parent / "server" / "models")
OUT = MODELS / "relevance.joblib"


def data():
    rows = []
    for f in POS:
        rows += [(r["question"], 1) for r in R.load(EV / f)]
    rows += [(r["question"], 0 if r["offtopic"] == "yes" else 1) for r in R.load(EV / "heldout6.csv")]
    rows += [(r["question"], 0) for r in R.load(EV / "offtopic_train.csv")]
    return rows


def embedder(kind):
    from sentence_transformers import SentenceTransformer
    path = str(MODELS / "flag_model" / "body") if kind == "flagbody" else "sentence-transformers/all-MiniLM-L6-v2"
    st = SentenceTransformer(path, device="cpu")
    return lambda qs: st.encode(qs, normalize_embeddings=True, batch_size=64)


def cv(k=5, seed=0):
    from sklearn.linear_model import LogisticRegression
    rows = data(); random.Random(seed).shuffle(rows)
    texts, y = [r[0] for r in rows], np.array([r[1] for r in rows])
    print(f"{len(rows)} questions: {y.sum()} NAEP, {len(y) - y.sum()} off-topic")
    for kind in ("minilm", "flagbody"):
        E = embedder(kind)(texts)
        P = np.zeros(len(rows))
        for i in range(k):
            te = np.arange(len(rows)) % k == i
            m = LogisticRegression(class_weight="balanced", C=2.0, max_iter=2000).fit(E[~te], y[~te])
            P[te] = m.predict_proba(E[te])[:, 1]
        for t in (0.3, 0.5, 0.7):
            kept = (P >= t)
            print(f"  {kind:<8} threshold {t}: NAEP kept {R.ci(int((kept & (y == 1)).sum()), int(y.sum()))}, "
                  f"off-topic turned away {R.ci(int((~kept & (y == 0)).sum()), int((y == 0).sum()))}")


def train(kind="minilm"):
    import joblib
    from sklearn.linear_model import LogisticRegression
    rows = data()
    texts, y = [r[0] for r in rows], np.array([r[1] for r in rows])
    m = LogisticRegression(class_weight="balanced", C=2.0, max_iter=2000).fit(embedder(kind)(texts), y)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"kind": kind, "head": m}, OUT)
    print(f"saved {OUT} ({len(rows)} questions, embeddings: {kind})")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "cv"
    cv() if cmd == "cv" else train(*(sys.argv[2:3] or []))
