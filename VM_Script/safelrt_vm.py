"""
SAFE-LRT - VM program

Runs on the GCP VM. It:
  1. receives messages from the camera (laptop) and the ESP32 through MQTT
  2. saves them into MongoDB (database "safelrt")
  3. decides the LED and buzzer, and sends the command to the ESP32

Run:   python3 safelrt_vm.py
Stop:  Ctrl + C
"""

import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import pymongo

# ---------- Settings ----------
MQTT_HOST = "localhost"            # MQTT runs on this same VM
MQTT_PORT = 1883
TOPIC_CAMERA = "safelrt/STN01/camera"
TOPIC_TRAIN = "safelrt/STN01/train"
TOPIC_CMD = "safelrt/STN01/cmd"
TOPIC_SNAPSHOT = "safelrt/STN01/snapshot/"

MONGO_URI = "mongodb://localhost:27017/"
DB_NAME = "safelrt"
SOURCE = {"source": "live"}        # saved in every new row. Final submission: change it to  SOURCE = {}
SNAPSHOT_DIR = Path.home() / "safelrt" / "snapshots"

SERIOUS_SECONDS = 5                # yellow zone for 5 s or more = serious
COLLISION_SECONDS = 5              # on the track up to 5 s before the train arrived = possible collision
REJOIN_SECONDS = 5                 # same person back in the yellow zone within 5 s = same incident
CAMERA_SILENT_S = 10               # no camera message for 10 s = camera down
ESP32_SILENT_S = 10                # no ESP32 message for 10 s = ESP32 down
RESEND_CMD_S = 5                   # send the current command again every 5 s
VM_DOWN_S = 10                     # this program was not running for more than 10 s = VM down
MISMATCH_LIMIT = 3                 # camera count disagrees 3 times in a row = message was lost

ZONES = ("platform", "track")      # "platform" is the yellow zone
TRAIN_STATES = ("none", "approaching", "arriving", "at_platform")
MALAYSIA = timezone(timedelta(hours=8))

# ---------- Log (Malaysia time) ----------
logging.Formatter.converter = lambda *args: datetime.now(MALAYSIA).timetuple()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(), logging.FileHandler("safelrt_vm.log")],
)
log = logging.getLogger("safelrt")


# ---------- Small helpers ----------
def now():
    return datetime.now(timezone.utc)


def parse_time(text):
    """Turn the "ts" text into a real date. Use the current time if it is missing or wrong."""
    try:
        value = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return now()
    if value.tzinfo is None:
        value = value.replace(tzinfo=MALAYSIA)
    return value.astimezone(timezone.utc)


def get_severity(zone, duration_s):
    if zone == "track":
        return "critical"
    return "serious" if duration_s >= SERIOUS_SECONDS else "normal"


def file_name_only(path):
    """C:/Users/.../photo.jpg -> photo.jpg"""
    if not path:
        return None
    return re.split(r"[\\/]", str(path))[-1] or None


def whole_number(value, default=0):
    return int(value) if isinstance(value, (int, float)) else default


