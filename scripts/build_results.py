"""One command that rebuilds every number in the report:  python scripts/build_results.py
Final nights use seeds 9000+, which were never looked at while tuning (tuning used 1000-1099)."""
import json
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gapwatch import evaluate, planner                       # noqa: E402
from gapwatch.llm import prompts                             # noqa: E402
from gapwatch.llm.cache import Cache                         # noqa: E402
from gapwatch.llm.client import PROVIDERS, Client            # noqa: E402
from gapwatch.llm.jobs import Jobs                           # noqa: E402
from gapwatch.reader import _read, read_offline                     # noqa: E402
from gapwatch.site import ROOT                               # noqa: E402
from gapwatch.watch import Analyst, run_all                  # noqa: E402
from gapwatch.world import WATCHES                           # noqa: E402

NIGHTS = int(sys.argv[1]) if len(sys.argv) > 1 else 200
seeds = range(9000, 9000 + NIGHTS)
jobs = Jobs(Client(env={}), Cache())
out = dict(nights=NIGHTS, first_seed=9000, built=time.strftime("%Y-%m-%d"), python=platform.python_version())
out["dev"] = evaluate.compare(seeds)
out["heldout"] = evaluate.compare(seeds, "heldout")
out["reader"] = {w: evaluate.reader_check(w, read_offline) for w in ("dev", "heldout")}
saved = sum(1 for r in evaluate.reader_check("heldout", jobs.read_saved_only)["rows"] if r["by"] == "llm-cache")
out["llm"] = None       # stays empty until scripts/warm_llm.py has been run with a real key
if saved:
    out["llm"] = dict(reader=evaluate.reader_check("heldout", jobs.read_saved_only), nights=evaluate.compare(seeds, "heldout", jobs.read_saved_only))

runs = run_all()
out["watches"] = {k: {a: b for a, b in evaluate.score(WATCHES[k], r).items() if a != "wait_by"} for k, r in runs.items()}

frames = [(s, r) for r in runs.values() for s in r["steps"] if s["id"]]
agent, n = Analyst(), 0
began = time.perf_counter()
for r in runs.values():
    agent = Analyst()
    for s in r["steps"]:
        if s["id"]:
            _read.cache_clear()     # real frames never repeat word for word, so do not time the cache
            agent.observe(s["id"], s["t"], s["text"], s["telemetry"], s["view"], True, True)
            n += 1
ms = 1000 * (time.perf_counter() - began) / n
held = [s for s in runs["night-18"]["steps"] if s["id"]]
share = sum(bool(read_offline(s["text"]).unknown) for s in held) / len(held)
looks_month = round(len(frames) / sum((r["end"] - r["start"]) / 3600 for r in runs.values()) * 24 * 30)
tok_in, tok_out = len(prompts.READ_FRAME) // 4 + 25, 130
pin, pout = PROVIDERS["gemini"]["price"]
out["scale"] = dict(frames=n, ms_per_frame=round(ms, 2), frames_per_second=round(1000 / ms), looks_per_month=looks_month, share_needing_llm=round(share, 2),
                    text_dollars_month=round(looks_month * share * (tok_in * pin + tok_out * pout) / 1e6, 2),
                    picture_dollars_month=round(looks_month * ((len(prompts.PICTURE) // 4 + 1100) * pin + 60 * pout) / 1e6, 2),
                    assumed=dict(tokens_in=tok_in, tokens_out=tok_out, picture_tokens=1100, picture_out=60, model=PROVIDERS["gemini"]["model"]))
charges = {}
for c in (40, 50, 60, 75, 95):
    planner.SHORT_CHARGE, keep = c, planner.SHORT_CHARGE
    rows = [evaluate.score(w, evaluate.run(w, seed=s)) for s in range(1000, 1060) for w in [evaluate.random_night(s)]]
    charges[c] = {k: v for k, v in evaluate.total(rows).items() if k in ("recall", "longest_gap_min", "false_per_night")}
    planner.SHORT_CHARGE = keep
out["charge_sweep"] = charges
(ROOT / "data/results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
for k in ("dev", "heldout"):
    print(k)
    for name, row in out[k].items():
        print("  ", name, row)
print("reader", {k: (v["right"], v["total"], v["unsafe"]) for k, v in out["reader"].items()})
print("watches", {k: (v["caught"], v["threats"], v["missed"], v["false"], v["pointless_asks"]) for k, v in out["watches"].items()})
print("scale", out["scale"])
print("charge", charges)
