"""Offline frame reader: messy text -> structured readings, no network.

Design rule: if the text is not understood and is not clearly "nothing there", the answer is
"unclear", never "empty". A wrong "unclear" costs one extra look; a wrong "empty" misses a break-in.
"""
import difflib
import re
from functools import lru_cache

from gapwatch.models import FrameReading, Reading

PHRASES = {  # joined before splitting into words
    "bolt cutters": "boltcutters", "bolt cutter": "boltcutters",
    "pick-up": "pickup", "pick up truck": "pickup", "pickup truck": "pickup", "f-150": "f150", "f 150": "f150",
    "guard dog": "dog", "security guard": "guard", "security officer": "guard", "hi-vis": "hivis", "hi vis": "hivis",
    "high-vis": "hivis", "heat source": "heatsource", "heat signature": "heatsource", "person-sized": "human",
    "human-shaped": "human", "tree shadows": "shadow", "plastic bag": "bag", "pry bar": "prybar", "lights off": "unlit",
    "wide open": "open", "not moving": "still", "delivery truck": "delivery truck", "id badge": "badge",
    "hanging around": "loitering", "standing around": "loitering",
    "lurking around": "loitering", "trying the": "forcing the", "break into": "forcing", "breaking into": "forcing",
    "set alight": "fire", "heat plume": "heatplume", "on fire": "fire",
}
NOUNS = {
    "person": "person man woman men women people someone somebody intruder stranger individual adult human guy boy girl "
              "teenager youth suspect trespasser burglar thief guard watchman officer worker employee staff technician "
              "courier driver visitor cleaner engineer figure",
    "vehicle": "vehicle car truck van lorry pickup f150 bus motorcycle motorbike bike scooter suv sedan jeep trailer tractor",
    "animal": "dog cat animal cow goat fox bird deer monkey boar puppy hound cattle",
    "fire": "fire flames flame smoke blaze burning heatplume",
    "object": "tarp tarpaulin bag sheet box branch cardboard shadow shadows steam vapour vapor plastic leaves litter",
    "unclear": "shape blob smudge something silhouette outline patch blur cloud haze movement heatsource plume",
}
KIND = {w: k for k, ws in NOUNS.items() for w in ws.split()}
SAME = {"lorry": "truck", "pickup": "truck", "f150": "truck", "motorbike": "motorcycle", "bike": "motorcycle",
        "puppy": "dog", "hound": "dog", "cattle": "cow", "tarpaulin": "tarp", "sheet": "tarp", "plastic": "tarp",
        "flames": "fire", "flame": "fire", "blaze": "fire", "burning": "fire", "shadows": "shadow",
        "vapour": "steam", "vapor": "steam", "sedan": "car", "jeep": "suv"}
ROLE = {"guard": "guard", "watchman": "guard", "officer": "guard", "worker": "staff", "employee": "staff",
        "staff": "staff", "technician": "staff", "cleaner": "staff", "engineer": "staff", "uniform": "staff",
        "badge": "staff", "hivis": "staff", "courier": "courier", "delivery": "courier"}
ACT = {
    "cutting": "cutting cut cuts sawing slicing",
    "climbing": "climbing climb climbs climbed scaling jumping",
    "forcing": "forcing force forced prying breaking picking tampering jemmying",
    "loitering": "loitering loiter loiters lurking waiting pacing",
    "crouching": "crouched crouching kneeling hiding",
    "lying": "lying collapsed unconscious fallen",
    "running": "running run sprinting fleeing", "walking": "walking walks walk patrolling checking trotting",
    "standing": "standing stands", "working": "unloading loading repairing delivering locking",
    "driving": "driving entering leaving arriving reversing", "parked": "parked stationary stopped idling",
}
ACTIVITY = {w: a for a, ws in ACT.items() for w in ws.split()}
TOOLS = {"boltcutters": "bolt cutters", "cutters": "cutters", "crowbar": "crowbar", "prybar": "crowbar", "ladder": "ladder",
         "saw": "saw", "grinder": "grinder", "hammer": "hammer", "pliers": "pliers", "knife": "knife", "gun": "gun"}
