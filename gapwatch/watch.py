"""The agent's loop: look -> read -> remember -> judge -> act -> choose the next look."""
from dataclasses import asdict

from gapwatch import planner
from gapwatch.memory import Memory
from gapwatch.reader import read_offline
from gapwatch.rules import RuleBook
from gapwatch.site import LABELS, ZONES, clock, distance, is_night, zone_at
from gapwatch.world import WATCHES, World, night_name

LOOP = ["main_gate", "parking", "loading_bay", "east_fence", "north_fence", "chemical_store", "garage"]


class Analyst:
    """Understands frames. It has no idea whether they come from the simulator, a test, or a visitor typing."""

    def __init__(self, read=read_offline, history=(), prefix=""):
        self.read, self.memory, self.rules = read, Memory(history, prefix), RuleBook(prefix=prefix)

    def observe(self, frame_id, t, text, telemetry, view="patrol", confirm=False, can_check_now=True):
        """confirm: a closer look is possible, so do not alert from a high night view, check first."""
        zone = zone_at(telemetry["lat"], telemetry["lon"])
        frame = dict(id=frame_id, t=t, clock=clock(t), zone=zone, view=view, text=text, telemetry=telemetry,
                     readings=[], source="offline", log=[], alerts=[])
        if zone is None:
            frame["log"].append("Between zones, frame not used")
            return frame
        got = self.read(text)
        frame["source"] = got.source
        frame["readings"] = [dict(r.model_dump(exclude_defaults=True), says=r.describe()) for r in got.readings]
        before = {q.id: q.status for q in self.memory.questions}
        weak_view = confirm and view == "patrol" and is_night(t)
        found = self.memory.observe(frame_id, t, zone, view, got.readings, weak_view, can_check_now)
        for e, r, note in found:
            place = LABELS[zone].lower()
            name = e.name[:1].upper() + e.name[1:]
            frame["log"].append(f"{name}{'' if e.activity else ' spotted'} at {place}, {clock(t)}" + ("" if note == "new" else f" ({note})"))
            if note == "returned" and e.kind == "vehicle":
                frame["log"][-1] = f"{name} at {place} again, visit {e.visits}, {clock(t)}"
            alert = self.rules.check(e, r, zone, t, frame_id, confirmed=not weak_view)
            if alert:
                frame["alerts"].append(alert["id"])
                frame["log"][-1] = f"Alert, {alert['severity']}: {alert['says']}. {frame['log'][-1]}"
        if view == "low":
            frame["log"] += self.rules.recheck(zone, t, {e.id: e.name for e, r, _ in found if r is not None}, frame_id)
        for q in self.memory.questions:
            if q.id not in before:
                frame["log"].append("Not clear enough to judge. Open question: " + ("what is it?" if q.asks == "what" else "who is it?"))
            elif before[q.id] == "open" and q.status != "open":
                frame["log"].append(("Question answered: " if q.status == "answered" else "Handed to a person: ") + q.answer)
        return frame


