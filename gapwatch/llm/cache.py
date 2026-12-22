"""Remembers accepted model answers. The file is committed, so the public demo replays them without spending quota."""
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

    def get(self, job, text):
        return self.items.get(self.key(job, text))

    def put(self, job, text, value):
        if len(self.items) < 20_000:
            self.items[self.key(job, text)] = value

    def save(self):
        self.path.write_text(json.dumps(self.items, indent=0, sort_keys=True), encoding="utf-8")
