"""Event output: log file and MQTT (with a fake client, no broker needed)."""

import json

from safelrt import events
from safelrt.events import EventSink, make_event


class FakeClient:
    def __init__(self):
        self.sent, self.closed = [], False

    def publish(self, topic, payload, qos):
        self.sent.append((topic, payload, qos))

    def disconnect(self):
        self.closed = True

    def loop_stop(self):
        pass


def test_mqtt_is_off_without_a_broker_address(tmp_path, monkeypatch):
    monkeypatch.setattr(events, "_connect", lambda *a: (_ for _ in ()).throw(AssertionError("must not connect")))
    for i, cfg in enumerate((None, {}, {"host": ""}, {"host": "TODO_VM_EXTERNAL_IP"})):
        sink = EventSink(tmp_path / f"{i}.jsonl", cfg)
        sink.publish(make_event("camera_fault"))
        sink.close()
        assert json.loads((tmp_path / f"{i}.jsonl").read_text())["event"] == "camera_fault"


def test_file_and_mqtt_get_the_same_line(tmp_path, monkeypatch):
    client, args = FakeClient(), []
    monkeypatch.setattr(events, "_connect", lambda *a: args.append(a) or client)
    sink = EventSink(tmp_path / "e.jsonl", {"host": "10.0.0.5", "port": 1883, "client_id": "safelrt-edge",
                                            "topic_events": "safelrt/STN01/camera", "qos": 1})
    sink.publish(make_event("zone_exit", zone="track", duration_s=1.5, max_persons=2))
    sink.close()
    assert args == [("10.0.0.5", 1883, "safelrt-edge")]
    assert client.sent == [("safelrt/STN01/camera", (tmp_path / "e.jsonl").read_text().rstrip("\n"), 1)]
    assert client.closed
