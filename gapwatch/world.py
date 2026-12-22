"""The simulator. This is the only file that knows the truth; the agent sees just text and telemetry."""
import random
import tomllib
from datetime import date, datetime

from gapwatch.site import ROOT, ZONES, is_night, parse_clock, pos, to_latlon

WORDING = {n: tomllib.loads((ROOT / f"data/wording_{n}.toml").read_text(encoding="utf-8")) for n in ("dev", "heldout")}
MISS_AT_NIGHT = 0.20    # chance that a high night pass shows nothing although something is there (hand-set)
CLEAR_AT_NIGHT = 0.30   # chance that a high night pass is as clear as by day (hand-set)
MISTAKEN = 0.10         # chance that a high night pass confidently describes a harmless thing as a threat (hand-set)
LOOKS_LIKE = {"guard": "Man in dark jacket loitering at the {place}", "staff": "Person standing around at the {place}",
              "dog": "Person crouching at the {place}", "tarp": "Person climbing at the {place}", "steam": "Smoke rising from the {place}",
              "delivery": "White van parked at the {place}"}
SHADOWS = 0.04          # chance that an empty zone looks suspicious from high up at night (hand-set)


def load_watch(path):
    w = tomllib.loads(path.read_text(encoding="utf-8"))
    w["date"] = str(w["date"])
    w["t0"] = parse_clock(w["start"])
    w["t1"] = parse_clock(w["end"], w["t0"])
    for a in w["actor"]:
        a["t0"] = parse_clock(a["from"], w["t0"])
        a["t1"] = parse_clock(a["to"], a["t0"])
    return w


WATCHES = {w["id"]: w for w in map(load_watch, sorted((ROOT / "data/watches").glob("*.toml")))}


def night_name(w):
    return datetime.fromisoformat(w["date"]).strftime("%a %d %b")


class World:
    def __init__(self, watch, seed=1, inputs=()):
        self.w, self.seed = watch, seed
        self.actors = list(watch["actor"])
        for n, i in enumerate(i for i in inputs if i["type"] == "sighting"):
            self.actors.append(dict(id=f"typed-{n}", truth=i.get("truth") or "as_typed", zone=i["zone"], t0=i["at"],
                                    t1=i["at"] + 1500, typed=i["text"], first=True))

    def wind(self, t):
        rng = random.Random(f"{self.seed}:wind:{int(t) // 900}")
        return round(max(0.0, self.w["wind"] + rng.uniform(-2, 3)), 1)

    def look(self, zone, view, t):
        """Text for one frame. Deterministic for a given seed, zone, view and time."""
        rng = random.Random(f"{self.seed}:{zone}:{view}:{int(t)}")
        night, words, place = is_night(t), WORDING[self.w["wording"]], ZONES[zone]["label"].lower()
        kind = view if view != "patrol" else ("night" if night else "day")
        parts = []
        for a in self.actors:
            if a["zone"] != zone or not a["t0"] <= t <= a["t1"]:
                continue
            if "typed" in a and (a["first"] or a["truth"] == "as_typed"):
                a["first"] = False
                parts.append(a["typed"])
            elif kind == "night":
                luck = rng.random()
                if luck < MISS_AT_NIGHT:
                    continue
                if luck < MISS_AT_NIGHT + CLEAR_AT_NIGHT:
                    parts.append(rng.choice(words[a["truth"]]["day"]))
                elif luck < MISS_AT_NIGHT + CLEAR_AT_NIGHT + MISTAKEN and a["truth"] in LOOKS_LIKE:
                    parts.append(LOOKS_LIKE[a["truth"]])
                else:
                    parts.append(rng.choice(words[a["truth"]]["night"]))
            else:
                parts.append(rng.choice(words[a["truth"]][kind]))
        if len(parts) > 1:      # "nothing warm" about one thing must not hide another
            parts = [p for p in parts if not p.lower().startswith(("no ", "nothing"))] or parts[:1]
        if not parts:
            odd = kind == "night" and rng.random() < SHADOWS
            parts = [rng.choice(words["shadow" if odd else "empty"][kind])]
        text = ". ".join(p.format(place=place) if "{place}" in p else p for p in parts)
        return text[0].upper() + text[1:]

    def telemetry(self, zone, alt, battery, t, speed=0.0):
        rng = random.Random(f"{self.seed}:gps:{int(t)}")
        x, y = pos(zone)
        wind = self.wind(t)
        shake = 1.5 + wind / 4
        lat, lon = to_latlon(x + rng.gauss(0, shake), y + rng.gauss(0, shake))
        return dict(lat=round(lat, 6), lon=round(lon, 6), alt=round(alt + rng.gauss(0, 0.6), 1) if alt else 0.0,
                    battery=round(battery, 1), wind=wind, speed=speed)


def random_night(seed, wording="dev"):
    """A made-up night for the big evaluation: 2-4 real threats and 4-6 harmless things, at random times and places."""
    rng = random.Random(f"night:{seed}")
    t0, t1 = 20 * 3600, 29 * 3600
    threats = {"cutter": ("north_fence east_fence", 14, 20, ["breach", "tools"]), "climber": ("north_fence east_fence", 10, 16, ["breach"]),
               "prowler": ("main_gate parking garage", 20, 35, ["loitering_seen", "loitering_time"]),
               "lockpicker": ("garage chemical_store loading_bay", 18, 30, ["breach", "restricted_person", "tools"]),
               "fire": ("chemical_store loading_bay garage", 25, 40, ["fire"]), "gate_open": ("main_gate", 40, 80, ["gate_open"]),
               "person_down": ("loading_bay parking", 30, 50, ["person_down"]), "van": ("east_fence north_fence parking", 25, 60, ["night_vehicle"])}
    harmless = {"guard": (" ".join(ZONES), 15, 25), "staff": ("garage loading_bay chemical_store parking", 15, 30), "dog": (" ".join(ZONES), 15, 40),
                "tarp": ("north_fence east_fence loading_bay", 40, 120), "steam": ("loading_bay garage", 30, 60), "delivery": ("loading_bay", 30, 50)}
    actors, busy = [], []
    for name, table, n in (("alert", threats, rng.randint(2, 4)), ("quiet", harmless, rng.randint(4, 6))):
        for _ in range(n):
            truth = rng.choice(sorted(table))
            zones, lo, hi, *rules = table[truth]
            for _ in range(20):
                zone, a = rng.choice(zones.split()), rng.uniform(t0 + 5400, t1 - 7200)
                b = a + rng.uniform(lo, hi) * 60
                if all(z != zone or b + 900 < x or a > y + 900 for z, x, y in busy):    # one thing per place at a time
                    busy.append((zone, a, b))
                    actors.append(dict(id=f"{truth}-{len(actors)}", truth=truth, zone=zone, t0=a, t1=b, expect=name,
                                       rules=rules[0] if rules else []))
                    break
    return dict(id=f"random-{seed}", title=f"Random night {seed}", date=str(date(2026, 1, 1)), start="20:00", end="05:00", t0=t0, t1=t1,
                wind=rng.uniform(2, 10), wording=wording, story="", actor=actors)