def run(watch, second_look=True, gap_aware=True, seed=1, inputs=(), decisions=None, history=(), read=read_offline):
    """Fly one watch. Same arguments always give the same result, so a visitor's session can be replayed exactly."""
    w = WATCHES[watch] if isinstance(watch, str) else watch
    inputs = sorted(inputs, key=lambda i: i["at"])
    code = f"{w['id'][0].upper()}{w['id'].split('-')[-1]}-"       # night-16 -> N16-, so frame ids are unique: N16-212
    world, agent = World(w, seed, inputs), Analyst(read, history, code)
    memory, start, end = agent.memory, w["t0"], w["t1"]
    todo, t, battery, at, loop_i, steps = list(inputs), start, 100.0, "dock", 0, []

    def dock(why):
        nonlocal t, battery, at
        flight = distance(at, "dock") / planner.SPEED
        battery -= planner.drain(flight, world.wind(t))
        t, at = t + flight, "dock"
        # gap-aware: many short flights instead of few long ones. Same share of time in the air, half the blind gap.
        target = planner.SHORT_CHARGE if gap_aware else planner.FULL_CHARGE
        full = t + max(0, target - battery) / planner.CHARGE_PER_MIN * 60
        wait = full if world.wind(t) <= planner.MAX_WIND else max(full, t + 900)
        steps.append(dict(id=None, t=t, clock=clock(t), zone="dock", view="dock", text=why, telemetry=world.telemetry("dock", 0, battery, t),
                          readings=[], source="", log=[why], alerts=[], until=min(wait, end)))
        # an alarm or a command can cut charging short
        if todo and todo[0]["at"] < wait:
            wait = max(t, todo[0]["at"])
        battery = min(planner.FULL_CHARGE, battery + max(0, wait - t) / 60 * planner.CHARGE_PER_MIN)
        t = wait
        steps[-1]["until"] = t

    while t < end:
        wind = world.wind(t)
        for q in memory.expire(t):
            if steps:
                steps[-1]["log"].append(f"Handed to a person: {LABELS[q.zone].lower()}, {q.answer}")
        if gap_aware:       # no need to fly to a zone a second look has just covered
            for _ in LOOP:
                if memory.minutes_since_look(LOOP[loop_i % len(LOOP)], t, start) >= 2 or t == start:
                    break
                loop_i += 1
        stop_next = LOOP[loop_i % len(LOOP)]
        ranked = planner.options(memory, at, t, start, battery, wind, second_look, stop_next)
        pick, why, order = None, "", None
        if todo and todo[0]["at"] <= t:
            order = todo.pop(0)
            if order["type"] == "command" and order["zone"] == "dock":
                dock("You sent the drone home")
                continue
            view = order.get("view", "patrol") if order["type"] == "command" else "patrol"
            stop = planner.blocked(at, order["zone"], view, battery, wind)
            if stop:
                steps.append(dict(id=None, t=t, clock=clock(t), zone=at, view="refused", telemetry=world.telemetry(at, 60 if at != "dock" else 0, battery, t),
                                  text=f"Not safe now: {stop}", readings=[], source="", log=[f"Cannot go to {LABELS[order['zone']].lower()} now: {stop}"], alerts=[]))
                if at != "dock" or battery < 60:
                    if order.get("tries", 0) < 3:       # keep the order and try again after charging
                        todo.insert(0, dict(order, at=t + 600, tries=order.get("tries", 0) + 1))
                    dock("Going home to charge, will go there afterwards")
                continue
            pick = dict(zone=order["zone"], view=view, secs=planner.seconds_for(at, order["zone"], view))
            why = "You sent the drone here" if order["type"] == "command" else f"Alarm at {LABELS[order['zone']].lower()}: fly there now"
        elif not ranked:
            dock("Wind too strong to fly, waiting in the dock" if wind > planner.MAX_WIND else "Battery low, going home to charge")
            continue
        elif gap_aware:
            pick = ranked[0]
            why = planner.explain(pick, memory)
            loop_i += pick["zone"] == stop_next and pick["view"] == "patrol"
        else:       # baseline: long flights, no check-backs
            q = memory.open_question(at) if second_look and at != "dock" else None
            looks = [o for o in ranked if o["zone"] == at and o["view"] != "patrol"] if q else []
            if looks and len(q.tried) < 3:
                pick, why = looks[0], planner.explain(looks[0], memory)
            else:
                pick = next((o for o in ranked if o["zone"] == stop_next and o["view"] == "patrol"), None)
                if pick is None:
                    dock("Battery low, going home to charge")
                    continue
                loop_i, why = loop_i + 1, "Next stop on the fixed loop"
        t += pick["secs"]
        if t >= end:
            break
        battery -= planner.drain(pick["secs"], wind)
        at = pick["zone"]
        if order and order["type"] == "sighting":
            for a in world.actors:      # the visitor's sighting starts when the drone gets there
                if a.get("typed") == order["text"] and a.get("first"):
                    a["t1"] = t + 1500
        tele = world.telemetry(at, planner.VIEWS[pick["view"]]["alt"], battery, t)
        frame = agent.observe(f"{code}{len(steps) + 1}", t, world.look(at, pick["view"], t), tele, pick["view"],
                              confirm=second_look, can_check_now=not planner.blocked(at, at, "low", battery, wind))
        frame.update(why=why, options=ranked[:4], live=bool(order))
        if not second_look:     # without second looks an unclear sighting goes straight to a person
            q = memory.open_question(at)
            if q:
                memory._close(q, t, "unresolved", "unclear, no second look available")
        steps.append(frame)
    memory.expire(end, end=True)
    return report(w, agent, steps, decisions or {}, start, end, seed)


def report(w, agent, steps, decisions, start, end, seed):
    m, r = agent.memory, agent.rules
    for a in r.actions:
        a["status"] = decisions.get(a["id"], "waiting")
    coverage = {}
    for z in ZONES:
        gaps = m.gaps(z, start, end)
        coverage[z] = dict(looks=[x[0] for x in m.looks[z]], unwatched_min=round(sum(b - a for a, b in gaps) / 60),
                           longest_min=round(max((b - a for a, b in gaps), default=0) / 60))
    return dict(watch=w["id"], wind=w["wind"], title=w["title"], night=night_name(w), date=w["date"], start=start, end=end, seed=seed, story=w["story"],
                steps=steps, alerts=r.alerts, incidents=r.incidents, actions=r.actions,
                questions=[asdict(q) | dict(clock=clock(q.opened)) for q in m.questions],
                entities=[asdict(e) | dict(stayed=round(e.stayed_min()), first_clock=clock(e.first), last_clock=clock(e.last)) for e in m.entities],
                coverage=coverage, memory=m)


def run_all(**kw):
    """Every recorded watch in order, each one remembering the ones before it."""
    history, out = [], {}
    for wid, w in WATCHES.items():
        out[wid] = run(w, history=list(history), **kw)
        history += out[wid]["memory"].export(out[wid]["night"])
    return out
