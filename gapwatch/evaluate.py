"""Score the agent against the answer key. Used for the report, the results page and the tests."""
from statistics import mean

from gapwatch.site import ZONES
from gapwatch.watch import run
from gapwatch.world import random_night

POLICIES = {    # name -> which half of the idea is switched on
    "Fixed loop": dict(second_look=False, gap_aware=False),
    "+ second look": dict(second_look=True, gap_aware=False),
    "+ blind-spot routing": dict(second_look=False, gap_aware=True),
    "Both (Gapwatch)": dict(second_look=True, gap_aware=True),
}


def score(w, r):
    """Compare one run with the truth. Grace: an alert may come up to 2 minutes after the event ends."""
    threats = [a for a in w["actor"] if a["expect"] == "alert"]
    caught, waits, false = {}, [], []
    for al in r["alerts"]:
        # credit goes to the matching threat that started last
        hit = max((a for a in threats if a["zone"] == al["zone"] and al["rule"] in a["rules"] and a["t0"] <= al["t"] <= a["t1"] + 120),
                  key=lambda a: a["t0"], default=None)
        if hit is None:
            # a different rule firing on a real threat is a wrong label, not a false alarm
            if not any(a["zone"] == al["zone"] and a["t0"] <= al["t"] <= a["t1"] + 120 for a in threats):
                false.append(al)
        elif hit["id"] not in caught:
            caught[hit["id"]] = al
            waits.append((al["t"] - hit["t0"]) / 60)
    asked = [q for q in r["questions"] if q["status"] == "unresolved"]
    pointless = [q for q in asked if not any(a["zone"] == q["zone"] and a["t0"] - 60 <= q["opened"] <= a["t1"] + 60 for a in threats)]
    flagged = {a["id"] for a in threats if a["id"] in caught or
               any(a["zone"] == q["zone"] and a["t0"] - 60 <= q["opened"] <= a["t1"] + 60 for q in asked)}
    missed = [a["id"] for a in threats if a["id"] not in caught]
    risk = sum(z["risk"] for z in ZONES.values())
    return dict(threats=len(threats), caught=len(caught), missed=missed, false_alarms=len(false), false=[f["title"] for f in false],
                asks=len(asked), pointless_asks=len(pointless), flagged=len(flagged), waits=waits,
                longest_gap=mean(c["longest_min"] for c in r["coverage"].values()),
                unwatched=sum(r["coverage"][z]["unwatched_min"] * v["risk"] for z, v in ZONES.items()) / risk / ((w["t1"] - w["t0"]) / 60))


def total(rows):
    th, ca, fa = (sum(r[k] for r in rows) for k in ("threats", "caught", "false_alarms"))
    waits = sorted(x for r in rows for x in r["waits"])
    return dict(nights=len(rows), threats=th, caught=ca, recall=round(100 * ca / th, 1) if th else None,
                false_per_night=round(fa / len(rows), 2), precision=round(100 * ca / (ca + fa), 1) if ca + fa else None,
                asks_per_night=round(sum(r["asks"] for r in rows) / len(rows), 2),
                pointless_per_night=round(sum(r["pointless_asks"] for r in rows) / len(rows), 2),
                caught_or_asked=round(100 * sum(r["flagged"] for r in rows) / th, 1) if th else None,
                median_wait_min=round(waits[len(waits) // 2], 1) if waits else None,
                longest_gap_min=round(mean(r["longest_gap"] for r in rows), 1),
                unwatched_pct=round(100 * mean(r["unwatched"] for r in rows), 1))


def compare(seeds, wording="dev", read=None):
    out = {}
    for name, flags in POLICIES.items():
        rows = []
        for s in seeds:
            w = random_night(s, wording)
            rows.append(score(w, run(w, seed=s, **flags, **({"read": read} if read else {}))))
        out[name] = total(rows)
    return out
