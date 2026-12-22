# SkyPatrol

**A coverage-aware drone security analyst** built for fixed sites with one drone and one battery.

**[Live Demo → https://skypatrol-rho.vercel.app](https://skypatrol-rho.vercel.app)** · [Results](#core-results) · [Architecture](#architecture) · [Quick Start](#quick-start) · [API](#api-reference)

SkyPatrol solves two problems static cameras cannot:

1. **Verifies before it alarms.** Unclear or high-altitude night sightings trigger a low-altitude or thermal follow-up pass before raising an alert.
2. **Tracks what went unseen.** *"No one detected — zone was unwatched from 00:10 to 00:22"* is kept strictly separate from *"nobody was there."*

Every extra close-up look spends battery and time that another zone goes unwatched. SkyPatrol scores patrol stops, follow-up checks, and check-backs on one scale and measures that trade-off across 200 unseen simulated nights.

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel-000000?logo=vercel&logoColor=white)](https://skypatrol-rho.vercel.app)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![SQLite FTS5](https://img.shields.io/badge/SQLite-FTS5%20Search-003B57?logo=sqlite&logoColor=white)
![Gemini + Groq](https://img.shields.io/badge/LLM-Gemini%20%E2%86%92%20Groq%20Fallback-f59e0b)
![CI](https://img.shields.io/badge/tests-86%20passing-10b981)

---

## Core Results

Evaluated on **200 unseen simulated nights** (606 planted threats, seeds `9000–9199`, never used during tuning). Rebuild anytime with:

```bash
python scripts/build_results.py
```

### Standard wording (200 nights)

| Policy | Threats caught | False alarms / night | Handed to human / night | Max blind gap |
|---|---:|---:|---:|---:|
| Fixed loop | 65.2% | 1.64 | 23.6 | 29.0 min |
| + Second look | 81.4% | 0.03 | 0.72 | 30.0 min |
| + Blind-spot handling | 67.7% | 1.69 | 25.9 | 14.4 min |
| **Both (SkyPatrol)** | **89.8%** | **0.07** | **0.35** | **15.9 min** |

### Held-out wording (unseen phrasing, 200 nights)

| Configuration | Sentences understood | Recall | False alarms / night | Handed to human / night | Max blind gap |
|---|---:|---:|---:|---:|---:|
| Offline parser only | `25 / 40` (0 unsafe) | 64.2% | 0.98 | 3.42 | 19.4 min |
| **+ LLM fallback (Gemini → Groq)** | **`37 / 40` (0 unsafe)** | **79.5%** | 1.61 | **1.75** | **17.4 min** |

Adding the LLM lifts held-out threat recall by **+15.3 points** and nearly halves unresolved escalations (`3.42 → 1.75/night`), with accepted readings cached in `data/llm_cache.json` so the live demo works without burning quota. *(The uptick in false alarms reflects a known trade-off: some harmless held-out phrasing was parsed into active objects without matching an exemption role like `guard`/`courier`.)*

---

## Key Features

- **Cheap-first hybrid parsing:** Fast deterministic parser handles known phrasing in <1 ms; unfamiliar wording routes to **Gemini** with automatic failover to **Groq** on `429`/`5xx`/timeouts.
- **Evidence-checked LLM guardrails:** LLM outputs must pass Pydantic schema validation, exact substring quoting, and cannot erase a danger found offline. Q&A answers must cite real frame IDs and timestamps returned by SQLite tools.
- **Deterministic alert rules (`data/rules.toml`):** Models only describe frames — fixed rules decide severity, incidents, and required human approvals.
- **Operator verdicts with a hard safety floor:** Operators can confirm incidents or dismiss suppressible `medium`/`high` alerts as false alarms. Critical rules (`breach`, `tools`, `fire`, `person_down`) can never be silenced.
- **Visit counting and recommendations:** "How many times did the F150 come?" returns visits with times, not frames. Every rule carries fixed advice, shown on each incident and used in answers; the LLM may only repeat it.
- **SQLite exact index + FTS5 search:** Exact time/zone/coverage queries combined with `/api/search` FTS5 full-text lookup (automatic `LIKE` fallback if FTS5 is absent).
- **Interactive tactical console (`web/`):**
  - Live KPI strip (battery, wind safety envelope, site coverage %, max blind gap, active alerts)
  - Site map with flight-path breadcrumbs and pulsing alert rings
  - Clickable coverage timeline + drag scrubber + keyboard shortcuts (`Space`, `←/→`, `N`)
  - Live alarm injection, drone tasking, photo analysis endpoint, ablation switches, and per-provider LLM health card

---

## Architecture

```mermaid
flowchart LR
  T["Telemetry (GPS, alt, battery, wind)"] --> Z["Zone Localization"]
  F["Frame Text / Uploaded Photo"] --> R["Offline Parser"]
  R -- "unknown words" --> L["Gemini -> Groq + Guardrails"]
  R --> M["Memory (entities, coverage gaps, open checks)"]
  L --> M
  Z --> M
  M --> J["Deterministic Rules (TOML)"]
  J --> I["Incidents + Safety Floor Verdicts"]
  I --> A1["Auto: track, save evidence"]
  I --> A2["Approval: siren, guard, fire, medic"]
  M --> P["Planner (ring + second look + check-backs)"]
  P --> D(("Drone")) --> T & F
  M & I --> S[("SQLite + FTS5 Index")] --> Q["Grounded Q&A + Search + Summary"]
```

---

## Quick Start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

cp .env.example .env   # optional: add GEMINI_API_KEY and/or GROQ_API_KEY
uvicorn app:app --reload   # http://localhost:8000
pytest -q                  # 86 tests, runs fully offline
```

`.env` is automatically loaded by `gapwatch/llm/client.py` (zero extra dependencies) and ignored by `.gitignore`. **Never commit API keys.**

To refresh the committed LLM cache and benchmark JSON with live keys:

```bash
python scripts/warm_llm.py
python scripts/build_results.py
```

---

## API Reference

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/site` | Site zones, watches, rules, and LLM online status |
| `POST` | `/api/run` | Replay a watch with optional injected alarms, drone commands, ablation flags, approvals, and operator verdicts |
| `POST` | `/api/ask` | Grounded Q&A over SQLite tools with verified frame citations |
| `GET` | `/api/search?q=...` | SQLite FTS5 full-text search across recorded frames |
| `POST` | `/api/summary` | One-sentence fact-checked watch summary |
| `POST` | `/api/picture` | Describe an uploaded JPEG/PNG/WebP image via Gemini Vision |
| `GET` | `/api/results` | Precomputed 200-night ablation, held-out LLM, charge-sweep, and cost benchmarks |
| `GET` | `/api/health` | Health probe + per-provider LLM call stats, latency, cost, and guardrail rejections |

---

## Deployment

Included configs support one-click hosting on **Render** (`render.yaml`), **Docker / Cloud Run / Fly.io / Railway** (`Dockerfile`), and **Vercel** (`vercel.json` + `.vercelignore`).

Set these environment variables in your host's dashboard (never in Git):

- `GEMINI_API_KEY` *(optional)* — primary provider (`gemini-3.5-flash-lite`, supports image analysis)
- `GROQ_API_KEY` *(optional)* — automatic fallback (`openai/gpt-oss-120b`)
- `LLM_ORDER` — defaults to `gemini,groq`
- `LLM_DAILY_CAP` — defaults to `400`

---

## Real vs. Simulated

- **Real:** frame parsing, LLM failover & guardrails, entity memory, gap tracking, TOML rule engine, incident grouping & safety floor, SQLite/FTS5 index, grounded Q&A, evaluation harness, FastAPI backend, web console.
- **Simulated:** site layout, drone kinematics, battery/wind dynamics, camera captions, siren/guard dispatch actions.

## Known Limits

- Three held-out sentences pass the offline dictionary with zero `unknown` words, so the LLM fallback is not triggered on them.
- Night sightings are matched by description; two identically dressed people in the same zone within 12 minutes can merge.
- Staff/guard uniforms are trusted at face value in the current ruleset.
- Rate limiting (`app.py`) is in-memory per server process.
