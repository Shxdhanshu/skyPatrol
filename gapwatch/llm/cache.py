"""Persistent JSON cache for guard-approved model answers.
Committed to git so the public demo replays cached reads without spending quota."""
import hashlib
import json

from gapwatch.llm.prompts import VERSION
from gapwatch.site import ROOT

PATH = ROOT / "data/llm_cache.json"


class Cache:
    def __init__(self, path=PATH):
        self.path = path
        self.items = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}

    @staticmethod
    def key(job, text):
        return hashlib.sha256(f"{VERSION}|{job}|{text}".encode()).hexdigest()[:20]

    @staticmethod
    def norm_key(job, text):
        return hashlib.sha256(f"{VERSION}|{job}|{text.strip().lower()}".encode()).hexdigest()[:20]

    def get(self, job, text):
        hit = self.items.get(self.key(job, text))
        if hit is not None:
            return hit
        # Fall back to lowercase or sentence-cased match so capitalization differences reuse saved answers.
        hit = self.items.get(self.norm_key(job, text))
        if hit is not None or not text:
            return hit
        t = text.strip()
        for variant in (t[0].upper() + t[1:], t[0].lower() + t[1:]):
            hit = self.items.get(self.key(job, variant))
            if hit is not None:
                return hit
        return None

    def put(self, job, text, value):
        if len(self.items) < 20_000:
            self.items[self.key(job, text)] = value

    def save(self):
        self.path.write_text(json.dumps(self.items, indent=0, sort_keys=True), encoding="utf-8")
