"""Rules decide alerts. No model is ever asked whether something is an alert or how serious it is."""
import tomllib

from gapwatch.site import ROOT, ZONES, clock, is_night

RULES = tomllib.loads((ROOT / "data/rules.toml").read_text(encoding="utf-8"))["rule"]
RANK = {"medium": 1, "high": 2, "critical": 3}
NON_MUTABLE_RULES = {"weapon", "breach", "tools", "fire", "person_down"}  # hard safety floor: operator verdicts cannot quiet these
JOIN_MIN, RELATED_MIN = 30, 60
ACTION_TEXT = {
    "track": "Kept the drone checking back on it", "record": "Saved the frames as evidence",
    "sound_siren": "Sound the siren", "send_guard": "Send a guard", "speaker_warning": "Play a speaker warning",
    "call_fire_service": "Call the fire service", "send_medic": "Send a medic",
}


def holds(when, e, reading, zone, t):
    """True if every condition of a rule is met. Unknown keys fail loudly instead of being ignored."""
    checks = {
        "kind": lambda v: e.kind == v,
        "activity": lambda v: e.activity in v,
        "not_role": lambda v: e.role not in v,
        "has_tools": lambda v: bool(e.tools) == v,
        "has_weapon": lambda v: bool({"gun", "knife"} & {t.lower() for t in e.tools}) == v,
        "night": lambda v: is_night(t) == v,
        "restricted": lambda v: bool(ZONES[zone].get("restricted")) == v,
        "stayed_min": lambda v: e.stayed_min() >= v,
        "earlier_nights": lambda v: len(e.earlier) >= v,
    }
    return all(checks[k](v) for k, v in when.items())


class RuleBook:
    def __init__(self, rules=None, prefix=""):
        self.rules = RULES if rules is None else rules
        self.alerts, self.incidents, self.actions = [], [], []
        self.level = {}         # entity id -> most serious level already raised
        self.prefix = prefix

    def check(self, e, reading, zone, t, frame_id, confirmed=True):
        """One alert per thing, unless it becomes more serious. That is what stops alert storms."""
        for rule in self.rules:
            if RANK[rule["severity"]] <= self.level.get(e.id, 0):
                continue
            if reading is None and "stayed_min" not in rule["when"]:
                continue        # a poor view can extend a stay but cannot prove anything new
            if reading is not None and reading.vague and not rule.get("urgent"):
                continue
            if holds(rule["when"], e, reading, zone, t):
                return self._raise(rule, e, zone, t, frame_id, confirmed)
        return None

    def _raise(self, rule, e, zone, t, frame_id, confirmed):
        self.level[e.id] = RANK[rule["severity"]]
        place = ZONES[zone]["label"].lower()
        why = [f"{e.name} at {place}, {clock(t)}"]
        if e.stayed_min() >= 2:
            why.append(f"first seen {clock(e.first)}, stayed at least {e.stayed_min():.0f} min")
        if e.earlier:
            why.append("same colour and make seen on " + ", ".join(e.earlier))
        if not confirmed:
            why.append("not confirmed yet: no battery or too windy for a closer look, will come back")
        alert = dict(confirmed=confirmed, withdrawn=None, id=f"{self.prefix}A{len(self.alerts) + 1}", rule=rule["id"], says=rule["says"], advice=rule.get("advice", ""), severity=rule["severity"],
                     zone=zone, t=t, clock=clock(t), entity=e.id, title=f"{e.name[:1].upper() + e.name[1:]} at {place}, {clock(t)}",
                     why=why, frames=e.frames[-6:], link=e.link)
        self.alerts.append(alert)
        alert["incident"] = self._group(alert, rule)
        return alert

    def recheck(self, zone, t, seen, frame_id):
        """A low look over an unconfirmed alert either confirms it or withdraws it. `seen` = entity ids that were clearly there."""
        out = []
        for a in self.alerts:
            if a["zone"] != zone or a["confirmed"] or a["withdrawn"] or t <= a["t"]:
                continue
            a["frames"].append(frame_id)
            if a["entity"] in seen:
                a["confirmed"] = True
                out.append(f"Confirmed: {a['title']}")
            else:
                found = ", ".join(seen.values()) or "nothing there now"
                a["withdrawn"] = f"{clock(t)}: closer look found {found}"
                out.append(f"Withdrew the alert \"{a['title']}\": {found}")
                inc = next(i for i in self.incidents if i["id"] == a["incident"])
                if all(x["withdrawn"] for x in self.alerts if x["incident"] == inc["id"]):
                    inc["withdrawn"] = a["withdrawn"]
                    for act in self.actions:
                        if act["incident"] == inc["id"] and act["status"] == "waiting":
                            act["status"] = "cancelled"
        return out

    def _group(self, a, rule):
        inc = next((i for i in reversed(self.incidents)
                    if a["entity"] in i["entities"] or (i["zone"] == a["zone"] and a["t"] - i["last"] <= JOIN_MIN * 60)), None)
        if inc is None:
            related = [i["id"] for i in self.incidents if a["t"] - i["last"] <= RELATED_MIN * 60]
            inc = dict(id=f"{self.prefix}I{len(self.incidents) + 1}", zone=a["zone"], first=a["t"], last=a["t"], severity=a["severity"],
                       title=a["title"], advice=a["advice"], alerts=[], entities=[], related=related, done=[], verdict="open",
                       can_mute=rule["id"] not in NON_MUTABLE_RULES and rule["severity"] != "critical")
            self.incidents.append(inc)
        elif RANK[a["severity"]] > RANK[inc["severity"]]:
            inc.update(severity=a["severity"], title=a["title"], advice=a["advice"])
        if rule["id"] in NON_MUTABLE_RULES or rule["severity"] == "critical":
            inc["can_mute"] = False
        inc["alerts"].append(a["id"])
        inc["entities"] = sorted({*inc["entities"], a["entity"]})
        inc["last"] = a["t"]
        inc["done"] = sorted({*inc["done"], *(ACTION_TEXT[x] for x in rule["automatic"])})
        for name in rule["approval"]:
            aid = f"{inc['id']}-{name}"
            if not any(x["id"] == aid for x in self.actions):
                self.actions.append(dict(id=aid, incident=inc["id"], does=ACTION_TEXT[name], t=a["t"], clock=a["clock"], status="waiting"))
        return inc["id"]
