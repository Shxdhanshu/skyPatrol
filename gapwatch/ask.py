"""Follow-up questions. The offline answerer and the LLM use the same five lookups and must show their evidence."""
import re

from gapwatch.reader import ACTIVITY, COLOURS, KIND, MAKES, ROLE
from gapwatch.site import LABELS

ZONE_WORDS = {"main gate": "main_gate", "gate": "main_gate", "garage": "garage", "parking": "parking", "car park": "parking", "loading": "loading_bay",
              "bay": "loading_bay", "east fence": "east_fence", "east": "east_fence", "north fence": "north_fence", "north": "north_fence",
              "chemical": "chemical_store", "store": "chemical_store"}
SCHEMA = [dict(type="function", function=dict(name=n, description=d, parameters=dict(type="object", properties=p, required=q))) for n, d, p, q in (
    ("find", "Find frames where something was seen.", dict(
        thing=dict(type="string", description="object, colour, make or action, e.g. 'blue truck'"), zone=dict(type="string", enum=list(LABELS)),
        watch=dict(type="string"), time_from=dict(type="string", description="HH:MM"), time_to=dict(type="string", description="HH:MM")), []),
    ("visits", "Count how many times something came, with the time of each visit. Use this for 'how many times' or 'twice'.", dict(
        thing=dict(type="string"), zone=dict(type="string", enum=list(LABELS)), watch=dict(type="string")), []),
    ("alerts", "List alerts, why they fired, and the advice for each.", dict(watch=dict(type="string"), severity=dict(type="string", enum=["medium", "high", "critical"]),
                                                       zone=dict(type="string", enum=list(LABELS))), []),
    ("coverage", "When the drone was and was not watching a zone.", dict(watch=dict(type="string"), zone=dict(type="string", enum=list(LABELS)),
                                                                      time_from=dict(type="string"), time_to=dict(type="string")), ["watch"]),
    ("objects", "Everything seen in a watch, with counts.", dict(watch=dict(type="string")), []),
    ("telemetry", "Battery min/avg/max, altitude, thermal/low pass counts, and wind/battery safety limits.", dict(watch=dict(type="string")), []))]


def _zone(q):
    return next((z for w, z in ZONE_WORDS.items() if re.search(rf"\b{w}\b", q)), None)


def _times(q):
    q = re.sub(r"\bmidnight\b", "00:00", re.sub(r"\bnoon\b", "12:00", q))
    q = re.sub(r"\b(\d{1,2})\s*(am|pm)\b", lambda m: f"{int(m[1]) % 12 + (12 if m[2] == 'pm' else 0):02d}:00", q)
    found = [f"{int(h):02d}:{m}" for h, m in re.findall(r"\b(\d{1,2}):(\d{2})\b", q) if int(h) < 24 and int(m) < 60]
    if len(found) >= 2:
        return found[0], found[1]
    if found:
        h, m = map(int, found[0].split(":"))
        if re.search(r"\b(after|since|from)\b", q):
            return found[0], None
        if re.search(r"\b(before|until)\b", q):
            return None, found[0]
        lo, hi = (h * 60 + m - 10) % 1440, (h * 60 + m + 10) % 1440
        return f"{lo // 60:02d}:{lo % 60:02d}", f"{hi // 60:02d}:{hi % 60:02d}"
    return None, None


def _watch(q, watches, current):
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    for wid, title in watches.items():
        day = title.lower().split()[0].strip(",")
        if day in days and re.search(rf"\b{day}\b", q) and ("night" in q or "day" not in q.replace(day, "")) == wid.startswith("night"):
            return wid
    if re.search(r"\b(ever|all nights|every night|any night|this week|all week|which nights|other nights|earlier nights)\b", q):
        return None
    return current


def _thing(q):
    words = re.findall(r"[a-z0-9]+", q.replace("f-150", "f150").replace("pick-up", "pickup"))
    singular = [w[:-1] if w.endswith("s") and w[:-1] in KIND else w for w in words]
    skip = {"day", "movement", "something", "someone", "light"}
    keep = [w for w in singular if (w in KIND or w in COLOURS or w in MAKES or w in ROLE or w in ("people", "anyone", "anybody", "vehicle", "animal", "gun", "knife", "weapon", "firearm")
                                    or ACTIVITY.get(w) in ("cutting", "climbing", "forcing", "loitering", "lying")) and w not in skip]
    if not keep and re.search(r"\b(who|someone|somebody)\b", q):
        keep = ["person"]
    return " ".join(dict.fromkeys(keep))


