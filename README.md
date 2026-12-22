# Gapwatch

A drone security analyst for a fixed site. It does two things a fixed camera cannot:

1. **It checks before it alarms.** An unclear or worrying night sighting makes the drone switch to thermal or fly low first.
2. **It knows what it has not seen.** "I did not see anyone, but I was not looking from 00:10 to 00:22" is a different answer from "nobody was there".

There is one drone and one battery, so a second look in one place leaves another place unwatched. The agent has to choose, and that choice is measured.

## Results

200 random simulated nights, 606 hidden threats, seeds never used for tuning. Rebuild with `python scripts/build_results.py`.

| How the drone works | Threats caught | False alarms a night | Sent to a person a night | Longest time a place is unseen |
|---|---|---|---|---|
| Fixed loop | 65.2% | 1.64 | 23.6 | 29 min |
| + second look | 81.4% | 0.03 | 0.72 | 30 min |
| + blind-spot handling | 67.7% | 1.72 | 25.9 | 14.4 min |
| **Both** | **89.8%** | **0.07** | **0.35** | **15.9 min** |

**Where it breaks:** on wording it was never tuned on, with no language model, it catches 63.4% with 0.98 false alarms a night. The offline reader fully understands 25 of 40 new sentences; none of the other 15 are read as "nothing there".
**Not measured yet:** the same test with a language model. It needs an API key.

## Run it

```bash
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app:app --reload        # http://localhost:8000
pytest -q                       # 65 tests, no network needed
```

Optional language model: set `GEMINI_API_KEY` or `GROQ_API_KEY` in your environment (all settings are listed in `.env.example`), then run once:

```bash
python scripts/warm_llm.py      # reads the unseen wording, saves accepted answers, prints offline vs LLM scores
python scripts/build_results.py # adds the "with the language model" results
```

## How it works

```mermaid
flowchart LR
  T[Telemetry: GPS, height, battery, wind] --> Z[Which place?]
  F[Frame text or photo caption] --> R[Offline reader]
  R -- unknown words --> L[Language model + checks]
  R --> M[Memory: who, what, when looked]
  L --> M
  Z --> M
  M --> J[Rules]
  J --> I[Incidents]
  I --> A1[Automatic: track, save evidence]
  I --> A2[Needs a person: siren, guard, emergency call]
  M --> P[Planner: next stop, second look or check-back]
  P --> D((Drone)) --> T & F
  M & I --> S[(SQLite index)] --> Q[Questions, search, summary]
```

| File | Job |
|---|---|
| `gapwatch/world.py` | Simulator. The only file that knows the truth |
| `gapwatch/reader.py` | Text to structured records, offline |
| `gapwatch/memory.py` | Who and what was seen, where the drone looked, open questions |
| `gapwatch/rules.py`, `data/rules.toml` | Alerts, incidents, actions |
| `gapwatch/planner.py` | Where to look next, and the safety limits |
| `gapwatch/watch.py` | The loop that joins them |
| `gapwatch/index.py`, `ask.py` | Frame index and follow-up questions |
| `gapwatch/llm/` | Everything that talks to a language model: client, prompts, guard, cache, jobs |
| `gapwatch/evaluate.py` | Scoring against the answer key |
| `app.py`, `web/` | API and dashboard |

## What is real and what is simulated

Real: reading, memory, rules, planning, search, answers, scoring. Simulated: site, drone, battery, wind, camera text, siren, guard.
How clear each camera view is was set by hand (`world.py`), so the results show that the *decisions* help, not how accurate a real camera is.

## Limits

- The unseen wording and the reader were written by the same AI assistant. It is separate text, committed first, but not independent people's wording.
- Night sightings are matched by description. Two similar men in one place minutes apart can be merged.
- A poor view of something already identified counts as the same thing for 12 minutes. Someone could hide behind that.
- A guard or staff uniform is trusted. A thief in a uniform would not alert.
- One drone still leaves each place unwatched about three quarters of the time.
- The per-visitor request limit is per server process.

## Deploying

`app.py` exposes a FastAPI `app` and keeps no per-visitor data on the server, so it should suit Vercel or any Python host
(`uvicorn app:app --host 0.0.0.0 --port $PORT`). **Not deployed or tested on a host yet.** Set API keys in the host's settings, never in the repo.
