"""Run once with a real key:  GEMINI_API_KEY=... python scripts/warm_llm.py
Asks the model about every held-out sentence and every recorded frame the offline reader does not fully understand, saves the accepted
answers to data/llm_cache.json, and prints offline vs LLM scores. Commit the file: the public demo then uses them for free."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gapwatch.ask import summary_facts                       # noqa: E402
from gapwatch.evaluate import reader_check                   # noqa: E402
from gapwatch.llm.cache import Cache                         # noqa: E402
from gapwatch.llm.client import Client                       # noqa: E402
from gapwatch.llm.jobs import Jobs                           # noqa: E402
from gapwatch.reader import read_offline                     # noqa: E402
from gapwatch.site import LABELS                             # noqa: E402
from gapwatch.watch import run_all                           # noqa: E402
from gapwatch.world import WORDING                           # noqa: E402

jobs = Jobs(Client(), Cache())
if not jobs.client.ready():
    sys.exit("Set GEMINI_API_KEY or GROQ_API_KEY first.")
texts = {t[0].upper() + t[1:] for views in WORDING["heldout"].values() for ts in views.values() for s in ts for p in LABELS.values() for t in [s.format(place=p.lower())]}
texts |= {t for t in (s.format(place="north fence") for v in WORDING["heldout"].values() for k in ("low", "day") for s in v[k])}
todo = sorted(t for t in texts if read_offline(t).unknown and jobs.cache.get("read", t) is None)
print(len(todo), "sentences to ask about")
jobs.client.daily_cap = 10_000
for n, t in enumerate(todo, 1):
    jobs.read(t)
    time.sleep(4.2)         # stays under 15 requests a minute on a free plan
    if n % 20 == 0:
        jobs.cache.save()
        print(n, "done,", len(jobs.rejected), "rejected by the guard,", jobs.client.log[-1])
for r in run_all(read=jobs.read_saved_only).values():
    jobs.summary(summary_facts(r))
jobs.cache.save()
for name, read in (("offline", read_offline), ("with LLM", jobs.read_saved_only)):
    s = reader_check("heldout", read)
    print(f"{name}: {s['right']}/{s['total']} right, {s['unsafe']} unsafe")
