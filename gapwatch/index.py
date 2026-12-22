"""The searchable record of every frame. SQLite, because every question we get is about time, place or object,
and that is what an ordinary database index is good at. A vector database would add cost and lose exact times."""
import json
import sqlite3

from gapwatch.memory import LOOK_LASTS_S
from gapwatch.reader import KIND, MAKES, SAME
from gapwatch.site import LABELS, clock, parse_clock

SCHEMA = """
create table watches(id text primary key, night text, title text, t0 real, t1 real);
create table frames(id text primary key, watch text, t real, clock text, zone text, view text, text text, lat real, lon real, alt real, battery real);
create table sightings(frame text, watch text, t real, zone text, kind text, label text, colour text, make text, activity text, role text, says text);
create table alerts(id text primary key, watch text, t real, clock text, zone text, severity text, rule text, title text, why text, frames text, incident text, advice text, withdrawn text);
create table visits(watch text, t real, clock text, last real, zone text, kind text, label text, colour text, make text, role text, activity text, name text, frame text);
create index f_time on frames(watch, t); create index f_zone on frames(zone, t);
create index s_label on sightings(label, t); create index s_kind on sightings(kind, t);
"""


class Index:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.has_fts = False
        try:
            self.db.execute("create virtual table frames_fts using fts5(frame unindexed, watch unindexed, text)")
            self.has_fts = True
        except sqlite3.OperationalError:
            self.has_fts = False

    def add(self, r):
        d, w = self.db, r["watch"]
        d.execute("insert into watches values(?,?,?,?,?)", (w, r["night"], r["title"], r["start"], r["end"]))
        for s in r["steps"]:
            if not s["id"] or not s["zone"]:
                continue
            x = s["telemetry"]
            d.execute("insert into frames values(?,?,?,?,?,?,?,?,?,?,?)",
                      (s["id"], w, s["t"], s["clock"], s["zone"], s["view"], s["text"], x["lat"], x["lon"], x["alt"], x["battery"]))
            if self.has_fts:
                d.execute("insert into frames_fts values(?,?,?)", (s["id"], w, s["text"]))
            d.executemany("insert into sightings values(?,?,?,?,?,?,?,?,?,?,?)",
                          [(s["id"], w, s["t"], s["zone"], q["kind"], q.get("label", ""), q.get("colour"), q.get("make"), q.get("activity"),
                            q.get("role"), q["says"]) for q in s["readings"]])
        d.executemany("insert into alerts values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      [(a["id"], w, a["t"], a["clock"], a["zone"], a["severity"], a["rule"], a["title"], "; ".join(a["why"]), json.dumps(a["frames"]),
                        a["incident"], a["advice"], a["withdrawn"]) for a in r["alerts"]])
        for e in r["entities"]:
            for t, frame, last in e["arrivals"]:
                d.execute("insert into visits values(?,?,?,?,?,?,?,?,?,?,?,?,?)", (w, t, clock(t), last, e["zone"], e["kind"], e["label"], e["colour"],
                                                                            e["make"], e["role"], e["activity"], e["name"], frame))
        d.commit()
        return self

    def search_text(self, query, watch=None, limit=20):
        """Fast full-text lookup using SQLite FTS5 when available, falling back to LIKE."""
        tokens = [t for t in query.lower().split() if t.isalnum()]
        if not tokens:
            return []
        if self.has_fts:
            fts_q = " AND ".join(f'"{t}"*' for t in tokens[:6])
            sql = "select f.id, f.watch, f.clock, f.zone, f.view, f.text from frames_fts idx join frames f on f.id = idx.frame where frames_fts match ?"
            args = [fts_q]
            if watch:
                sql += " and f.watch = ?"
                args.append(watch)
            sql += " order by f.watch, f.t limit ?"
            args.append(limit)
            rows = self._rows(sql, args)
        else:
            sql = "select id, watch, clock, zone, view, text from frames where 1=1"
            args = []
            for t in tokens[:6]:
                sql += " and lower(text) like ?"
                args.append(f"%{t}%")
            if watch:
                sql += " and watch = ?"
                args.append(watch)
            sql += " order by watch, t limit ?"
            args.append(limit)
            rows = self._rows(sql, args)
        for r in rows:
            r["place"] = LABELS[r["zone"]]
        return rows

    def _rows(self, sql, args):
        return [dict(x) for x in self.db.execute(sql, args)]

    def _span(self, watch, time_from, time_to):
        w = self.db.execute("select t0, t1 from watches where id = ?", (watch,)).fetchone()
        if not w:
            raise ValueError(f"unknown watch {watch!r}")
        t0 = parse_clock(time_from, w["t0"]) if time_from else w["t0"]
        t1 = parse_clock(time_to, t0) if time_to else w["t1"]
        return max(t0, w["t0"]), min(max(t1, t0), w["t1"])

    # ---- the five lookups; people, the offline answerer and the LLM all use these same ones ----
    def find(self, thing=None, zone=None, watch=None, time_from=None, time_to=None, limit=12):
        """Frames where something was seen. thing can be an object ("truck"), a colour, a make, an action or any word."""
        sql, args = "select f.id, f.watch, f.clock, f.zone, f.view, f.text, group_concat(s.says, '; ') says from frames f join sightings s on s.frame = f.id where 1=1", []
        for word in (thing or "").lower().replace("-", "").split():
            if word in ("down", "over", "around", "about", "there", "here", "the", "a", "an", "with", "carrying", "holding", "seen", "found"):
                continue
            word = {"people": "person", "anyone": "person", "someone": "person", "anybody": "person", "vehicles": "vehicle", "animals": "animal", "collapsed": "lying", "unconscious": "lying", "fallen": "lying"}.get(word, word)
            word = word[:-1] if word.endswith("s") and word[:-1] in KIND else word
            label = SAME.get(word, word)
            if word in MAKES:       # "f150" means that make, not every truck
                sql, args = sql + " and lower(coalesce(s.make,'')) like ?", args + [f"%{word}%"]
            elif word in ("person", "vehicle", "animal", "fire", "gate", "object", "unclear"):
                sql, args = sql + " and s.kind = ?", args + [word]
            elif word in KIND and KIND[word] == "person" and word not in ("guard", "staff", "courier"):
                sql, args = sql + " and s.kind = 'person'", args
            else:
                sql += " and (s.label = ? or s.colour = ? or s.role = ? or s.activity = ? or lower(coalesce(s.make,'')) like ? or lower(f.text) like ?)"
                args += [label, word, word, word, f"%{word}%", f"%{word}%"]
        if zone:
            sql, args = sql + " and f.zone = ?", args + [zone]
        if watch:
            t0, t1 = self._span(watch, time_from, time_to)
            sql, args = sql + " and f.watch = ? and f.t between ? and ?", args + [watch, t0, t1]
        rows = self._rows(sql + " group by f.id order by f.watch, f.t", args)
        for r in rows:
            r["place"] = LABELS[r["zone"]]
        step = max(1, len(rows) // max(1, limit))
        return dict(total=len(rows), nights=sorted({r["watch"] for r in rows}), frames=rows[::step][:limit])

    def visits(self, thing=None, zone=None, watch=None):
        """How many times something came. A new visit counts only after the drone saw the place without it."""
        sql, args = "select * from visits where kind != 'object'", []
        for word in (thing or "").lower().replace("-", "").split():
            word = word[:-1] if word.endswith("s") and word[:-1] in KIND else word
            word = {"people": "person", "anyone": "person", "anybody": "person", "vehicles": "vehicle", "animals": "animal"}.get(word, word)
            if word in MAKES:
                sql, args = sql + " and lower(coalesce(make,'')) like ?", args + [f"%{word}%"]
            elif word in ("person", "vehicle", "animal", "fire", "gate") or KIND.get(word) == "person" and word not in ("guard", "staff", "courier"):
                sql, args = sql + " and kind = ?", args + [KIND.get(word, word)]
            else:
                sql, args = sql + " and ? in (label, colour, role, activity)", args + [SAME.get(word, word)]
        for col, v in (("zone", zone), ("watch", watch)):
            if v:
                sql, args = sql + f" and {col} = ?", args + [v]
        out = []
        for r in self._rows(sql + " order by watch, t", args):
            # the drone can lose sight of one thing for a while; under 30 minutes that is the same visit
            same = next((v for v in out if (v["watch"], v["zone"], v["kind"], v["colour"], v["make"]) == (r["watch"], r["zone"], r["kind"], r["colour"], r["make"])
                         and r["t"] - v["last"] <= 1800), None)
            if same:
                same["last"] = max(same["last"], r["last"])
            else:
                out.append(r)
        # vehicles can be told apart by colour and make; people cannot, so no claim is made about how many different people came
        kinds = {(v["kind"], v["colour"], v["make"], v["label"]) for v in out}
        return dict(total=len(out), different=None if any(v["kind"] == "person" for v in out) else len(kinds),
                    visits=[dict(name=v["name"], place=LABELS[v["zone"]], clock=v["clock"], watch=v["watch"], frame=v["frame"]) for v in out[:12]])

    def alerts(self, watch=None, severity=None, zone=None):
        """Alerts with the rule that fired and the evidence."""
        sql, args = "select id, watch, clock, zone, severity, rule, title, why, frames, incident, advice, withdrawn from alerts where 1=1", []
        for col, v in (("watch", watch), ("severity", severity), ("zone", zone)):
            if v:
                sql, args = sql + f" and {col} = ?", args + [v]
        rows = self._rows(sql + " order by watch, t", args)
        for r in rows:
            r["frames"] = json.loads(r["frames"])
        return dict(total=len(rows), alerts=rows)

    def coverage(self, watch, zone=None, time_from=None, time_to=None):
        """When the drone was looking at a zone, and when nobody was. This is what separates "nothing there" from "not looked"."""
        t0, t1 = self._span(watch, time_from, time_to)
        out = []
        for z in [zone] if zone else LABELS:
            looks = [x["t"] for x in self._rows("select t from frames where watch=? and zone=? and t between ? and ? order by t", (watch, z, t0 - LOOK_LASTS_S, t1))]
            gaps, cursor = [], t0
            for t in looks:
                if t > cursor:
                    gaps.append((cursor, t))
                cursor = max(cursor, t + LOOK_LASTS_S)
            if cursor < t1:
                gaps.append((cursor, t1))
            gaps.sort(key=lambda g: g[0] - g[1])
            out.append(dict(zone=z, place=LABELS[z], looks=len([t for t in looks if t >= t0]), unwatched_min=round(sum(b - a for a, b in gaps) / 60),
                            longest_gaps=[dict(start=clock(a), end=clock(b), minutes=round((b - a) / 60)) for a, b in gaps[:3]]))
        return dict(watch=watch, start=clock(t0), end=clock(t1), zones=out)

    def objects(self, watch=None):
        """Everything seen, with counts of frames."""
        sql = "select kind, label, colour, make, count(distinct frame) frames from sightings where kind != 'unclear'"
        rows = self._rows(sql + (" and watch = ?" if watch else "") + " group by kind, label, colour, make order by frames desc limit 25", [watch] if watch else [])
        return dict(total=len(rows), things=rows)

    def telemetry(self, watch=None):
        """Battery, altitude, look counts, and flight-envelope safety limits for a watch (or all watches)."""
        from gapwatch import planner
        sql = "select watch, count(*) looks, round(min(battery),1) min_battery, round(max(battery),1) max_battery, round(avg(battery),1) avg_battery, round(min(alt),0) min_alt, round(max(alt),0) max_alt, count(case when view='low' then 1 end) low_looks, count(case when view='thermal' then 1 end) thermal_looks from frames"
        rows = self._rows(sql + (" where watch = ?" if watch else "") + " group by watch order by watch", [watch] if watch else [])
        return dict(
            total=len(rows),
            watches=rows,
            safety_limits=dict(
                battery_reserve_pct=planner.RESERVE,
                short_recharge_pct=planner.SHORT_CHARGE,
                max_wind_ms=planner.MAX_WIND,
                max_wind_low_flight_ms=planner.MAX_WIND_LOW,
                cruise_speed_ms=planner.SPEED,
            ),
        )
