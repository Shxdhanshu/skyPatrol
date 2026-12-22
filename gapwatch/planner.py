"""Where should the drone look next?

There is one drone and one battery, so checking something twice leaves another zone unwatched.
The next stop on the route, a second look, and a check-back on a person compete on one scale:

    score = (risk of the zone x minutes unwatched  +  worth of the open question x chance this view answers it)
            / minutes it takes to fly there and look

The route itself is a plain ring. Letting the score pick any zone was tried twice and lost to the ring
(it zigzagged and got fewer looks), see docs/DECISIONS.md.
"""
from gapwatch.site import ZONES, distance, is_night

SPEED = 10.0                    # m/s
VIEWS = {                       # altitude m, seconds on the spot
    "patrol": dict(alt=60, secs=20), "thermal": dict(alt=50, secs=25), "low": dict(alt=25, secs=60)}
WORTH = {"what": 20.0, "who": 25.0}
ANSWERS = {                     # chance that a view answers the question, at night (hand-set, see report)
    "patrol": {"what": 0.1, "who": 0.1}, "thermal": {"what": 0.8, "who": 0.1}, "low": {"what": 0.9, "who": 0.95}}
MAX_AGE_MIN, TRACK_BOOST, CHECK_BACK_MIN = 30, 4, 3
DRAIN_PER_MIN, CHARGE_PER_MIN = 2.4, 3.0
FULL_CHARGE, SHORT_CHARGE = 95.0, 50.0     # %, take off again at
RESERVE, MAX_WIND_LOW, MAX_WIND = 15.0, 12.0, 15.0


def drain(seconds, wind):
    return seconds / 60 * DRAIN_PER_MIN * (1 + wind / 20)


def seconds_for(at, zone, view):
    return distance(at, zone) / SPEED + VIEWS[view]["secs"]


def blocked(at, zone, view, battery, wind):
    """Hard safety limits. These beat every score and every operator command."""
    if wind > MAX_WIND:
        return f"wind is {wind:.0f} m/s, the limit is {MAX_WIND:.0f}"
    if view == "low" and wind > MAX_WIND_LOW:
        return f"wind is {wind:.0f} m/s, too strong to fly low"
    left = battery - drain(seconds_for(at, zone, view), wind) - drain(distance(zone, "dock") / SPEED, wind)
    if left < RESERVE:
        return f"battery would fall to {max(left, 0):.0f}% after getting home, the reserve is {RESERVE:.0f}%"
    return None


def options(memory, at, t, start, battery, wind, second_look=True, next_stop=None):
    """Everything worth doing now, best first. next_stop = the next zone on the ring."""
    tracked = {e.zone for e in memory.entities if e.gone is None and e.kind == "person" and e.role not in ("guard", "staff")
               and is_night(t) and t - e.last < 1800}
    out = []
    for zone, z in ZONES.items():
        age = min(memory.minutes_since_look(zone, t, start), MAX_AGE_MIN)
        gap = z["risk"] * age * (TRACK_BOOST if zone in tracked else 1)
        q = memory.open_question(zone)
        for view in (("patrol", "thermal", "low") if second_look and q else ("patrol",)):
            check_back = zone in tracked and memory.minutes_since_look(zone, t, start) >= CHECK_BACK_MIN
            if view == "patrol" and zone != next_stop and not check_back:
                continue
            if blocked(at, zone, view, battery, wind):
                continue
            chance = ANSWERS[view][q.asks] / (1 + 3 * q.tried.count(view)) if q else 0
            if view == "thermal" and not is_night(t):
                chance = 0.1
            answer = WORTH[q.asks] * chance * (2 if q.urgent else 1) if q else 0
            secs = seconds_for(at, zone, view)
            out.append(dict(zone=zone, view=view, gap=round(gap, 1), answer=round(answer, 1), secs=round(secs),
                            score=round((gap + answer) / (secs / 60), 1), age=round(age)))
    return sorted(out, key=lambda o: -o["score"])


def explain(o, memory):
    place = ZONES[o["zone"]]["label"].lower()
    q = memory.open_question(o["zone"])
    if o["view"] != "patrol" and q:
        how = "Switch to thermal" if o["view"] == "thermal" else "Fly low"
        need = "find out what it is" if q.asks == "what" else "see who it is and what they are doing"
        return f"{how} at {place} to {need}"
    if any(e.zone == o["zone"] and e.gone is None and e.kind == "person" for e in memory.entities):
        return f"Check back on the person at {place}"
    return f"Next on the route. {ZONES[o['zone']]['label']} has not been seen for {o['age']} min"
