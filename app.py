"""Web API and page. Nothing is stored per visitor: the browser sends its list of actions and the watch is replayed exactly.
So every visitor has a private session, a restart loses nothing, and it runs on serverless hosting that never sleeps."""
import base64
import binascii
import json
import time
from collections import defaultdict, deque
from functools import lru_cache
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from gapwatch.ask import ask, summary_facts
from gapwatch.index import Index
from gapwatch.llm.cache import Cache
from gapwatch.llm.client import Client, LLMUnavailable
from gapwatch.llm.jobs import Jobs
from gapwatch.rules import RULES
from gapwatch.site import LABELS, ROOT, SITE, ZONES
from gapwatch.watch import run
from gapwatch.world import WATCHES, WORDING

app = FastAPI(title="SkyPatrol")
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response
jobs = Jobs(Client(), Cache())
Zone = Literal["main_gate", "garage", "parking", "loading_bay", "east_fence", "north_fence", "chemical_store"]
TITLES = {k: v["title"] for k, v in WATCHES.items()}


class Input(BaseModel):
    type: Literal["sighting", "command"]
    at: float = Field(ge=0, le=200_000)
    zone: Zone | Literal["dock"]
    text: str = Field("", max_length=300)
    truth: str = Field("", max_length=20)
    view: Literal["patrol", "thermal", "low"] = "patrol"


class Session(BaseModel):
    watch: str = "night-17"
    second_look: bool = True
    gap_aware: bool = True
    inputs: list[Input] = Field(default_factory=list, max_length=12)
    decisions: dict[str, Literal["approved", "declined"]] = Field(default_factory=dict, max_length=60)
    verdicts: dict[str, Literal["confirmed", "false_alarm"]] = Field(default_factory=dict, max_length=60)


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=300)
    session: Session = Session()


class Picture(BaseModel):
    data: str = Field(max_length=4_000_000)
    mime: Literal["image/jpeg", "image/png", "image/webp"]


hits = defaultdict(deque)


def limit(request, name, per_minute):
    """Simple per-visitor limit. It is per server process, which is enough to protect the free quota together with the daily cap."""
    who = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0]
    q, now = hits[(name, who)], time.time()
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= per_minute:
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    q.append(now)
    if len(hits) > 5000:
        hits.clear()


@lru_cache(maxsize=1)
def recorded():
    """The five recorded watches in order, each remembering the ones before it."""
    history, out = [], {}
    for wid in WATCHES:
        out[wid] = run(wid, history=list(history), read=jobs.read_saved_only)
        out[wid]["history_before"] = list(history)
        history += out[wid]["memory"].export(out[wid]["night"])
    return out


def replay(s: Session):
    if s.watch not in WATCHES:
        raise HTTPException(404, "No such watch.")
    if s.second_look and s.gap_aware and not s.inputs and not s.decisions and not s.verdicts:
        return recorded()[s.watch]
    for i in s.inputs:
        if i.type == "sighting" and (len(i.text.strip()) < 3 or i.zone == "dock" or i.truth and i.truth not in WORDING["dev"]):
            raise HTTPException(422, "A sighting needs a place and a short description.")
    typed = {i.text for i in s.inputs}

    def read(text):     # only words typed by the visitor may trigger a live model call
        return jobs.read(text, live=text in typed or (text[:1].lower() + text[1:]) in typed)

    out = run(s.watch, s.second_look, s.gap_aware, inputs=[i.model_dump() for i in s.inputs], decisions=s.decisions,
              history=recorded()[s.watch]["history_before"], read=read)
    if s.verdicts:
        for inc in out["incidents"]:
            v = s.verdicts.get(inc["id"])
            if v == "confirmed":
                inc["verdict"] = "confirmed"
            elif v == "false_alarm":
                inc["verdict"] = "false_alarm" if inc.get("can_mute", False) else "false_alarm_kept_active"
    return out


def public(r):
    facts = summary_facts(r)
    polished = jobs.cache.get("summary", facts)
    return {k: v for k, v in r.items() if k not in ("memory", "history_before")} | dict(summary=polished or facts, summary_by="llm" if polished else "offline")


@app.get("/api/site")
def site():
    return dict(name=SITE["name"], zones=ZONES, rules=RULES, llm=jobs.client.status()["on"],
                llm_providers=jobs.client.status()["providers"],
                watches=[dict(id=k, title=w["title"], story=w["story"], start=w["t0"], end=w["t1"]) for k, w in WATCHES.items()])


@app.post("/api/run")
def api_run(s: Session, request: Request):
    limit(request, "run", 60)
    return public(replay(s))


@app.get("/api/search")
def api_search(q: str, request: Request, watch: str | None = None):
    limit(request, "search", 40)
    index = Index()
    for wid, r in recorded().items():
        if not watch or wid == watch:
            index.add(r)
    return dict(query=q, fts=index.has_fts, results=index.search_text(q, watch=watch))


@app.post("/api/ask")
def api_ask(q: Question, request: Request):
    limit(request, "ask", 10)
    index, now = Index(), replay(q.session)
    for wid, r in recorded().items():
        index.add(now if wid == q.session.watch else r)
    return ask(q.question, index, TITLES, q.session.watch, jobs)


@app.post("/api/summary")
def api_summary(s: Session, request: Request):
    limit(request, "ask", 10)
    facts = summary_facts(replay(s))
    polished = jobs.summary(facts)
    return dict(summary=polished or facts, by="llm" if polished else "offline", facts=facts)


@app.post("/api/picture")
def api_picture(p: Picture, request: Request):
    limit(request, "picture", 4)
    try:
        data = base64.b64decode(p.data, validate=True)
    except binascii.Error:
        raise HTTPException(422, "That file could not be read as a picture.") from None
    try:
        text = jobs.picture(data, p.mime)
    except LLMUnavailable as e:
        raise HTTPException(503, f"Pictures need a vision model and none is available ({e}). Type what the camera sees instead.") from None
    return dict(text=text)


@app.get("/api/results")
def results():
    return json.loads((ROOT / "data/results.json").read_text(encoding="utf-8"))


@app.get("/api/health")
def health():
    return dict(ok=True, llm=jobs.client.status(), rejected=jobs.rejected)


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def page():
    return FileResponse(ROOT / "web/index.html")


app.mount("/", StaticFiles(directory=ROOT / "web"), name="web")
