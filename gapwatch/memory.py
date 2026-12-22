"""What the agent remembers: where it looked, who and what it saw, and what it still needs to find out."""
from bisect import insort
from dataclasses import dataclass, field

from gapwatch.site import ZONES, clock, is_night

SAME_VISIT_MIN = 12     # a poor view of a known thing counts as "still there" for this long, then it is checked again
LOOK_LASTS_S = 120      # one look covers a zone for two minutes
QUESTION_MAX_MIN = 25   # stop chasing an old question and hand it to a person
MAX_TRIES = 3
URGENT = ("cutting", "climbing", "forcing", "lying")


@dataclass
class Entity:
    id: str
    kind: str
    label: str
    zone: str
    first: float
    last: float
    colour: str | None = None
    make: str | None = None
    clothing: str | None = None
    role: str | None = None
    activity: str | None = None
    tools: list = field(default_factory=list)
    frames: list = field(default_factory=list)
    link: str = "first sighting"    # why we think later sightings are the same thing
    visits: int = 1
    arrivals: list = field(default_factory=list)     # [[first seen, frame id, last seen]], one per visit
    gone: float | None = None
    empty_looks: int = 0
    earlier: list = field(default_factory=list)  # nights this vehicle was seen before
    name: str = ""
    last_clear: float | None = None  # last time a confirmed/clear look saw this entity (caps poor-view extension)

    def stayed_min(self):
        return (self.last - self.first) / 60


@dataclass
class Question:
    id: str
    zone: str
    asks: str               # "what" is it?  or  "who" is it?
    opened: float
    frame: int
    text: str
    tried: list = field(default_factory=list)
    empty_looks: int = 0
    urgent: bool = False    # the poor view already looked like a break-in or a fire
    status: str = "open"    # open -> answered | unresolved
    answer: str = ""
    closed: float | None = None