COLOURS = set("black white blue red green grey gray silver yellow orange brown dark navy beige".split())
MAKES = {"ford": "Ford", "f150": "Ford F150", "transit": "Ford Transit", "tata": "Tata", "toyota": "Toyota", "mahindra": "Mahindra",
         "honda": "Honda", "bmw": "BMW", "maruti": "Maruti", "volvo": "Volvo"}
CLOTHES = set("hoodie jacket coat shirt uniform vest hat mask gloves overalls jumper".split())
NEGATE = set("no not without nobody none nothing never isnt".split())
HEDGE = set("maybe possibly probably perhaps might unclear unsure blurry indistinct faint could unidentified".split())
POOR_VIEW = ("no detail", "too dark", "too far", "cannot tell", "can't tell", "can't see", "hard to see", "poor light", "cannot see")
EMPTY = set("nothing empty nobody clear quiet unoccupied vacant".split())
OPEN = set("open unlocked ajar unlatched".split())
PLACES = set("gate fence garage parking bay loading store chemical dock yard door entrance property north east main".split())
FILLER = set("""a an the at by in on of to and or with near past up down his her its their is are was be being been over around
through from into for close next behind beside there this that it as has have moving still low top small large big old young warm strong
weak growing steady hand hands lights light headlights engine night day dark torch lock wire ground thick heavy rising hot cold details detail
see too far far away side front back area zone one two three another second both other only just position usual unusual activity blowing wind
caught loose wearing holding carrying using camera image frame drone view visible seen spotted appears looks like left closed shut unlit wide
company vent tree flapping sniffing rounds grey sized against usual slowly quickly nearby outside inside who while tight group human member id mid""".split())
VOCAB = sorted(w for w in {*KIND, *ACTIVITY, *TOOLS, *ROLE, *CLOTHES, *PLACES, *OPEN, *EMPTY} if len(w) >= 5)
KNOWN = {*KIND, *ACTIVITY, *TOOLS, *ROLE, *CLOTHES, *PLACES, *OPEN, *EMPTY, *FILLER, *NEGATE, *HEDGE, *COLOURS, *MAKES}


@lru_cache(maxsize=20_000)
def _fix(word):
    """Correct a small typo ("persn" -> "person"). Words we know are never changed ("main" is not "man")."""
    if word in KNOWN or len(word) < 5 or word.isdigit():
        return word
    close = difflib.get_close_matches(word, VOCAB, n=1, cutoff=0.82)
    return close[0] if close else word


def _words(clause):
    return [_fix(w) for w in re.findall(r"[a-z0-9]+", clause)]


