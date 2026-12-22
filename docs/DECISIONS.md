# Decision log

All on 2026-12-22. "Tuning nights" are random nights with seeds 1000 to 1099. Final numbers use seeds 9000 to 9199.

| Decision | Alternatives | Why |
|---|---|---|
| Combine second looks with tracking what was not seen | Only one of them; learning from dismissed alerts | They compete for the same battery, so together they make a real decision to study. In a rough keyword count of 35 public submissions' READMEs, none mentioned blind spots |
| Rules decide alerts, models only describe | Let the LLM judge severity | Same input, same alert, and every alert names its rule and frames |
| Not understood means "unclear", never "empty" | Treat unknown text as nothing | A wrong "unclear" costs a look. A wrong "empty" misses a break-in |
| Confirm high night views up close before alerting | Alert at once | On the final nights second looks cut false alarms from 1.64 to 0.03 a night |
| If a close look is impossible and it is urgent, alert as "not confirmed" and come back | Wait | Fire or a break-in cannot wait for a charge. The alert is withdrawn if it was wrong |
| Take off again at 50% battery | Charge to 95% | Same share of time in the air, half the longest blind spell. 40 to 60% score about the same |
| Plain ring route | Score picks any zone; plan several stops ahead | Both were tried and lost, see below |
| SQLite | Vector database | Questions are about time, place and object. Vectors lose exact times |
| No LangChain or LangGraph | Use one | The loop is short and the LLM has 4 jobs. A framework would hide what I need to explain |
| Plain HTTP to Gemini, then Groq | One vendor's SDK | Both speak the same format, so a backup provider needs no extra code |
| LLM only for unknown words | LLM on every frame | About 57% of unseen-wording frames need it |
| Browser sends its actions, server replays the watch | Store sessions on the server | Private to each visitor, survives restarts, suits serverless hosting |
| FastAPI and one plain web page | Streamlit | A live map and a clickable timeline are awkward in Streamlit |

## Tried and dropped

100 tuning nights, second look on:

| Route idea | Threats caught |
|---|---|
| Best-scoring zone next, 60% charge | 84.7% |
| Same, thinking 1 / 2 / 3 stops ahead | 76.1% / 75.8% / 51.3% |
| Plain ring, 60% charge | 86.9% |
| Plain ring, 50% charge | 91.7% |

The "smart" route zigzagged and got fewer looks. Planning ahead kept putting off far zones. The gain came from shorter flights.

The first simulator was also unfair: high night views were never clear, so the fixed loop scored 0% by design. High views are now clear 30% of the time, and confidently wrong 10% of the time for harmless things.

The final nights were changed once. The first set (5000 to 5199) gave 61.3% and 90.7%. After that I raised the weight of open questions, so I moved to new seeds to keep the final set unseen.