class SafeLrt:
    def __init__(self, db, publish):
        self.db = db
        self.publish = publish            # function that sends a command to the ESP32
        self.lock = threading.Lock()      # MQTT and the timer must not change things at the same time

        self.occupied = {"platform": False, "track": False}
        self.count = {"platform": 0, "track": 0}
        self.open_row = {"platform": None, "track": None}
        self.mismatch = {"platform": [], "track": []}
        self.stay_start = {"platform": None, "track": None}   # when the current stay in the zone began
        self.time_inside = {"platform": 0, "track": 0}        # time of the earlier stays in the same incident
        self.last_yellow = None           # the last closed yellow zone incident, it may continue

        self.started = now()
        self.down_row = {"Camera": None, "ESP32": None}       # the open row in device_events
        self.camera_id = "cam1"           # updated from the camera messages

        self.train_state = "unknown"
        self.last_saved_train_state = None
        self.camera_ok = False
        self.camera_seen = None
        self.esp32_seen = None
        self.crowd = {}

        self.last_track_end = None        # when the last track incident ended
        self.possible_collision = False   # someone was on the track when the train arrived

        self.last_cmd = None
        self.last_cmd_time = 0

    # ---------- Database ----------
    def write(self, action):
        """Run one database action. An error is printed, but the program keeps running."""
        try:
            return action()
        except pymongo.errors.PyMongoError as error:
            log.error("MongoDB error: %s", error)
            return None

    def prepare_database(self):
        self.db.safety_incidents.create_index("start_time")
        self.db.crowd_readings.create_index("time")
        self.db.train_events.create_index("time")
        self.db.device_events.create_index("down_time")

        last = self.db.train_events.find_one(sort=[("time", -1)])
        self.last_saved_train_state = last["state"] if last else None

        # Incidents that were still open when this program stopped last time
        for row in list(self.db.safety_incidents.find({"status": "open"})):
            reading = self.db.crowd_readings.find_one(
                {"time": {"$gte": row["start_time"]}}, sort=[("time", -1)])
            end = reading["time"] if reading else row["start_time"]
            duration = round((end - row["start_time"]).total_seconds(), 2)
            self.db.safety_incidents.update_one({"_id": row["_id"]}, {"$set": {
                "end_time": end,
                "duration_s": duration,
                "severity": get_severity(row["zone"], duration),
                "status": "unknown_end",
            }})
            log.warning("closed an old open incident (%s) from the last run", row["zone"])

        # A camera or ESP32 that was already down continues with the same row
        for row in self.db.device_events.find({"up_time": None}):
            self.down_row[row["device"]] = row

        # live_state is written every second, so its last update shows when this program stopped
        live = self.db.live_state.find_one({"_id": "live"})
        if live and (self.started - live["updated_at"]).total_seconds() > VM_DOWN_S:
            self.save_downtime("VM", live["updated_at"], self.started)

    # ---------- Device downtime: one row each time a device goes down ----------
    def save_downtime(self, device, down_time, up_time=None):
        row = {
            "device": device,
            "down_time": down_time,
            "up_time": up_time,
            "duration_s": round((up_time - down_time).total_seconds(), 2) if up_time else None,
            **SOURCE,
        }
        self.write(lambda: self.db.device_events.insert_one(row))
        log.info("SAVED downtime %s from %s%s", device, down_time.astimezone(MALAYSIA).strftime("%H:%M:%S"),
                 f" for {row['duration_s']}s" if up_time else "")
        return row

    def device_down(self, device, down_time):
        if self.down_row[device] is None:
            self.down_row[device] = self.save_downtime(device, down_time)

    def device_up(self, device):
        row, self.down_row[device] = self.down_row[device], None
        if row is None:
            return
        up_time = max(now(), row["down_time"])
        duration = round((up_time - row["down_time"]).total_seconds(), 2)
        self.write(lambda: self.db.device_events.update_one(
            {"_id": row["_id"]}, {"$set": {"up_time": up_time, "duration_s": duration}}))
        log.info("SAVED downtime %s is over after %ss", device, duration)

    # ---------- Incidents ----------
    def open_incident(self, zone, start, persons, track_ids, snapshot):
        row = {
            "camera_id": self.camera_id,
            "zone": zone,
            "start_time": start,
            "end_time": None,
            "duration_s": None,
            "persons": persons,
            "max_persons": persons,
            "track_ids": track_ids,
            "severity": "critical" if zone == "track" else "normal",
            "train_state": self.train_state,
            "snapshot": snapshot,
            "status": "open",
            **SOURCE,
        }
        self.open_row[zone] = row
        self.stay_start[zone], self.time_inside[zone] = start, 0
        self.write(lambda: self.db.safety_incidents.insert_one(row))
        log.info("SAVED incident OPEN   zone=%s persons=%s train=%s", zone, persons, self.train_state)

    def continue_incident(self, event, start):
        """Same person back in the yellow zone within 5 s: open the same row again."""
        last, self.last_yellow = self.last_yellow, None
        if last is None or (start - last["end_time"]).total_seconds() > REJOIN_SECONDS:
            return False
        row, ids = last["row"], event.get("track_ids") or []
        if not set(ids) & set(row["track_ids"]):
            return False                                 # another person
        row["track_ids"] = sorted(set(row["track_ids"]) | set(ids))
        row["max_persons"] = max(last["max_persons"], whole_number(event.get("persons"), 1))
        row["snapshot"] = row["snapshot"] or file_name_only(event.get("snapshot"))
        self.open_row["platform"] = row
        self.stay_start["platform"], self.time_inside["platform"] = start, last["duration_s"]
        self.write(lambda: self.db.safety_incidents.update_one({"_id": row["_id"]}, {"$set": {
            "end_time": None, "duration_s": None, "status": "open", "track_ids": row["track_ids"],
            "max_persons": row["max_persons"], "snapshot": row["snapshot"],
        }}))
        log.info("SAVED incident CONTINUES zone=platform, same person came back (%ss inside so far)",
                 last["duration_s"])
        return True

    def close_incident(self, zone, end, status="closed", duration=None, max_persons=0, may_continue=False):
        row = self.open_row[zone]
        if row is None:
            return
        self.open_row[zone] = None
        if zone == "track":
            self.last_track_end = end
        if duration is None:
            duration = max((end - self.stay_start[zone]).total_seconds(), 0)
        duration = round(self.time_inside[zone] + duration, 2)     # only the time inside the zone
        max_persons = max(row["max_persons"], max_persons)
        severity = get_severity(zone, duration)
        if zone == "platform":
            self.last_yellow = {"row": row, "end_time": end, "duration_s": duration,
                                "max_persons": max_persons} if may_continue else None
        self.write(lambda: self.db.safety_incidents.update_one({"_id": row["_id"]}, {"$set": {
            "end_time": end,
            "duration_s": duration,
            "max_persons": max_persons,
            "severity": severity,
            "status": status,
        }}))
        log.info("SAVED incident CLOSED zone=%s duration=%ss severity=%s status=%s",
                 zone, duration, severity, status)

    # ---------- Messages from the camera ----------
    def on_camera(self, event):
        name = event.get("event")
        handlers = {
            "zone_enter": self.zone_enter,
            "zone_exit": self.zone_exit,
            "crowd_status": self.crowd_status,
            "camera_fault": self.camera_fault,
            "camera_restored": lambda event: log.info("camera is working again"),
            "crowd_announcement": lambda event: log.info("announcement: %s", event.get("message")),
        }
        if name not in handlers:
            log.warning("ignored unknown camera event: %s", name)
            return
        with self.lock:
            self.camera_seen = now()
            self.camera_id = str(event.get("camera_id") or self.camera_id)
            if name != "camera_fault" and not self.camera_ok:
                self.camera_ok = True
                log.info("camera ONLINE")
                self.device_up("Camera")
            handlers[name](event)
            self.decide()

    def zone_enter(self, event):
        zone = event.get("zone")
        if zone not in ZONES:
            log.warning("ignored zone_enter with unknown zone: %s", zone)
            return
        start = parse_time(event.get("ts"))
        self.occupied[zone] = True
        self.mismatch[zone] = []
        self.decide()                                    # buzzer first, database after
        if self.open_row[zone]:                          # the last zone_exit was lost
            self.close_incident(zone, start, status="unknown_end")
        if zone == "platform" and self.train_state == "at_platform":
            log.info("yellow zone entered while boarding: not an incident")
            return
        if zone == "platform" and self.continue_incident(event, start):
            return
        self.open_incident(zone, start, max(whole_number(event.get("persons"), 1), 1),
                           event.get("track_ids") or [], file_name_only(event.get("snapshot")))

    def zone_exit(self, event):
        zone = event.get("zone")
        if zone not in ZONES:
            log.warning("ignored zone_exit with unknown zone: %s", zone)
            return
        self.occupied[zone] = False
        self.mismatch[zone] = []
        self.decide()
        if self.open_row[zone] is None:
            log.info("zone_exit (%s) without an open incident: nothing to close", zone)
            return
        end = parse_time(event.get("ts"))
        duration = event.get("duration_s")
        max_persons = whole_number(event.get("max_persons"))
        # The camera counts the whole stay. If our row started later (after boarding, or after
        # the camera came back), use our own start time and count instead.
        our_duration = (end - self.stay_start[zone]).total_seconds()
        if not isinstance(duration, (int, float)) or abs(duration - our_duration) > 1:
            duration, max_persons = None, 0
        self.close_incident(zone, end, duration=duration, max_persons=max_persons, may_continue=True)

    def crowd_status(self, event):
        if "fault" in (event.get("a_level"), event.get("b_level")):
            return
        if event.get("a_count") is None and event.get("b_count") is None:
            log.warning("crowd_status without a_count and b_count: is the camera using the old format?")
            return
        time_ = parse_time(event.get("ts"))
        fields = ("a_count", "a_density", "a_level", "b_count", "b_density", "b_level",
                  "total", "platform_count", "track_count", "advice")
        self.crowd = {field: event.get(field) for field in fields}
        row = {"camera_id": self.camera_id, "time": time_, **self.crowd, **SOURCE}
        self.write(lambda: self.db.crowd_readings.insert_one(row))

        for zone in ZONES:
            count = event.get(zone + "_count")
            if isinstance(count, (int, float)):
                self.count[zone] = int(count)
                self.update_max_persons(zone)
                self.check_lost_message(zone, time_)

    def update_max_persons(self, zone):
        row = self.open_row[zone]
        if row and self.count[zone] > row["max_persons"]:
            row["max_persons"] = self.count[zone]
            self.write(lambda: self.db.safety_incidents.update_one(
                {"_id": row["_id"]}, {"$set": {"max_persons": row["max_persons"]}}))

    def check_lost_message(self, zone, time_):
        """If the camera count disagrees 3 times in a row, trust the camera count."""
        if (self.count[zone] > 0) == self.occupied[zone]:
            self.mismatch[zone] = []
            return
        self.mismatch[zone].append(time_)
        if len(self.mismatch[zone]) < MISMATCH_LIMIT:
            return
        first_time = self.mismatch[zone][0]
        self.mismatch[zone] = []
        if self.occupied[zone]:
            log.warning("a zone_exit was lost (%s): corrected with the camera count", zone)
            self.occupied[zone] = False
            self.close_incident(zone, first_time, status="unknown_end")
        else:
            log.warning("a zone_enter was lost (%s): corrected with the camera count", zone)
            self.occupied[zone] = True
            if not (zone == "platform" and self.train_state == "at_platform"):
                self.open_incident(zone, first_time, self.count[zone], [], None)

    def camera_fault(self, event):
        self.camera_down(parse_time(event.get("ts")))

    def camera_down(self, time_):
        if not self.camera_ok:
            return
        self.camera_ok = False
        log.warning("camera OFFLINE")
        self.device_down("Camera", time_)
        for zone in ZONES:
            self.close_incident(zone, time_, status="unknown_end")
            self.occupied[zone] = False
            self.count[zone] = 0
            self.mismatch[zone] = []

    # ---------- Messages from the ESP32 ----------
    def on_train(self, message):
        state = message.get("state")
        if state not in TRAIN_STATES:
            log.warning("ignored unknown train state: %s", state)
            return
        with self.lock:
            if self.esp32_seen is None or self.train_state == "unknown":
                log.info("ESP32 ONLINE")
                self.device_up("ESP32")
            self.esp32_seen = now()
            self.check_collision(state)
            self.change_train_state(state)
            if state != self.last_saved_train_state:     # save only real changes, not heartbeats
                self.last_saved_train_state = state
                row = {"time": self.esp32_seen, "state": state, **SOURCE}
                self.write(lambda: self.db.train_events.insert_one(row))
                log.info("SAVED train state: %s", state)

    def check_collision(self, state):
        """The train has just arrived. Was someone on the track, now or just before?"""
        if state != "at_platform":
            self.possible_collision = False              # the train has left
        elif state != self.last_saved_train_state:       # only at the moment it arrives
            left = self.last_track_end
            just_left = left is not None and (self.esp32_seen - left).total_seconds() <= COLLISION_SECONDS
            self.possible_collision = self.occupied["track"] or just_left
            if self.possible_collision:
                log.warning("POSSIBLE COLLISION: someone was on the track when the train arrived")

    def change_train_state(self, state):
        self.train_state = state
        self.decide()
        # The train is at the platform: people are boarding now, so the yellow zone incident ends here
        row = self.open_row["platform"]
        if state == "at_platform" and row:
            self.close_incident("platform", max(now(), row["start_time"]))
        # The train left, but someone is still in the yellow zone after boarding
        if state != "at_platform" and self.occupied["platform"] and self.open_row["platform"] is None:
            self.open_incident("platform", now(), max(self.count["platform"], 1), [], None)

    # ---------- Decision ----------
    def decide(self):
        platform = self.occupied["platform"]
        if self.possible_collision:                      # stays on until the train leaves
            rule, led, buzzer = 0, "red", "continuous"
        elif not self.camera_ok:
            rule, led, buzzer = 1, "yellow", "off"
        elif self.occupied["track"] and self.train_state != "at_platform":
            rule, led, buzzer = 2, "red", "continuous"
        elif platform and self.train_state == "arriving":
            rule, led, buzzer = 3, "red", "continuous"
        elif platform and self.train_state in ("approaching", "unknown"):
            rule, led, buzzer = 4, "yellow", "fast"
        elif platform and self.train_state == "none":
            rule, led, buzzer = 5, "off", "slow"
        elif self.train_state == "at_platform":
            rule, led, buzzer = 6, "green", "off"
        else:
            rule, led, buzzer = 7, "off", "off"

        command = {"led": led, "buzzer": buzzer}
        if command != self.last_cmd:
            log.info("COMMAND led=%s buzzer=%s (rule %s, train=%s, yellow zone=%s, track=%s)",
                     led, buzzer, rule, self.train_state, platform, self.occupied["track"])
            self.last_cmd = command
            self.send_command()

    def send_command(self):
        self.last_cmd_time = time.monotonic()
        self.publish(json.dumps(self.last_cmd))

    # ---------- Every second ----------
    def tick(self):
        with self.lock:
            time_ = now()
            if self.camera_ok and (time_ - self.camera_seen).total_seconds() > CAMERA_SILENT_S:
                self.camera_down(self.camera_seen)
            if self.train_state != "unknown" and (time_ - self.esp32_seen).total_seconds() > ESP32_SILENT_S:
                log.warning("ESP32 OFFLINE")
                self.device_down("ESP32", self.esp32_seen)
                self.change_train_state("unknown")
            # Not working since this program started
            if (time_ - self.started).total_seconds() > CAMERA_SILENT_S:
                if not self.camera_ok:
                    self.device_down("Camera", self.started)
                if self.train_state == "unknown":
                    self.device_down("ESP32", self.started)
            self.decide()
            if time.monotonic() - self.last_cmd_time >= RESEND_CMD_S:
                self.send_command()
            self.save_live_state(time_)

    def save_live_state(self, time_):
        """One row that is overwritten every second. The dashboard's live panel reads it."""
        live = {
            "updated_at": time_,
            "camera_ok": self.camera_ok,
            "camera_last_seen": self.camera_seen,
            "esp32_online": self.train_state != "unknown",
            "esp32_last_seen": self.esp32_seen,
            "train_state": self.train_state,
            "platform_occupied": self.occupied["platform"],
            "track_occupied": self.occupied["track"],
            "possible_collision": self.possible_collision,
            **{k: self.crowd.get(k) for k in ("a_count", "a_density", "a_level",
                                              "b_count", "b_density", "b_level", "advice")},
            "platform_count": self.count["platform"],
            "track_count": self.count["track"],
            **self.last_cmd,
        }
        self.write(lambda: self.db.live_state.update_one({"_id": "live"}, {"$set": live}, upsert=True))


