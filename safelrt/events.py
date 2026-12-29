"""Event output. Every event goes through EventSink.publish(): log file + MQTT."""

import json
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger("safelrt.events")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def make_event(kind: str, **fields) -> dict:
    """Every event has a name and a time stamp (SAFE-LRT_SPEC.md, section 5.3)."""
    return {"event": kind, "ts": now_iso(), **fields}


class EventSink:
    """Writes each event as one JSON line to the console and the log file, and sends the same
    line to the MQTT broker.

    The log file always gets every event. MQTT is optional: without a broker address it is
    off, and while the broker cannot be reached the program keeps running. paho reconnects by
    itself and then sends the events that were waiting.
    """

    def __init__(self, log_path: Path, mqtt_cfg: dict = None):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        cfg = mqtt_cfg or {}
        self.topic = cfg.get("topic_events", "safelrt/STN01/camera")
        self.photo_topic = self.topic.rsplit("/", 1)[0] + "/snapshot/"     # + file name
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

    def publish_photo(self, name: str, jpg: bytes) -> None:
        """Sends the picture of an incident to the VM. The dashboard shows it."""
        if self._mqtt is not None:
            self._mqtt.publish(self.photo_topic + name, jpg, qos=self.qos)

    def close(self) -> None:
        if self._mqtt is not None:
            self._mqtt.disconnect()
            self._mqtt.loop_stop()


def _connect(host: str, port: int, client_id: str):
    """MQTT client that connects, and reconnects, in its own thread."""
    import paho.mqtt.client as mqtt   # imported here: not needed while MQTT is off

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