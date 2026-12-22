# Build & Iteration Log

Engineering notes and defects caught during development and live testing of **SkyPatrol**.

## Design Evolution
1. Defined the core coverage-aware premise: a single-battery drone must weigh second-look confirmation against leaving other zones unwatched.
2. Added deterministic TOML alert rules separated from probabilistic LLM parsing, plus SQLite exact time/zone indexing and FTS5 full-text search.
3. Integrated dual-provider LLM fallback (**Gemini** `gemini-3.5-flash-lite` → **Groq** `openai/gpt-oss-120b`) with strict quote/evidence guardrails, case-insensitive caching, zero-dependency `.env` loading, and sanitized error reporting.
4. Added operator incident verdicts (`Confirm` / `False alarm`) backed by a hard safety floor so critical rules (`breach`, `tools`, `fire`, `person_down`) cannot be muted.
5. Rebuilt the operator console UI with live KPI telemetry, flight-path breadcrumbs, pulsing alert rings, timeline scrubber, keyboard shortcuts, and per-provider LLM health diagnostics.

## Defects Caught by Testing
| Issue | How It Showed | Resolution |
|---|---|---|
| Greedy score routing underperformed ring patrol | 100-night tuning sweep: 84.7% vs 86.9% recall | Kept plain ring ordering with gap-aware check-backs |
| Unfair fixed-loop baseline | Baseline caught 0 threats initially | Made high night views 30% clear and 10% confidently wrong on harmless objects |
| Benchmark timing read cached values | Sub-0.01 ms frame time | Cleared parser LRU cache per frame inside `build_results.py` |
| Capitalization mismatch bypassed `llm_cache.json` | Cached 157 entries still scored 25/40 offline | Added normalized lowercase/sentence-case fallback lookup in `Cache.get()` |
| Gemini `gemini-2.5-flash-lite` returned 404 | Live probe against `generativelanguage` | Switched default model to live `gemini-3.5-flash-lite` (confirmed 200 OK + tool calls) |
| Minor LLM field slips (`colour: "gloves"`, `tools: ["lock"]`) | Cache inspection | Added attribute normalization in `guard.py` before caching |
| "How many times" was answered with a frame count | Asking the brief's own F150 question | Visits saved to the index, new `visits` lookup |
| A van parked all night was logged as two visits | Checking visit counts against the scenario | A blurry view no longer counts as proof that something left |
| Every page returned 404 on Vercel | Running Vercel's build locally | Removed the catch-all rewrite in `vercel.json` |
| Redundant condition in `app.py` | Code review | Simplified `text[:1] + text[1:] in typed` to `text in typed` |