ADVICE = re.compile(r"recommend|\badvi[cs]e\b|\bnext steps?\b|\bwhat now\b|\b(should|must|can|do) (i|we) (do|respond|react)\b|\bwhat to do\b")
COUNT = re.compile(r"\bhow (many|often)\b|\b(once|twice|thrice)\b|\bnumber of times\b")
TOPICS = {  # words in a question -> the rules it is about
    r"break.?ins?|intruders?|burglars?|thie(f|ves)|cut(ting)?|climb(ing)?|forc(ed|ing)|lock|crowbar": ("breach", "tools", "restricted_person"),
    r"fire|smoke|burning": ("fire",), r"collapsed|injured|hurt|lying|ground|medic": ("person_down",), r"loiter\w*|hanging around": ("loitering_seen", "loitering_time"),
    r"van|truck|vehicle|car": ("vehicle_returns", "night_vehicle"), r"open|unlocked": ("gate_open",)}
RANK = {"critical": 0, "high": 1, "medium": 2}


def _times_word(n):
    return {1: "once", 2: "twice"}.get(n, f"{n} times")


def _plain(name):
    return re.sub(r" (parked|driving|unloading|walking|standing)$", "", name)


def _cite(f, many):
    return f"{f['says'].split('; ')[0]} at {f['place'].lower()}, {f['clock']}{' (' + f['watch'] + ')' if many else ''} [{f['id']}]"


def ask_offline(q, tools, watches, current):
    q = q.lower()
    zone, (t0, t1), watch, thing, used = _zone(q), _times(q), _watch(q, watches, current), _thing(q), []

    def use(name, **args):
        args = {k: v for k, v in args.items() if v}
        result = tools[name](**args)
        used.append(dict(tool=name, args=args, result=result))
        return result

    if re.search(r"\b(not (see|seen|look|looking|watch|watching|cover)|n't (see|seen|look|looking|watch)|unseen|unwatched|blind|gaps?|coverage|miss(ed)?)\b", q):
        got = use("coverage", watch=watch or current, zone=zone, time_from=t0, time_to=t1)
        worst = sorted(got["zones"], key=lambda z: -max((g["minutes"] for g in z["longest_gaps"]), default=0))[:3]
        text = " ".join(f"{z['place']}: {z['unwatched_min']} min unwatched, longest " +
                        (f"{z['longest_gaps'][0]['start']} to {z['longest_gaps'][0]['end']}." if z["longest_gaps"] else "none.") for z in worst)
        return dict(answer=f"Between {got['start']} and {got['end']}. {text} Anything that happened only in those gaps would not be in my log.", used=used)
    if ADVICE.search(q):
        found = [a for a in use("alerts", watch=watch, zone=zone)["alerts"] if not a["withdrawn"]]
        about = {r for words, rules in TOPICS.items() if re.search(rf"\b({words})\b", q) for r in rules}
        if about:
            found = [a for a in found if a["rule"] in about]
        if not found:
            return dict(answer="Nothing here needs action: no alert matches that.", used=used)
        first = {}      # one piece of advice per incident, from its most serious alert
        for a in sorted(found, key=lambda a: RANK[a["severity"]]):
            first.setdefault(a["incident"], a)
        return dict(answer=" ".join(f"{a['title']} ({a['severity']}): {a['advice']} [{a['frames'][-1]}]" for a in list(first.values())[:3]), used=used)
    if COUNT.search(q) and not thing and re.search(r"\b(gate|door)\b", q) and re.search(r"\b(open|unlocked)\b", q):
        thing = "gate"
    if COUNT.search(q) and thing and not t0 and not t1 and not re.search(r"\b(frames?|alerts?|incidents?)\b", q):
        got = use("visits", thing=thing, zone=zone, watch=watch)
        lead = ""
        if not got["total"] and watch and not zone:
            got = use("visits", thing=thing)
            lead = "Not in this watch, but I have seen it before. " if got["total"] else ""
        if got["total"]:
            v, many = got["visits"], len({x["watch"] for x in got["visits"]}) > 1 or bool(lead)
            when = "; ".join(f"{x['clock']} at {x['place'].lower()}{' (' + watches.get(x['watch'], x['watch']) + ')' if many else ''} [{x['frame']}]" for x in v[:6])
            if got["different"] == 1 and not v[0]["name"].startswith(("gate", "fire", "smoke")):
                text = f"The {_plain(v[0]['name'])} came {_times_word(got['total'])}: {when}."
            elif got["different"] == 1:
                text = f"{_plain(v[0]['name']).capitalize()}, {_times_word(got['total'])}: {when}."
            else:
                each = "; ".join(f"{_plain(x['name'])}, {x['clock']} at {x['place'].lower()} [{x['frame']}]" for x in v[:6])
                note = " Some could be the same person, I can only go by clothes." if got["different"] is None and got["total"] > 1 else ""
                text = f"{got['total']} visit{'s' if got['total'] != 1 else ''}: {each}.{note}"
            return dict(answer=lead + text + (f" And {got['total'] - 6} more." if got["total"] > 6 else ""), used=used)
    if re.search(r"\b(alerts?|alarms?|incidents?|wrong|threats?|suspicious|happened|happen|why|critical|serious)\b", q) and not thing:
        got = use("alerts", watch=watch, zone=zone, severity="critical" if "critical" in q or "serious" in q else None)
        if not got["total"]:
            return dict(answer="No alerts match that.", used=used)
        text = " ".join(f"{a['title']} ({a['severity']}: {a['why'].split('; ', 1)[-1] if ';' in a['why'] else 'rule ' + a['rule']}) [{a['frames'][-1]}]." for a in got["alerts"][:5])
        return dict(answer=f"{got['total']} alert{'s' if got['total'] != 1 else ''}. {text}", used=used)
    if re.search(r"\b(what|which|list|all)\b.*\b(objects?|things?|everything)\b", q) and not thing:
        got = use("objects", watch=watch)
        names = [" ".join(x for x in (o["colour"] if o["kind"] == "vehicle" else None, o["make"], o["label"] or o["kind"]) if x) for o in got["things"]]
        return dict(answer="I saw: " + ", ".join(list(dict.fromkeys(names))[:12]) + ".", used=used)
    if not thing and not zone and not t0:
        return dict(answer="I can look up things (\"blue truck\"), places, times, alerts, and when I was not looking. Try \"was anyone at the garage at 00:20?\"", used=[])
    got = use("find", thing=thing or None, zone=zone, watch=watch, time_from=t0 if watch else None, time_to=t1 if watch else None)
    if not got["total"] and thing and not zone and not t0 and not t1 and watch:     # not tonight: look at the other watches too
        other = use("find", thing=thing)
        if other["total"]:
            got, watch = other, None
    where = (f" at {LABELS[zone].lower()}" if zone else "") + (f" between {t0 or 'the start'} and {t1 or 'the end'}" if t0 or t1 else "")
    if got["total"]:
        many = len(got["nights"]) > 1
        shown = [got["frames"][0]] + ([got["frames"][-1]] if len(got["frames"]) > 1 else [])
        text = ("" if t0 or zone or many or watch else f"Not in this watch, but on {got['frames'][0]['watch']}. ") + f"Yes, in {got['total']} frame{'s' if got['total'] != 1 else ''}{where}" + (f" over {len(got['nights'])} watches" if many else "") + ". "
        text += ("First: " if len(shown) > 1 else "") + _cite(shown[0], many) + "." + (f" Last: {_cite(shown[-1], many)}." if len(shown) > 1 else "")
    else:
        text = f"I did not see {'anyone' if thing in ('anyone', 'anybody', 'people', 'person') else ('any ' + thing) if thing else 'anything'}{where}."
    if watch and (zone or t0) and (t0 or not got["total"]):
        c = use("coverage", watch=watch, zone=zone, time_from=t0, time_to=t1)["zones"]
        gaps = [(z, g) for z in c for g in z["longest_gaps"][:1] if g["minutes"] >= 3]
        if zone and gaps:
            z, g = gaps[0]
            text += f" But I was not looking there from {g['start']} to {g['end']}, so I cannot rule it out." if not got["total"] else f" I was not looking there from {g['start']} to {g['end']}."
        elif zone:
            text += " I was watching it for that whole time."
    return dict(answer=text, used=used)


