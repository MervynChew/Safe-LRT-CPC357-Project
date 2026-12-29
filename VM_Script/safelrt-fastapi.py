"""
SAFE-LRT - REST API for the dashboard (FastAPI)

Runs on the GCP VM next to safelrt_vm.py. It only reads MongoDB and sends the data
to the Flutter dashboard as JSON. It never changes the database.

Run:   python3 safelrt-fastapi.py
Stop:  Ctrl + C
"""

import getpass
import hashlib
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymongo
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

# ---------- Settings ----------
MONGO_URI = "mongodb://localhost:27017/"
DB_NAME = "safelrt"
PORT = 8000
DASHBOARD_URLS = ["http://localhost:8080", "http://127.0.0.1:8080"]     # where the Flutter website runs

SNAPSHOT_DIR = Path.home() / "safelrt" / "snapshots"
PASSWORD_FILE = Path.home() / ".safelrt_admin"      # made at the first start. Never put it on GitHub
ADMIN_USER = "admin"

DAYS = 5                       # days before today used for the passenger chart and the forecast
SLOT_MINUTES = 15              # passenger chart: one point every 15 minutes
REPORT_MINUTES = 5             # admin crowd chart: one point every 5 minutes
EMA_ALPHA = 0.2                # then smoothed with EMA, same as Lab Sheet 8
OFFLINE_S = 10                 # live_state older than 10 s = the VM program is not running
COLLISION_SECONDS = 5          # same as in safelrt_vm.py

# Next hour forecast
BUSY, CROWDED = 40, 70         # crowd in %, same as in safelrt_vm.py
MEDIUM_RISK, HIGH_RISK = 1, 3  # usual number of incidents in the next hour

# Key findings: a card gets a colour when it reaches these limits
MIN_INCIDENTS = 10             # with fewer incidents, a percentage says nothing
NO_TRAIN_LIMIT = 50            # % of the incidents that happen when no train is coming
PEAK_LIMIT = 25                # % of the incidents that happen in the same 2 hours
TRACK_LIMIT = 1                # people on the track
ZONE_LIMIT = 25                # % more people in one zone than in the other
DOWNTIME_LIMIT_S = 600         # a device was offline for 10 minutes or more in total

MALAYSIA = timezone(timedelta(hours=8))

mongo_client = pymongo.MongoClient(MONGO_URI, tz_aware=True, serverSelectionTimeoutMS=3000)
db = mongo_client[DB_NAME]

