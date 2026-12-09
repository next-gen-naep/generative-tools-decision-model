"""
Serve LiquidAI d1-2B-MLX-8bit (Apple Silicon, MLX) on the System One wire protocol (POST /v1/systemone), so the app
talks to it exactly like server/d1_server.py.

    ~/.naep-jev/mlx-venv/bin/python server/d1_mlx_server.py        # http://127.0.0.1:8004

Same weights, prompt, packing (16 questions) and calibration as the PyTorch d1-2B (docs/research/papers/
light-builds-packing.md). On the 16-row request its answers match PyTorch bf16 to a mean change of 0.002-0.006 per row,
with 16 of 6,912 fires moving at near-ties, at about half the time (eval/results/rows_mlx_parity.txt). Its row cutoffs
are set on its own answers (server/frozen/frozen_d1-2b-mlx.json). Released under the LFM Open License v1.0.
"""
import os
import threading
import time

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
import mlx.core as mx
from mlx_vlm import load

MODEL_ID = os.environ.get("D1_MLX_MODEL_ID", "LiquidAI/d1-2B-MLX-8bit")
# Pinned to the revision the row cutoffs were set on (server/frozen/frozen_d1-2b-mlx.json, eval/results/rows_mlx_parity.txt).
REVISION = os.environ.get("D1_MLX_REVISION", "3247d0483b11e5da31fa10e7979c23252fbe3580")
PORT = int(os.environ.get("D1_PORT", "8004"))

print(f"Loading {MODEL_ID} (MLX) …", flush=True)
from huggingface_hub import snapshot_download
model, _ = load(snapshot_download(MODEL_ID, revision=REVISION))
FREE_CACHE = os.environ.get("D1_FREE_CACHE", "1") == "1"
lock = threading.Lock()
app = FastAPI(title="d1-2B MLX System One server")


class Req(BaseModel):
    model: str | None = None
    state: object = None
    questions: dict


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


@app.get("/")
def root():
    return {"model": MODEL_ID, "device": "mlx"}


@app.post("/v1/systemone")
def system_one(req: Req):
    t0 = time.perf_counter()
    with lock:
        out = model.system_one(req.state, req.questions)
        if FREE_CACHE:   # hand MLX's cached GPU buffers back after each request (it otherwise holds ~3 GB extra)
            mx.clear_cache()
    answers = {}
    for name, a in out["answers"].items():
        kind = req.questions[name]["type"]
        if kind == "noul":
            p = float(a["noul"])
            answers[name] = {"type": "noul", "noul": p, "noul_raw": p}
        elif kind == "choice" and not req.questions[name].get("multiple"):
            answers[name] = {"type": "choice", "choice": a["choice"], "confidence": float(a.get("confidence", 0)),
                             "probabilities": {k: float(v) for k, v in a["probabilities"].items()}}
        else:
            answers[name] = {"type": kind, **{k: _num(v) for k, v in a.items()}}
    return {"model": MODEL_ID.split("/")[-1], "answers": answers,
            "usage": {**out.get("usage", {}), "ms": round((time.perf_counter() - t0) * 1000)}}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
