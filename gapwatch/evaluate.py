"""Score the agent against the answer key. Used for the report, the results page and the tests."""
from statistics import mean

from gapwatch.site import ZONES
from gapwatch.watch import run
from gapwatch.world import random_night

POLICIES = {    # name -> which half of the idea is switched on
    "Fixed loop": dict(second_look=False, gap_aware=False),
    "+ second look": dict(second_look=True, gap_aware=False),
    "+ blind-spot handling": dict(second_look=False, gap_aware=True),
    "Both (Gapwatch)": dict(second_look=True, gap_aware=True),
}


def score(w, r):
    """Compare one run with the truth. Grace: an alert may come up to 2 minutes after the event ends."""
    threats = [a for a in w["actor"] if a["expect"] == "alert"]
    caught, waits, wait_by, false = {}, [], {}, []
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
            wait_by[f"{w['id']}/{hit['id']}"] = waits[-1]
    asked = [q for q in r["questions"] if q["status"] == "unresolved"]
    pointless = [q for q in asked if not any(a["zone"] == q["zone"] and a["t0"] - 60 <= q["opened"] <= a["t1"] + 60 for a in threats)]
    flagged = {a["id"] for a in threats if a["id"] in caught or
               any(a["zone"] == q["zone"] and a["t0"] - 60 <= q["opened"] <= a["t1"] + 60 for q in asked)}
    missed = [a["id"] for a in threats if a["id"] not in caught]
    risk = sum(z["risk"] for z in ZONES.values())
    return dict(threats=len(threats), caught=len(caught), missed=missed, false_alarms=len(false), false=[f["title"] for f in false],
                asks=len(asked), pointless_asks=len(pointless), flagged=len(flagged), waits=waits, wait_by=wait_by, withdrawn=sum(bool(f["withdrawn"]) for f in false),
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
                withdrawn_per_night=round(sum(r["withdrawn"] for r in rows) / len(rows), 2),
                median_wait_min=round(waits[len(waits) // 2], 1) if waits else None,
                longest_gap_min=round(mean(r["longest_gap"] for r in rows), 1),
                unwatched_pct=round(100 * mean(r["unwatched"] for r in rows), 1))


def compare(seeds, wording="dev", read=None):
    """Fly the same nights with each policy. `same_threats_wait` compares speed only on threats that every policy caught."""
    out, by = {}, {}
    for name, flags in POLICIES.items():
        rows = []
        for s in seeds:
            w = random_night(s, wording)
            rows.append(score(w, run(w, seed=s, **flags, **({"read": read} if read else {}))))
        out[name] = total(rows)
        by[name] = {k: v for r in rows for k, v in r["wait_by"].items()}
    shared = set.intersection(*(set(v) for v in by.values()))
    for name in out:
        out[name].update(same_threats=len(shared), same_threats_wait=round(mean(by[name][k] for k in shared), 1) if shared else None)
    return out


# What each wording must be understood as. Close or clear views must give the right kind and action.
MUST_READ = {
    "cutter": ("person", "cutting"), "climber": ("person", "climbing"), "prowler": ("person", "loitering"), "lockpicker": ("person", "forcing"),
    "fire": ("fire", None), "gate_open": ("gate", None), "person_down": ("person", "lying"), "van": ("vehicle", None), "guard": ("person", "guard"),
    "staff": ("person", "staff"), "dog": ("animal", None), "tarp": ("object", None), "steam": ("object", None), "delivery": ("vehicle", None),
    "f150": ("vehicle", None), "empty": (None, None), "shadow": ("object", None)}


def reader_check(wording, read):
    """Score the reader sentence by sentence. A miss that comes back as "unclear" is safe (the drone looks again); "empty" is not."""
    from gapwatch.world import WORDING
    rows, seen = [], set()
    for truth, views in WORDING[wording].items():
        for view in ("low", "day"):
            for text in views[view]:
                text = text.format(place="north fence")
                if text in seen:
                    continue
                seen.add(text)
                got = read(text)
                kind, detail = MUST_READ[truth] if not (truth == "shadow" and view == "day") else (None, None)
                if kind is None:
                    ok = not got.readings
                else:
                    ok = any(r.kind == kind and (detail is None or detail in (r.activity, r.role)) for r in got.readings)
                unsafe = kind is not None and not got.readings
                rows.append(dict(text=text, want=f"{kind or 'nothing'}{' ' + detail if detail else ''}", ok=ok, unsafe=unsafe,
                                 got=", ".join(r.describe() for r in got.readings) or "nothing", by=got.source, unknown=got.unknown))
    return dict(total=len(rows), right=sum(r["ok"] for r in rows), unsafe=sum(r["unsafe"] for r in rows), rows=rows)
