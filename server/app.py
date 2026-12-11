"""
Tiny server: static files from web/ plus a JSON API. Standard library only.

    GET  /api/health                                    which decision engines are up
    POST /api/compose  {prompt, engine?, force_tiles?, overrides?}  -> bento spec
    POST /api/compare  {prompt}                         -> both engines' specs + where they disagree
    POST /api/log      {session, event, ...}            -> appends a session event to .logs/sessions.jsonl

Sessions are logged on this machine only (.logs/sessions.jsonl, git-ignored) so eval/session_outcomes.py can
tell whether supports help; NAEP_LOG=0 turns logging off.

Run:  python server/app.py   (then open http://localhost:8765)
"""
import json
import os
import pathlib
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import compose  # noqa: E402
import decide  # noqa: E402

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
# the explainer pages linked from the footer, served read-only at /docs/ (with the gallery's screenshots)
DOCS = pathlib.Path(__file__).resolve().parent.parent / "docs"
DOC_PAGES = {"architecture.html", "tool-gallery.html", "design-table.html", "how-it-works.html", "demo-guide.html"}
PORT = int(os.environ.get("PORT", "8765"))
HOST = os.environ.get("HOST", "127.0.0.1")  # 0.0.0.0 lets other computers reach the app; the models stay on 127.0.0.1
LOG = pathlib.Path(os.environ.get("NAEP_LOG_DIR") or pathlib.Path(__file__).resolve().parent.parent / ".logs") / "sessions.jsonl"
LOGGING = os.environ.get("NAEP_LOG", "1") != "0"
_log_lock = threading.Lock()
EVENTS = {"card_open", "guess", "followup_click", "support_change", "view_added", "pin", "near_offer"}


def log_event(rec):
    if not LOGGING or not rec.get("session"):
        return
    rec = {"ts": round(time.time(), 3), **rec}
    with _log_lock:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")


def bento_record(session, spec):
    """What the person was shown, and what their question showed (the outcome measures read these)."""
    lit = spec.get("literacy") or {}
    cards = [{"id": c["id"], "lead": c.get("lead"), "data": c.get("from_data"), "seen": c.get("seen")}
             for t in spec.get("tiles", []) for c in t.get("supports", [])]
    fups = [it for t in spec.get("tiles", []) if t["type"] == "followups" for it in t["props"]["items"]]
    return {"session": session, "event": "bento", "arm": spec.get("supports_mode"), "prompt": spec.get("prompt"),
            "offtopic": bool(spec.get("offtopic")), "support": lit.get("support"), "support_by": lit.get("support_set_by"),
            "cards": cards, "followups": [{"id": f["id"], "check": f.get("check")} for f in fups],
            "tiles": [t["type"] for t in spec.get("tiles", [])],
            "lit": {"misreadings": [m["id"] for m in lit.get("misconceptions", [])],
                    "doubted": [m["id"] for m in lit.get("doubted", [])],
                    "uncertainty": bool(lit.get("uncertainty_cue")), "doubt": bool(lit.get("doubt_cue")),
                    "technical": len(lit.get("technical_terms", [])),
                    "said": sum(1 for x in (lit.get("facets") or {}).values() if x.get("value", 0) >= 1)}}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/health":
            out = {}
            for eid, e in decide.ENGINES.items():
                _, meta = decide.system_one("health check", {"ok": decide.noul("Is this a health check?")}, eid)
                out[eid] = {"label": e["label"], "ok": not meta["fallback"], "ms": meta["ms"]}
            return self._json(200, {"engines": out})
        if self.path.split("?")[0].startswith("/docs/"):
            return self._doc()
        return super().do_GET()

    def _doc(self):
        rel = urllib.parse.unquote(self.path.split("?")[0][len("/docs/"):])
        f = (DOCS / rel).resolve()
        ok = f.is_file() and f.parent == DOCS.resolve() and f.name in DOC_PAGES or \
            f.is_file() and f.parent == (DOCS / "gallery").resolve() and f.suffix == ".png"
        if not ok:
            return self._json(404, {"error": "not found"})
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8" if f.suffix == ".html" else "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path == "/api/log":
            try:
                n = int(self.headers.get("Content-Length", 0))
                req = json.loads(self.rfile.read(n) or b"{}")
                if req.get("event") in EVENTS:
                    log_event({k: req[k] for k in ("session", "event", "prompt", "card", "guess", "correct", "followup", "check", "support", "tile")
                               if k in req})
                return self._json(200, {"ok": True})
            except Exception as e:  # noqa: BLE001
                return self._json(400, {"error": str(e)})
        if self.path not in ("/api/compose", "/api/compare"):
            return self._json(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            prompt = (req.get("prompt") or "").strip()[:500]
            if not prompt:
                return self._json(400, {"error": "empty prompt"})
            if self.path == "/api/compare":
                return self._json(200, compose.compare(prompt))
            session = str(req.get("session") or "")[:64] or None
            spec = compose.compose(prompt, tuple(req.get("force_tiles") or ()), req.get("engine") or compose.DEFAULT_ENGINE,
                                   req.get("overrides") or None, history=(req.get("history") or [])[-5:],
                                   session=session, arm=req.get("arm"))
            log_event(bento_record(session, spec))
            return self._json(200, spec)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self._json(500, {"error": str(e)})


if __name__ == "__main__":
    engines = ", ".join(f"{k} @ {e['base']}" for k, e in decide.ENGINES.items())
    print(f"NAEP bento on http://localhost:{PORT}  (engines: {engines})")

    def _warm():  # the first request compiles model graphs and computes baselines (18 s on d1-2B); do it before anyone asks
        try:
            compose.compose("How did Texas do in 8th grade math since 2019?")
        except Exception as e:  # noqa: BLE001 - a cold first request is the fallback
            print(f"warm-up skipped: {e}")
    threading.Thread(target=_warm, daemon=True).start()
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
