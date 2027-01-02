# Save the events into a file and send them to the VM through MQTT

import json
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger("safelrt.events")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


# Every event has a name and time
def make_event(kind: str, **fields) -> dict:
    return {"event": kind, "ts": now_iso(), **fields}


# The file always has all the events
# If MQTT is disconnected, the events will be sent after it is connected again
class EventSink:
    def __init__(self, log_path: Path, mqtt_cfg: dict = None):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        cfg = mqtt_cfg or {}
        self.topic = cfg.get("topic_events", "safelrt/STN01/camera")
        self.photo_topic = self.topic.rsplit("/", 1)[0] + "/snapshot/"  # the file name is added behind
        self.qos = int(cfg.get("qos", 1))
        host = str(cfg.get("host") or "")
        if host and not host.startswith("TODO"):
            self._mqtt = _connect(host, int(cfg.get("port", 1883)), cfg.get("client_id", "safelrt-edge"))
        else:
            self._mqtt = None
            log.info("MQTT is off (no mqtt.host in config.yaml): events are only written to %s", self.log_path)

    def publish(self, event: dict) -> None:
        line = json.dumps(event, ensure_ascii=False)
        log.info(line)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        if self._mqtt is not None:
            self._mqtt.publish(self.topic, line, qos=self.qos)

    # Send the incident photo to the VM
    def publish_photo(self, name: str, jpg: bytes) -> None:
        if self._mqtt is not None:
            self._mqtt.publish(self.photo_topic + name, jpg, qos=self.qos)

    def close(self) -> None:
        if self._mqtt is not None:
            self._mqtt.disconnect()
            self._mqtt.loop_stop()


# It will connect again by itself when the connection is lost
def _connect(host: str, port: int, client_id: str):
    import paho.mqtt.client as mqtt  # only needed when MQTT is used

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.warning("MQTT broker %s:%d refused the connection: %s", host, port, reason_code)
        else:
            log.info("MQTT connected to %s:%d", host, port)

    def on_disconnect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.warning("MQTT connection lost (%s) - reconnecting", reason_code)

    def on_connect_fail(client, userdata):
        log.warning("MQTT broker %s:%d not reachable - retrying", host, port)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    client.on_connect, client.on_disconnect, client.on_connect_fail = on_connect, on_disconnect, on_connect_fail
    client.reconnect_delay_set(1, 30)
    client.connect_async(host, port)
    client.loop_start()
    return client