def save_snapshot(topic, data):
    name = topic[len(TOPIC_SNAPSHOT):]
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.jpg", name):
        log.warning("ignored snapshot with a strange name: %s", name)
        return
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    (SNAPSHOT_DIR / name).write_bytes(data)
    log.info("SAVED photo %s", name)


def main():
    mongo = pymongo.MongoClient(MONGO_URI, tz_aware=True, serverSelectionTimeoutMS=3000)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="safelrt-vm")
    system = SafeLrt(mongo[DB_NAME], lambda text: client.publish(TOPIC_CMD, text, qos=1))
    system.prepare_database()

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code != 0:
            log.error("MQTT connection failed: %s", reason_code)
            return
        log.info("connected to MQTT, waiting for messages")
        client.subscribe([(TOPIC_CAMERA, 1), (TOPIC_TRAIN, 1), (TOPIC_SNAPSHOT + "#", 1)])

    def on_message(client, userdata, message):
        try:
            if message.topic.startswith(TOPIC_SNAPSHOT):
                save_snapshot(message.topic, message.payload)
                return
            data = json.loads(message.payload.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
            if message.topic == TOPIC_CAMERA:
                system.on_camera(data)
            elif message.topic == TOPIC_TRAIN:
                system.on_train(data)
        except (UnicodeDecodeError, ValueError) as error:
            log.warning("ignored a bad message on %s: %s", message.topic, error)
        except Exception:
            log.exception("problem with a message on %s", message.topic)

    client.on_connect = on_connect
    client.on_message = on_message
    client.on_disconnect = lambda *args: log.warning("MQTT disconnected")
    client.connect(MQTT_HOST, MQTT_PORT, 60)
    client.loop_start()

    try:
        while True:
            time.sleep(1)
            try:
                system.tick()
            except Exception:
                log.exception("problem in the timer")
    except KeyboardInterrupt:
        log.info("stopped")
    finally:
        client.loop_stop()
        client.disconnect()
        mongo.close()


if __name__ == "__main__":
    main()