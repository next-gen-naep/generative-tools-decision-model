"""
Serve a LiquidAI d1 model (d1-omni-600M by default; D1_MODEL_ID=LiquidAI/d1-2B for d1-2B) on the System One wire protocol (POST /v1/systemone),
so the app can talk to it exactly like Von.

    .venv/bin/python server/d1_server.py            # http://127.0.0.1:8001

d1-omni-600M is released under the LFM Open License v1.0 (free for research and
non-commercial use, and for commercial use under $10M annual revenue). The model
ships its own modeling code, loaded with trust_remote_code from Liquid AI's repo.
"""
import os
import threading
import time

import torch
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
from transformers import AutoModel

MODEL_ID = os.environ.get("D1_MODEL_ID", "LiquidAI/d1-omni-600M")
# Pinned to the reviewed revision of the model's bundled code (only torch/transformers/numpy imports).
REVISION = os.environ.get("D1_REVISION", "02b55d7076f15129e59ab3f94783f32c4b088674")
PORT = int(os.environ.get("D1_PORT", "8001"))
device = os.environ.get("D1_DEVICE") or ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
# d1-omni-600M card: fp16 keeps fp32 answers, avoid bf16. d1-2B card: bf16 (its measured setting, Mac included).
_DT = {"fp16": torch.float16, "bf16": torch.bfloat16, "fp32": torch.float32}
dtype = torch.float32 if device == "cpu" else _DT[os.environ.get("D1_DTYPE", "fp16")]

print(f"Loading {MODEL_ID} on {device} ({dtype}) …", flush=True)
model = AutoModel.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=True, dtype=dtype).to(device)
model.eval()
FREE_CACHE = device == "mps" and os.environ.get("D1_FREE_CACHE", "1") == "1"
lock = threading.Lock()  # one forward pass at a time on the GPU
app = FastAPI(title="d1-omni System One server")


class Req(BaseModel):
    model: str | None = None
    state: object = None
    questions: dict


@app.get("/")
def root():
    return {"model": MODEL_ID, "device": device}


@app.post("/v1/systemone")
def system_one(req: Req):
    t0 = time.perf_counter()
    with lock, torch.inference_mode():
        out = model.system_one(req.state, req.questions)
        if FREE_CACHE:  # hand MPS's cached memory back after each request (otherwise it holds 6-8 GB; two-model-footprint.md)
            torch.mps.empty_cache()
    answers = {}
    for name, a in out["answers"].items():
        kind = req.questions[name]["type"]
        if kind == "noul":
            p = float(a["noul"])
            answers[name] = {"type": "noul", "noul": p, "noul_raw": p}
        elif kind == "choice" and req.questions[name].get("multiple"):  # pick-several (d1-2B, d1.2): passed through
            answers[name] = {"type": "choice", "multiple": True, **{k: (float(v) if isinstance(v, float) else v) for k, v in a.items()}}
        elif kind == "choice":
            answers[name] = {"type": "choice", "choice": a["choice"], "confidence": float(a["confidence"]),
                             "probabilities": {k: float(v) for k, v in a["probabilities"].items()}}
        elif kind in ("text", "number", "date", "spans"):  # typed reads (d1-2B, d1.2): passed through as given
            answers[name] = {"type": kind, **{k: (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
                                              for k, v in a.items()}}
        else:
            probs = a.get("probabilities", {})
            answers[name] = {"type": "score", "score": float(a["score"]), "confidence": float(a.get("confidence", 0)),
                             "probabilities": {str(k): float(v) for k, v in (probs.items() if isinstance(probs, dict) else enumerate(probs))}}
    return {"model": MODEL_ID.split("/")[-1], "answers": answers,
            "usage": {**out.get("usage", {}), "ms": round((time.perf_counter() - t0) * 1000)}}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
