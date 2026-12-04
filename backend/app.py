"""FastAPI server. Run from the repo root:  uvicorn backend.app:app --reload
(or from backend/:  uvicorn app:app --reload)"""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import pathlib
import sys

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = HERE.parent
load_dotenv(ROOT / ".env")

import llm  # noqa: E402
import tutor  # noqa: E402

app = FastAPI(title="MirrorStep: maths tutor prototype")

# ---------- production guards ----------
MAX_LINES, MAX_LINE_CHARS, MAX_REPLY_CHARS = 30, 300, 500
CHECK_TIMEOUT_S = 10          # SymPy can occasionally take very long on odd input: never hang the request
_pool = ThreadPoolExecutor(max_workers=8)
_hits: dict[str, deque] = defaultdict(deque)


def rate_limit(request: Request, key: str, limit: int, per_s: int = 60):
    """Small in-memory limit per IP so nobody can burn the Gemini quota. (Use Redis when running >1 instance.)"""
    ip = request.client.host if request.client else "?"
    q, now = _hits[f"{key}:{ip}"], time.time()
    while q and now - q[0] > per_s:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    q.append(now)


def with_timeout(fn, *args):
    try:
        return _pool.submit(fn, *args).result(timeout=CHECK_TIMEOUT_S)
    except FutureTimeout:
        raise HTTPException(504, "That line took too long to check. Try writing it more simply, e.g. one step per line.")


class StartReq(BaseModel):
    problem_text: str = ""
    mode: str = "solve"
    start: str = ""
    params: dict = {}
    steps: list[str]
    corrected_steps: list[str] = []
    boxes: list = []
    lang: str = "en"


class ReplyReq(BaseModel):
    session_id: str
    text: str
    lang: str = "en"


@app.post("/api/read")
async def read(request: Request, image: UploadFile = File(...)):
    rate_limit(request, "read", limit=15)
    if image.content_type and not image.content_type.startswith("image/"):
        raise HTTPException(415, "Please upload a photo (JPG or PNG).")
    data = await image.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, "Image too large (max 8 MB)")
    try:
        out = llm.read_attempt(data, image.content_type or "image/jpeg")
        if not out.get("steps") and not out.get("start"):
            raise HTTPException(422, "I couldn't find any maths in that photo. Try a clearer, closer photo "
                                     "in good light, with the question and your working in the frame.")
        return out
    except HTTPException:
        raise
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Could not read the photo: {e}")


@app.post("/api/start")
def start(req: StartReq, request: Request):
    rate_limit(request, "start", limit=40)
    steps = [s.strip()[:MAX_LINE_CHARS] for s in req.steps if s.strip()][:MAX_LINES]
    if not steps and not req.start.strip():
        raise HTTPException(400, "I couldn't find a maths question or any working in that photo. "
                                 "Try a clearer, closer photo, or type the question as line 1.")
    problem = {"mode": req.mode, "start": req.start, "params": req.params, "text": req.problem_text}
    s = with_timeout(tutor.start, problem, steps, req.corrected_steps[:MAX_LINES], req.boxes[:MAX_LINES])
    return {**tutor.public_state(s), "message": llm.restyle(s.log[-1][1], req.lang)}


@app.post("/api/reply")
def reply(req: ReplyReq, request: Request):
    rate_limit(request, "reply", limit=60)
    if req.session_id not in tutor.SESSIONS:
        raise HTTPException(404, "Session expired, please start again")
    s, msg = with_timeout(tutor.reply, req.session_id, req.text[:MAX_REPLY_CHARS])
    return {**tutor.public_state(s), "message": llm.restyle(msg, req.lang)}


@app.get("/api/config")
def config():
    return {"translate": bool(os.getenv("GEMINI_API_KEY"))}


@app.get("/api/samples")
def samples():
    return json.loads((ROOT / "samples" / "samples.json").read_text(encoding="utf-8"))  # explicit: Windows defaults to cp1252


app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


@app.get("/")
def index():
    return FileResponse(ROOT / "frontend" / "index.html")
