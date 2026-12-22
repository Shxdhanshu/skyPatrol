"""Nothing a model says is used until it passes these checks."""
import json
import re

from pydantic import ValidationError

from gapwatch.models import FrameReading, Reading
from gapwatch.reader import CLOTHES, COLOURS

FRAME_ID = re.compile(r"\b[DNR]\d+-\d+\b")
CLOCK = re.compile(r"\b\d{1,2}:\d{2}\b")
NUMBER = re.compile(r"\d+")
NON_TOOLS = {"lock", "door", "gate", "fence", "mesh", "wall", "wire", "ground", "floor", "bag", "box"}


def _plain(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _normalize(r: Reading) -> Reading:
    """Drop obvious attribute slips returned by LLMs (e.g. clothing words placed in colour)."""
    if r.colour:
        words = r.colour.lower().split()
        colour = next((w for w in words if w in COLOURS), None)
        garment = next((w for w in words if w in CLOTHES and w != "gloves"), None)
        if garment and not r.clothing:
            r.clothing = garment
        r.colour = colour
    if r.tools:
        r.tools = [t for t in r.tools if t.strip().lower() not in NON_TOOLS]
    return r


def frame_reading(raw, text, offline):
    """Valid records only, and only if the words they quote are really in the frame text. None = reject everything."""
    try:
        items = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M))["readings"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    if not isinstance(items, list):
        return None
    good = []
    for item in items[:8]:
        try:
            r = Reading(**{k: v for k, v in item.items() if v is not None})
        except (ValidationError, TypeError, AttributeError):
            continue
        if r.quote and _plain(r.quote) in _plain(text):
            r.vague = r.vague or r.kind == "unclear"
            good.append(_normalize(r))
    if items and not good:
        return None
    # the model may add a danger but never remove one that the offline reader found
    for r in offline.readings:
        danger = r.kind == "fire" or r.activity in ("cutting", "climbing", "forcing", "lying")
        if danger and not any(g.kind == r.kind and (r.kind == "fire" or g.activity == r.activity) for g in good):
            return None
    return FrameReading(readings=good, source="llm")


def answer_problem(answer, evidence, question=""):
    """Why an answer must not be shown, or None if every frame id and time came from tools or the user's question."""
    text = json.dumps(evidence) + "\n" + (question or "")
    if not answer.strip():
        return "empty answer"
    for pattern, what in ((FRAME_ID, "frame"), (CLOCK, "time")):
        extra = set(pattern.findall(answer)) - set(pattern.findall(text))
        if extra:
            return f"mentions a {what} that is not in the evidence: {', '.join(sorted(extra))}"
    return None


def summary_problem(summary, facts):
    extra = set(NUMBER.findall(summary)) - set(NUMBER.findall(facts))
    if extra:
        return f"contains numbers that are not in the facts: {', '.join(sorted(extra))}"
    if len(summary.split()) > 60 or "\n" in summary.strip():
        return "not one short sentence"
    for word in ("fire", "smoke", "police", "weapon", "gun", "injur", "arrest", "stolen"):
        if word in summary.lower() and word not in facts.lower():
            return f"mentions '{word}', which is not in the facts"
    return None