class Memory:
    def __init__(self, history=(), prefix=""):
        self.looks = {z: [] for z in ZONES}     # zone -> sorted [(time, view, frame id)]
        self.entities, self.questions = [], []
        self.history, self.prefix = list(history), prefix

    # ---- where have I looked? -------------------------------------------------------------
    def minutes_since_look(self, zone, t, start):
        past = [x[0] for x in self.looks[zone] if x[0] <= t]
        return (t - (past[-1] if past else start)) / 60

    def gaps(self, zone, t0, t1, at_least_min=0):
        """Times in [t0, t1] when nobody was watching this zone."""
        out, cursor = [], t0
        for t, *_ in self.looks[zone]:
            if t + LOOK_LASTS_S <= t0 or t >= t1:
                continue
            if t > cursor:
                out.append((cursor, t))
            cursor = max(cursor, t + LOOK_LASTS_S)
        if cursor < t1:
            out.append((cursor, t1))
        return [g for g in out if (g[1] - g[0]) / 60 >= at_least_min]

    # ---- what did I see? ------------------------------------------------------------------
    def observe(self, frame_id, t, zone, view, readings, confirm=False, can_check_now=True):
        """Update memory from one frame. Returns [(entity, reading, note)] for everything confirmed or still there.

        confirm = True: this view is not good enough to act on, so even a confident reading only opens a question.
        can_check_now = False: no battery or too much wind for a low look. Then something urgent is reported at once,
        marked unconfirmed, and the question stays open so the drone comes back to check."""
        come_back = []
        insort(self.looks[zone], (t, view, frame_id))
        good_view = view in ("low", "thermal") or not is_night(t)
        here = [e for e in self.entities if e.zone == zone and e.gone is None]
        used, result, poor = set(), [], []
        for r in readings:
            serious = r.kind == "fire" or r.activity in URGENT
            if confirm and serious and not can_check_now:
                come_back.append(r)
            elif confirm and r.role != "guard" and r.kind != "object" or r.vague and not serious:
                poor.append(r)
                continue
            e, link = self._match(r, t, zone, used)
            if e is None:
                e = Entity(f"{self.prefix}{r.kind[0].upper()}{len(self.entities) + 1}", r.kind, r.label, zone, t, t)
                self._check_history(e, r)
                self.entities.append(e)
                e.arrivals.append([t, frame_id, t])
                note = "new"
            elif e.gone is not None:
                e.visits, e.gone, e.zone, note = e.visits + 1, None, zone, "returned"
                e.arrivals.append([t, frame_id, t])
            else:
                note = "still there" if e.zone == zone else f"moved here from {ZONES[e.zone]['label'].lower()}"
                e.zone = zone
            self._merge(e, r, frame_id, t, link)
            used.add(e.id)
            result.append((e, r, note))
        for r in poor:      # a poor view of something already identified here is not a new mystery — capped from last CLEAR look
            e = next((e for e in here if e.id not in used and t - (e.last_clear if e.last_clear is not None else e.last) <= SAME_VISIT_MIN * 60 and
                      (r.kind in ("unclear", e.kind) or r.label == "shadow")), None)
            looks_worse = (r.kind == "fire" or r.activity in URGENT) and e and e.activity != r.activity and e.kind != "fire"
            if e and view != "low" and not looks_worse:
                e.last, e.empty_looks = max(e.last, t), 0
                e.arrivals[-1][2] = e.last
                e.frames.append(frame_id)
                e.link = e.link if e.link.startswith("strong") else "likely: same place, minutes apart"
                used.add(e.id)
                result.append((e, None, "still there, poor view"))
            else:
                self._ask(frame_id, t, zone, r)
        for e in here:      # only a look can prove that something left
            if e.id not in used and t >= e.last and not poor:     # a blurry view is not proof that it left
                e.empty_looks += 1
                if good_view or e.empty_looks >= (3 if e.kind == "vehicle" else 2):
                    e.gone = t
        self._answer(t, zone, view, good_view, result, poor, readings)
        for r in come_back:
            self._ask(frame_id, t, zone, r)
        return result

    def _match(self, r, t, zone, used):
        best = (0, None, None)
        for e in self.entities:
            if e.kind != r.kind or e.id in used:
                continue
            pairs = [(e.colour, r.colour), (e.make, r.make), (e.clothing, r.clothing), (e.role, r.role)]
            if r.kind == "animal":
                pairs.append((e.label, r.label if r.label != "animal" else None))
            if any(a and b and a != b for a, b in pairs):
                continue
            agree = sum(bool(a and b) for a, b in pairs)
            strong = r.kind == "vehicle" and e.colour and r.colour and e.make and r.make
            minutes = abs(t - e.last) / 60
            if strong:
                score, why = 5, "strong: same colour and make"
            elif e.gone is None and e.zone == zone and minutes <= 30:
                score, why = 3 + agree, f"likely: same place, {minutes:.0f} min apart"
            elif agree >= 2 and minutes <= 20 and r.kind == "person":
                score, why = 2, "weak: similar clothes, different place"
            else:
                continue
            if score > best[0]:
                best = (score, e, why)
        return best[1], best[2]

    def _merge(self, e, r, frame_id, t, link):
        for f in ("colour", "make", "clothing", "role"):
            setattr(e, f, getattr(e, f) or getattr(r, f))
        serious = ("cutting", "climbing", "forcing", "lying", "loitering")
        if r.activity and (e.activity not in serious or r.activity in serious):
            e.activity = r.activity
        e.tools = sorted({*e.tools, *r.tools})
        e.label = r.label if e.label in ("", "vehicle", "animal") else e.label
        e.first, e.last = min(e.first, t), max(e.last, t)
        e.last_clear = max(e.last_clear, t) if e.last_clear is not None else t
        e.empty_looks = 0
        e.arrivals[-1][2] = max(e.arrivals[-1][2], t)
        e.frames.append(frame_id)
        e.link = link or e.link
        e.name = r.model_copy(update={f: getattr(e, f) for f in ("label", "colour", "make", "clothing", "role", "activity", "tools")}).describe()

    def _check_history(self, e, r):
        if r.kind == "vehicle" and r.colour and r.make:
            e.earlier = sorted({h["night"] for h in self.history if h["kind"] == "vehicle"
                                and h["colour"] == r.colour and h["make"] == r.make and h["at_night"]})

    # ---- what do I still need to find out? ------------------------------------------------
    def open_question(self, zone):
        return next((q for q in self.questions if q.zone == zone and q.status == "open"), None)

    def _ask(self, frame_id, t, zone, r):
        asks = "who" if r.kind == "person" else "what"
        urgent = r.kind == "fire" or r.activity in URGENT
        q = self.open_question(zone)
        if q:
            q.urgent |= urgent
            q.asks = "who" if "who" in (q.asks, asks) else "what"
            return
        self.questions.append(Question(f"{self.prefix}Q{len(self.questions) + 1}", zone, asks, t, frame_id, r.quote, urgent=urgent))

    def _answer(self, t, zone, view, good_view, result, poor, readings):
        q = self.open_question(zone)
        if not q:
            return
        if t > q.opened:
            q.tried.append(view)
        clear = [e for e, r, _ in result if r is not None]
        if clear:
            self._close(q, t, "answered", "; ".join(e.name for e in clear))
        elif not readings:
            q.empty_looks += 1
            if q.asks == "who" and (good_view or q.empty_looks >= 2):
                self._close(q, t, "unresolved", "a person was here and left before I could tell who")
            elif good_view:
                self._close(q, t, "answered", "nothing warm there" if view == "thermal" else "nothing there")
            elif q.empty_looks >= 2:
                self._close(q, t, "unresolved", "gone before I could check")
        elif len(q.tried) >= MAX_TRIES:
            self._close(q, t, "unresolved", "still unclear after a second look")

    def expire(self, t, end=False):
        done = []
        for q in self.questions:
            if q.status == "open" and (end or (t - q.opened) / 60 >= QUESTION_MAX_MIN):
                self._close(q, t, "unresolved", "ran out of time to check")
                done.append(q)
        return done

    @staticmethod
    def _close(q, t, status, answer):
        q.status, q.answer, q.closed = status, answer, t

    def export(self, night):
        return [dict(night=night, kind=e.kind, colour=e.colour, make=e.make, zone=e.zone, name=e.name,
                     clock=clock(e.first), at_night=is_night(e.first)) for e in self.entities]