def ask(question, index, watches, current, jobs=None):
    tools = dict(find=index.find, visits=index.visits, alerts=index.alerts, coverage=index.coverage, objects=index.objects, telemetry=index.telemetry)
    got, by, provider = None, "offline", None
    if jobs and jobs.client.ready():
        before = len(jobs.client.log)
        got = jobs.answer(question, tools, SCHEMA, "; ".join(f"{k} = {v}" for k, v in watches.items()), current)
        if got:
            by = "llm"
            ok_logs = [c for c in jobs.client.log[before:] if not c["error"]]
            provider = ok_logs[-1]["provider"] if ok_logs else None
    got = got or ask_offline(question, tools, watches, current)
    frames = list(dict.fromkeys(re.findall(r"\b[DNR]\d+-\d+\b", got["answer"])))
    return dict(answer=got["answer"], by=by, provider=provider, frames=frames,
                used=[dict(tool=u["tool"], args=u["args"], found=u["result"].get("total")) for u in got["used"]])


def summary_facts(r):
    """One true sentence built from the data. The LLM may only rephrase it."""
    n = len(r["incidents"])
    looks = sum(1 for s in r["steps"] if s["id"])
    worst = max(r["coverage"].items(), key=lambda kv: kv[1]["longest_min"])
    order = {"critical": 0, "high": 1, "medium": 2}
    top = sorted(r["incidents"], key=lambda i: (order[i["severity"]], i["first"]))[:3]
    what = f"{n} incident{'s' if n != 1 else ''} ({'; '.join(i['title'] for i in top)})" if n else "no incidents"
    asked = sum(q["status"] == "unresolved" for q in r["questions"])
    return (f"{r['night']}: {what} in {looks} looks, {asked} unclear sighting{'s' if asked != 1 else ''} left for a person, "
            f"and the longest time a place went unseen was {worst[1]['longest_min']} min at {LABELS[worst[0]].lower()}.")