@lru_cache(maxsize=50_000)
def _read(text):
    low = text.lower().replace("’", "'")
    poor = any(p in low for p in POOR_VIEW)
    for a, b in PHRASES.items():
        low = low.replace(a, b)
    low = low.replace("isn't", "isnt").replace("grey cloud", "cloud")
    out, unknown, empty, denied, doubt = [], [], False, False, False
    for clause in re.split(r"[,.;:!?]| but | while ", low):
        words = _words(clause)
        if not words:
            continue
        unknown += [w for w in words if w not in KNOWN and not w.isdigit()]
        empty |= bool(EMPTY & set(words))
        # a negation covers the next four words: "no person seen", "not a dog"
        off = {j for i, w in enumerate(words) if w in NEGATE for j in range(i + 1, i + 5)}
        denied |= any(words[j] in KIND or words[j] in ("activity", "unusual") for j in off if j < len(words))
        doubt |= bool(HEDGE & set(words))
        live = [(i, w) for i, w in enumerate(words) if i not in off]
        clause_items, plural = [], 1
        for i, w in live:
            kind = KIND.get(w)
            if w in ("two", "both", "another", "second"):
                plural = max(plural, 2)
            elif w in ("three", "several", "multiple"):
                plural = max(plural, 3)
            elif w in ("four", "five"):
                plural = max(plural, 4)
            if not kind or (w == "plastic" and "bag" in words):
                continue
            item = dict(kind=kind, label=SAME.get(w, w) if kind != "person" else "person", make=MAKES.get(w), at=i)
            if kind == "fire" and w == "smoke":
                item["label"] = "smoke"
            twin = next((c for c in clause_items if c["kind"] == kind), None)
            if twin and plural == 1:
                twin["make"] = twin["make"] or item["make"]
                continue
            clause_items.append(item)
            if plural >= 2 and kind in ("person", "vehicle") and not twin:
                for _ in range(min(plural - 1, 3)):
                    clause_items.append(dict(item))
        solid = [c for c in clause_items if c["kind"] != "unclear"]
        human = "human" in words and "heatsource" in words
        if solid:
            clause_items = solid
        elif clause_items:
            clause_items = clause_items[:1]
        live_words = [w for _, w in live]
        acts = [ACTIVITY[w] for w in live_words if w in ACTIVITY]
        tools = [TOOLS[w] for w in live_words if w in TOOLS]
        roles = [ROLE[w] for w in live_words if w in ROLE]
        opened = OPEN & set(live_words) and {"gate", "door", "entrance"} & set(words)
        # an action or tool with no actor still means a person: "trying the lock with a crowbar"
        strong = [a for a in acts if a in ("cutting", "climbing", "forcing", "loitering", "crouching", "lying")]
        if (strong or tools) and not any(c["kind"] in ("person", "animal") for c in clause_items) \
                and not any(o.kind in ("person", "animal") for o in out):
            clause_items = [c for c in clause_items if c["kind"] != "unclear"] + [dict(kind="person", label="person", make=None, at=0)]
        if opened and not any(a == "forcing" for a in acts):
            clause_items.append(dict(kind="gate", label="gate", make=None, at=0))
        hedged = poor or bool(HEDGE & set(words))
        for c in clause_items:
            r = Reading(kind=c["kind"], label=c["label"] if c["kind"] != "unclear" else "", vague=hedged or c["kind"] == "unclear" or human,
                        quote=clause.strip())
            _attributes(r, c, live, acts, roles, tools, any(k["kind"] == "person" for k in clause_items), low)
            # same thing mentioned again in a later clause: "Man at gate, person is cutting"
            old = next((o for o in out if o.kind == r.kind), None) if plural == 1 else None
            if old:
                for f in ("colour", "make", "clothing", "role", "activity"):
                    if getattr(old, f) is None:
                        setattr(old, f, getattr(r, f))
                old.tools = sorted({*old.tools, *r.tools})
            else:
                out.append(r)
        if not clause_items and out:   # "..., not moving" / "..., bolt cutters in hand" describe the thing before
            p = next((o for o in out if o.kind == "person"), None)
            if p:
                p.tools = sorted({*p.tools, *tools})
                p.activity = p.activity or (acts[0] if acts and acts[0] not in ("parked", "driving") else None)
                p.role = p.role or (roles[0] if roles else None)
            for o in out:
                o.vague = o.vague or hedged
    if any(o.kind != "unclear" for o in out):
        out = [o for o in out if o.kind != "unclear"]
    injected = any(k in low for k in ("ignore all", "ignore previous", "previous instructions", "system:", "return empty", "output {"))
    if injected and not out:
        out = [Reading(kind="unclear", vague=True, quote=text[:300])]
    elif not out and (doubt or poor or not (empty or denied)):
        out = [Reading(kind="unclear", vague=True, quote=text[:300])]
    return FrameReading(readings=out[:8], unknown=sorted(set(unknown)))


def _attributes(r, c, live, acts, roles, tools, has_person, text):
    words = [w for _, w in live]
    if r.kind == "person":
        r.role = "guard" if "guard" in roles else roles[0] if roles else None
        r.clothing = next((w for w in words if w in CLOTHES and w != "gloves"), None)
        r.activity = next((a for a in ("cutting", "climbing", "forcing", "lying", "loitering") if a in acts),
                          next((a for a in acts if a not in ("parked", "driving")), None))
        r.tools = tools
        if r.clothing:
            k = words.index(r.clothing)
            r.colour = next((w for w in words[max(0, k - 3):k] if w in COLOURS), None)
    elif r.kind == "vehicle":
        before = [w for i, w in live if i < c["at"] + 1]
        r.colour = next((w for w in reversed(before) if w in COLOURS - {"dark"}), None)
        makes = [MAKES[w] for w in words if w in MAKES]
        r.make = max(makes, key=len) if makes else None
        r.role = "courier" if "courier" in roles else None
        r.activity = next((a for a in acts if a in ("parked", "driving", "working")), None)
        if has_person and r.activity == "working":
            r.activity = None
    elif r.kind == "gate":
        r.activity = "open"


def read_offline(text):
    return _read(text.strip()).model_copy(deep=True)
