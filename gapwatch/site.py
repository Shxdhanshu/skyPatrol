"""The property: zones, geometry, clock helpers."""
import math
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = tomllib.loads((ROOT / "data/site.toml").read_text(encoding="utf-8"))
ZONES = SITE["zones"]
LABELS = {z: v["label"] for z, v in ZONES.items()}
M_PER_DEG = 111_320.0


def to_latlon(x, y):
    return (SITE["lat"] + y / M_PER_DEG,
            SITE["lon"] + x / (M_PER_DEG * math.cos(math.radians(SITE["lat"]))))


def to_xy(lat, lon):
    return ((lon - SITE["lon"]) * M_PER_DEG * math.cos(math.radians(SITE["lat"])),
            (lat - SITE["lat"]) * M_PER_DEG)


def zone_at(lat, lon):
    """Which zone the drone is over, worked out from GPS. None if it is between zones."""
    x, y = to_xy(lat, lon)
    d, name = min((math.dist((x, y), (v["x"], v["y"])), z) for z, v in ZONES.items())
    return name if d <= ZONES[name]["r"] else None


def pos(zone):
    return (0.0, 0.0) if zone in (None, "dock") else (ZONES[zone]["x"], ZONES[zone]["y"])


def distance(a, b):
    return math.dist(pos(a), pos(b))


# Time is seconds since 00:00 of the day the watch starts, so 00:05 after midnight is 86700.
def parse_clock(text, start=0):
    h, m = map(int, text.split(":")[:2])
    t = h * 3600 + m * 60
    return t + 86400 if t < start else t


def clock(t):
    t = int(t) % 86400
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}"


def is_night(t):
    h = int(t) % 86400 / 3600
    return h >= 21 or h < 5.5