app = FastAPI(title="SAFE-LRT API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=DASHBOARD_URLS,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


# ---------- Small helpers ----------
def now():
    return datetime.now(MALAYSIA)


def midnight(day):
    return day.replace(hour=0, minute=0, second=0, microsecond=0)


def local(time_):
    """MongoDB gives UTC. The dashboard shows Malaysia time."""
    return time_.astimezone(MALAYSIA)


def clock(time_):
    return local(time_).strftime("%H:%M:%S")


def average(values):
    return round(sum(values) / len(values), 1) if values else None


def duration_text(seconds):
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min {seconds % 60} s"
    return f"{seconds // 3600} h {seconds % 3600 // 60} min"


def read_date(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=MALAYSIA)
    except ValueError:
        raise HTTPException(status_code=400, detail="date must look like 2026-12-29")


# ---------- Crowd: averages of every minute ----------
class DayCrowd:
    """Adds up the crowd readings of one day for every minute.

    It remembers the last reading it has seen, so the next request only reads the new ones.
    """

    def __init__(self, day):
        self.start, self.end = day, day + timedelta(days=1)
        self.last = None
        self.minutes = {}              # minute of the day -> [number of readings, sum of A, sum of B]

    def update(self):
        condition = {"$gt": self.last, "$lt": self.end} if self.last else {"$gte": self.start, "$lt": self.end}
        rows = db.crowd_readings.find({"time": condition}, {"_id": 0, "time": 1, "a_density": 1, "b_density": 1})
        for row in rows.sort("time", 1):
            self.last = row["time"]
            if row.get("a_density") is None or row.get("b_density") is None:
                continue
            minute = int((row["time"] - self.start).total_seconds() // 60)
            total = self.minutes.setdefault(minute, [0, 0, 0])
            total[0] += 1
            total[1] += row["a_density"]
            total[2] += row["b_density"]

    def averages(self):
        """{minute: (average of A, average of B)}"""
        return {minute: (a / count, b / count) for minute, (count, a, b) in self.minutes.items()}


crowd_days = {}
crowd_lock = threading.Lock()


def crowd_of(day):
    with crowd_lock:
        for old in [d for d in crowd_days if d < midnight(now()) - timedelta(days=30)]:
            del crowd_days[old]
        crowd = crowd_days.setdefault(day, DayCrowd(day))
        crowd.update()
        return crowd.averages()


def last_days():
    """The last 5 days before today, only the ones with data."""
    today = midnight(now())
    return [day for day in (today - timedelta(days=n) for n in range(DAYS, 0, -1)) if crowd_of(day)]


def smooth(values, alpha=EMA_ALPHA):
    """Exponential Moving Average (Lab Sheet 8). None = no data: the line breaks and the EMA starts again."""
    result, previous = [], None
    for value in values:
        if value is None:
            previous = None
        elif previous is None:
            previous = value
        else:
            previous = alpha * value + (1 - alpha) * previous
        result.append(None if previous is None else round(previous, 1))
    return result


# ---------- Passenger page: no login ----------
def is_running(live):
    return bool(live) and (now() - live["updated_at"]).total_seconds() <= OFFLINE_S


def passenger_message(a_level, b_level):
    if a_level == b_level == "crowded":
        return "Both zones are crowded. Please wait for the next train."
    if a_level == "crowded":
        return "Zone A is crowded. Please wait at Zone B."
    if b_level == "crowded":
        return "Zone B is crowded. Please wait at Zone A."
    return "Both zones have space."


@app.get("/api/public/now")
def public_now():
    live = db.live_state.find_one({"_id": "live"})
    if not is_running(live) or not live.get("camera_ok") or live.get("a_level") is None or live.get("b_level") is None:
        return {"available": False, "message": "Live crowd information is not available now.",
                "updated": clock(live["updated_at"]) if live else None}
    return {
        "available": True,
        "message": passenger_message(live["a_level"], live["b_level"]),
        "updated": clock(live["updated_at"]),
        "a": {"level": live["a_level"], "density": live["a_density"]},
        "b": {"level": live["b_level"], "density": live["b_density"]},
    }


@app.get("/api/public/usual")
def public_usual():
    """Average of the last days by time of day. Every day is averaged first, so every day counts the same."""
    today = midnight(now())
    slots = {}
    days = last_days()
    for day in days:
        day_slots = {}
        for minute, (a, b) in crowd_of(day).items():
            day_slots.setdefault(minute // SLOT_MINUTES, []).append((a, b))
        for slot, values in day_slots.items():
            slots.setdefault(slot, []).append((average([v[0] for v in values]), average([v[1] for v in values])))
    return {
        "days": len(days),                                                      # days that really have data
        "now": round((now() - today).total_seconds() / 3600, 3),              # hour of the day for the "Now" line
        "points": [{"hour": slot * SLOT_MINUTES / 60, "a": average([v[0] for v in values]),
                    "b": average([v[1] for v in values])} for slot, values in sorted(slots.items())],
    }


# ---------- Login ----------
tokens = set()             # given out after a correct login. Empty again when this program restarts


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def make_password():
    """Asks for the admin password at the first start and saves only its hash."""
    print("First start: choose the password for the admin page (user name: admin).")
    while True:
        password = getpass.getpass("New admin password (at least 8 characters, it stays hidden): ")
        if len(password) < 8:
            print("Too short.")
        elif password != getpass.getpass("Type it again: "):
            print("Not the same.")
        else:
            break
    salt = secrets.token_hex(16)
    PASSWORD_FILE.write_text(f"{salt} {password_hash(password, salt)}")
    PASSWORD_FILE.chmod(0o600)
    print(f"Saved. To change it later, delete {PASSWORD_FILE} and start again.\n")


class Login(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(data: Login):
    salt, saved = PASSWORD_FILE.read_text().split()
    correct = secrets.compare_digest(password_hash(data.password, salt), saved)
    if data.username != ADMIN_USER or not correct:
        time.sleep(1)                                    # makes guessing slow
        raise HTTPException(status_code=401, detail="Wrong user name or password")
    token = secrets.token_urlsafe(32)
    tokens.add(token)
    return {"token": token}


def admin_only(authorization: str = Header(default="")):
    if authorization[:7] != "Bearer " or authorization[7:] not in tokens:
        raise HTTPException(status_code=401, detail="Please log in")


@app.post("/api/logout", dependencies=[Depends(admin_only)])
def logout(authorization: str = Header(default="")):
    tokens.discard(authorization[7:])
    return {"ok": True}


# ---------- Admin page: live status and alerts ----------
@app.get("/api/admin/live", dependencies=[Depends(admin_only)])
def admin_live():
    live = db.live_state.find_one({"_id": "live"})
    if not is_running(live):
        return {"running": False, "updated": local(live["updated_at"]).strftime("%d %b %H:%M:%S") if live else None}

    alert = None
    if live.get("possible_collision"):
        arrival = db.train_events.find_one({"state": "at_platform"}, sort=[("time", -1)])
        time_ = arrival["time"] if arrival else live["updated_at"]
        alert = {"type": "collision", "id": f"collision {time_.isoformat()}", "time": clock(time_)}
    elif live.get("track_occupied") and live.get("train_state") != "at_platform":
        row = db.safety_incidents.find_one({"zone": "track", "status": "open"}, sort=[("start_time", -1)])
        start = row["start_time"] if row else live["updated_at"]
        alert = {"type": "track", "id": f"track {start.isoformat()}", "time": clock(start),
                 "seconds": max(round((now() - start).total_seconds()), 0)}

    def people(zone):
        return max(live.get(zone + "_count") or 0, 1) if live.get(zone + "_occupied") else 0

    return {
        "running": True,
        "updated": clock(live["updated_at"]),
        "train_state": live.get("train_state"),
        "platform_count": people("platform"),
        "track_count": people("track"),
        "led": live.get("led"),
        "buzzer": live.get("buzzer"),
        "camera_ok": bool(live.get("camera_ok")),
        "esp32_online": bool(live.get("esp32_online")),
        "a": {"level": live.get("a_level"), "density": live.get("a_density"), "count": live.get("a_count")},
        "b": {"level": live.get("b_level"), "density": live.get("b_density"), "count": live.get("b_count")},
        "alert": alert,
    }


# ---------- Admin page: next hour forecast ----------
def crowd_between(day, first_minute, last_minute):
    """Average crowd of Zone A and Zone B between two minutes of the day, or None without data."""
    crowd = crowd_of(day)
    rows = [crowd[m] for m in range(max(first_minute, 0), last_minute) if m in crowd]
    return [sum(r[zone] for r in rows) / len(rows) for zone in (0, 1)] if rows else None


def usual_crowd(days, first_minute, last_minute):
    """The same time of the day, averaged over these days."""
    rows = [r for r in (crowd_between(day, first_minute, last_minute) for day in days) if r]
    return [sum(r[zone] for r in rows) / len(rows) for zone in (0, 1)] if rows else None


def crowd_level(value):
    return "crowded" if value >= CROWDED else "busy" if value >= BUSY else "normal"


def join(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def suggestion(levels, risk):
    """One suggestion for the whole forecast. Staff is only mentioned when a zone is crowded."""
    reasons = [f"{name} may be {level}" for name, level in levels.items() if level != "normal"]
    places = [name for name, level in levels.items() if level != "normal"]
    if risk != "low":
        reasons.append(f"the incident risk is {risk}")
        places.append("the yellow zone")
    if not places:
        return {"level": "normal", "text": "Everything looks normal. No action needed."}
    reason = join(reasons)
    text = f"{reason[0].upper()}{reason[1:]}. Please pay attention to {join(places)}."
    if "crowded" in levels.values():
        return {"level": "crowded", "text": text + " Staff may be needed to handle the crowd."}
    return {"level": "busy", "text": text}


def next_hour(days, last_incidents, chosen=None):
    """Forecast for 60 minutes: the usual crowd at this time, corrected with the last 30 minutes.

    With a chosen time there are no last 30 minutes, so it is only the usual crowd.
    """
    time_ = chosen or now()
    minute = time_.hour * 60 + time_.minute
    usual = usual_crowd(days, minute, minute + 60)
    if usual is None:
        return None
    recent = None if chosen else crowd_between(midnight(time_), minute - 30, minute)
    usual_recent = usual_crowd(days, minute - 30, minute)
    values = []
    for zone in (0, 1):
        change = 1
        if recent and usual_recent and usual_recent[zone] >= 5:
            change = min(max(recent[zone] / usual_recent[zone], 0.5), 2)       # at most half or double
        values.append(min(round(usual[zone] * change), 100))

    starts = [local(r["start_time"]) for r in last_incidents]
    in_that_hour = sum(minute <= t.hour * 60 + t.minute < minute + 60 for t in starts) / len(days)
    risk = "high" if in_that_hour >= HIGH_RISK else "medium" if in_that_hour >= MEDIUM_RISK else "low"
    zones = [{"name": name, "density": value, "level": crowd_level(value)}
             for name, value in zip(("Zone A", "Zone B"), values)]
    return {
        "from": f"{time_:%H:%M}", "to": f"{time_ + timedelta(hours=1):%H:%M}",
        "zones": zones,
        "risk": {"level": risk, "incidents": round(in_that_hour, 1)},
        "suggestion": suggestion({zone["name"]: zone["level"] for zone in zones}, risk),
    }


@app.get("/api/admin/forecast", dependencies=[Depends(admin_only)])
def admin_forecast(time: str = ""):
    """time: empty = from now, or a time like 18:00 to look at another hour of the day."""
    chosen = None
    if time:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time):
            raise HTTPException(status_code=400, detail="time must look like 18:00")
        chosen = midnight(now()) + timedelta(hours=int(time[:2]), minutes=int(time[3:]))
    days = last_days()
    today = midnight(now())
    incidents = list(db.safety_incidents.find({"start_time": {"$gte": today - timedelta(days=DAYS), "$lt": today}},
                                              {"start_time": 1}))
    return {"days": len(days), "forecast": next_hour(days, incidents, chosen) if days else None}


# ---------- Admin page: key findings and heatmap of a date range ----------
def track_card(incidents):
    count = sum(r["zone"] == "track" for r in incidents)
    return {"title": "Track incidents", "value": str(count), "text": "time a person was on the track" if count == 1 else "times a person was on the track",
            "marked": count >= TRACK_LIMIT}


def no_train_card(incidents):
    total = len(incidents)
    count = sum(r["train_state"] == "none" for r in incidents)
    share = round(100 * count / total) if total else 0
    return {"title": "No train coming", "value": f"{share}%" if total else "–",
            "text": f"{count} of {total} incidents happened when no train was coming" if total else "No incidents",
            "bars": [{"value": share}], "marked": total >= MIN_INCIDENTS and share >= NO_TRAIN_LIMIT}


def peak_card(incidents):
    total = len(incidents)
    if not total:
        return {"title": "Peak time", "value": "–", "text": "No incidents", "marked": False}
    hours = [local(r["start_time"]).hour for r in incidents]
    in_two_hours = [hours.count(h) + hours.count(h + 1) for h in range(23)]
    peak = in_two_hours.index(max(in_two_hours))
    share = round(100 * in_two_hours[peak] / total)
    return {"title": "Peak time", "value": f"{peak:02}:00 to {peak + 2:02}:00",
            "text": f"{share}% of all incidents happened in these 2 hours", "bars": [{"value": share}],
            "marked": total >= MIN_INCIDENTS and share >= PEAK_LIMIT}


def zone_card(days):
    usual = usual_crowd(days, 6 * 60, 24 * 60)
    if not usual or max(usual) == 0:
        return {"title": "Fuller zone", "value": "–", "text": "No crowd data", "marked": False}
    full = "Zone A" if usual[0] >= usual[1] else "Zone B"
    return {"title": "Fuller zone", "value": full, "text": "Average crowd from 06:00 to 24:00",
            "bars": [{"name": "Zone A", "value": round(usual[0])}, {"name": "Zone B", "value": round(usual[1])}],
            "marked": max(usual) >= min(usual) * (1 + ZONE_LIMIT / 100)}


def downtime_card(first, end, has_data):
    offline = {}
    for row in db.device_events.find({"down_time": {"$gte": first, "$lt": end}}):
        up = min(row.get("up_time") or now(), end)
        offline[row["device"]] = offline.get(row["device"], 0) + max((up - row["down_time"]).total_seconds(), 0)
    if not offline:
        return {"title": "Longest device downtime", "value": "None" if has_data else "–",
                "text": "All devices stayed online" if has_data else "No data", "marked": False}
    worst, *others = sorted(offline.items(), key=lambda item: -item[1])
    return {"title": "Longest device downtime", "value": f"{worst[0]}, {duration_text(worst[1])}",
            "text": "Others: " + (", ".join(f"{name} {duration_text(s)}" for name, s in others) or "none"),
            "marked": worst[1] >= DOWNTIME_LIMIT_S}


@app.get("/api/admin/trends", dependencies=[Depends(admin_only)])
def admin_trends(start: str, end: str):
    """Both dates are included."""
    first, last = read_date(start), read_date(end)
    if not 0 <= (last - first).days < 60:
        raise HTTPException(status_code=400, detail="Choose 1 to 60 days")
    today = midnight(now())
    all_days = [last - timedelta(days=n) for n in range((last - first).days + 1)]           # newest first
    after = last + timedelta(days=1)
    incidents = list(db.safety_incidents.find({"start_time": {"$gte": first, "$lt": after}},
                                              {"start_time": 1, "zone": 1, "train_state": 1}))
    with_data = [day for day in all_days if crowd_of(day)]

    heatmap = {day: {"label": f"{day:%a} {day.day} {day:%b}" + (", today" if day == today else ""),
                     "today": day == today, "has_data": day in with_data,
                     "counts": [0] * 24, "critical": [False] * 24} for day in all_days}
    for row in incidents:
        time_ = local(row["start_time"])
        day = heatmap[midnight(time_)]
        day["has_data"] = True
        day["counts"][time_.hour] += 1
        day["critical"][time_.hour] |= row["zone"] == "track"

    return {
        "days_with_data": sum(day["has_data"] for day in heatmap.values()),
        "findings": [track_card(incidents), no_train_card(incidents), peak_card(incidents),
                     zone_card(with_data), downtime_card(first, after, bool(with_data))],
        "heatmap": list(heatmap.values()),
        "hour_now": now().hour,
    }


# ---------- Admin page: everything of one date ----------
def is_possible_collision(incident, arrivals):
    """On the track when the train arrived, or up to 5 s before."""
    if incident["zone"] != "track":
        return False
    end = incident.get("end_time")
    return any(incident["start_time"] <= arrival and
               (end is None or end >= arrival - timedelta(seconds=COLLISION_SECONDS)) for arrival in arrivals)


def has_photo(name):
    return bool(name) and (SNAPSHOT_DIR / name).is_file()


def day_or_clock(time_, start, end):
    """Only the time, or also the date when it was on another day."""
    return clock(time_) if start <= time_ < end else local(time_).strftime("%d %b %H:%M:%S")


def summary(rows):
    return {"incidents": len(rows), "people": sum(r["max_persons"] for r in rows),
            "average_seconds": average([r["duration_s"] for r in rows if r.get("duration_s") is not None])}


@app.get("/api/admin/day", dependencies=[Depends(admin_only)])
def admin_day(date: str):
    start = read_date(date)
    end = start + timedelta(days=1)

    arrivals = [e["time"] for e in db.train_events.find(
        {"state": "at_platform", "time": {"$gte": start, "$lt": end}}, {"time": 1})]
    rows = list(db.safety_incidents.find({"start_time": {"$gte": start, "$lt": end}}).sort("start_time", -1))
    yellow = [r for r in rows if r["zone"] == "platform"]
    track = [r for r in rows if r["zone"] == "track"]
    incidents = [{
        "time": clock(r["start_time"]),
        "place": "Yellow zone" if r["zone"] == "platform" else "Track",
        "duration": "Still there" if r.get("duration_s") is None else f"{r['duration_s']:.1f} s",
        "people": r["max_persons"],
        "severity": r["severity"],
        "possible_collision": is_possible_collision(r, arrivals),
        "train_state": r["train_state"],
        "photo": r["snapshot"] if has_photo(r.get("snapshot")) else None,
    } for r in rows]

    averages = crowd_of(start)
    groups = [[averages[m] for m in range(first, first + REPORT_MINUTES) if m in averages]
              for first in range(0, max(averages) + 1, REPORT_MINUTES)] if averages else []
    crowd = {"step": REPORT_MINUTES,                       # None = no data
             "a": smooth([sum(v[0] for v in group) / len(group) if group else None for group in groups]),
             "b": smooth([sum(v[1] for v in group) / len(group) if group else None for group in groups])}

    downtime = [{
        "device": r["device"],
        "down": day_or_clock(r["down_time"], start, end),
        "up": day_or_clock(r["up_time"], start, end) if r.get("up_time") else "Still down",
        "duration": duration_text(r["duration_s"] if r.get("up_time") else
                                  max((now() - r["down_time"]).total_seconds(), 0)),
    } for r in db.device_events.find({"down_time": {"$lt": end}, "$or": [{"up_time": None}, {"up_time": {"$gte": start}}]}
                                     ).sort("down_time", -1)]

    return {
        "yellow": summary(yellow) | {"serious": sum(r["severity"] == "serious" for r in yellow)},
        "track": summary(track) | {"collisions": sum(i["possible_collision"] for i in incidents)},
        "crowd": crowd,
        "incidents": incidents,
        "downtime": downtime,
    }


@app.get("/api/admin/photo/{name}", dependencies=[Depends(admin_only)])
def admin_photo(name: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.jpg", name) or not has_photo(name):
        raise HTTPException(status_code=404, detail="No photo")
    return FileResponse(SNAPSHOT_DIR / name, media_type="image/jpeg")


# ---------- Start ----------
if __name__ == "__main__":
    if not PASSWORD_FILE.exists():
        make_password()
    # The first passenger page needs 5 days of readings: load them now, so the page opens fast
    threading.Thread(target=public_usual, daemon=True).start()
    try:
        uvicorn.run(app, host="0.0.0.0", port=PORT, access_log=False)
    finally:
        mongo_client.close()