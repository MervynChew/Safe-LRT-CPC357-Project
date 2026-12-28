# SAFE-LRT Edge Vision Node

Edge AI component of **SAFE-LRT** (Smart Alert & Fall-detection Early-warning for LRT).
One camera stream is analysed once per frame by our fine-tuned YOLO11n detector with ByteTrack tracking. Two analytics modules share those detections:

| Analytic | What it does | Output |
|---|---|---|
| **Safety monitor** | Person past the yellow line (platform zone) or in the track | `zone_enter` with evidence snapshot, `zone_exit` with duration and highest number of people |
| **Crowd monitor** | Number of people and density (% packed) of zones A and B, crowd level | `crowd_status` every 2 s, guidance such as *"Direct passengers from A to B"*, spoken `crowd_announcement` |

## Architecture

```
Phone camera ─RTSP─▶ MediaMTX (media server) ─RTSP─▶ main.py
                                                      │
                                    StreamReader (newest frame only, auto-reconnect)
                                                      │
                                    Detector: YOLO11 + ByteTrack  ← ONE inference per frame
                                                      │ detections (class, box, conf, track ID)
                                    ┌─────────────────┴─────────────────┐
                              SafetyMonitor                        CrowdMonitor
                              (platform, track)                    (zones A, B)
                                    └─────────────────┬─────────────────┘
                                                 EventSink ──▶ events.jsonl + MQTT (→ GCP VM)
                                                 Speaker   ──▶ spoken announcements
```

## Folder structure

```
safe-lrt/
├── main.py                        # entry point (run / --setup)
├── Model/
│   └── v1.pt                      # our trained mouse detector
├── config/
│   ├── config.yaml                # cameras, model, MQTT, analytics, thresholds
│   └── zones.json                 # zone polygons (created by --setup)
├── safelrt/                       # application package
│   ├── __init__.py
│   ├── config.py                  # load + validate config, zones file I/O
│   ├── stream.py                  # StreamReader: RTSP reader thread
│   ├── detector.py                # Detector: YOLO11 + ByteTrack, Detection dataclass
│   ├── geometry.py                # Polygon: normalised zone geometry
│   ├── events.py                  # EventSink: JSON events to the log file and MQTT
│   ├── audio.py                   # Speaker: spoken announcements (text-to-speech)
│   ├── visualizer.py              # drawing helpers
│   ├── zone_setup.py              # interactive zone drawing tool
│   ├── pipeline.py                # CameraPipeline + main loop
│   └── analytics/
│       ├── __init__.py            # REGISTRY of analytics
│       ├── base.py                # Analytic abstract base class
│       ├── safety_monitor.py      # SafetyMonitor
│       └── crowd_monitor.py       # CrowdMonitor
├── tests/                         # pytest unit tests (no camera / model needed)
│   ├── conftest.py
│   ├── test_safety_monitor.py
│   ├── test_crowd_monitor.py
│   ├── test_zone_setup.py
│   ├── test_pipeline.py           # whole node with a fake camera: event format
│   ├── test_events.py             # log file and MQTT
│   └── test_config.py
├── deploy/
│   └── mediamtx_paths.yml         # camera path for the MediaMTX config
├── output/                        # runtime: events.jsonl, snapshots/ (git-ignored)
├── requirements.txt
├── requirements-dev.txt
├── .gitignore
└── README.md
```

## Setup

### 1. Install (Python 3.10+)
```bash
cd safe-lrt
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```
The detector is included: `Model/v1.pt`. It is YOLO11n, fine-tuned by us for 100 epochs on 1,764 training images of computer mice from the [Mouse dataset on Roboflow Universe](https://universe.roboflow.com/dddd-aitpc/mouse-sq6yb) (2,520 images in total, CC BY 4.0).

| On the 252 test images (269 mice, confidence 0.30) | Mice found | Wrong boxes |
|---|---|---|
| `yolo11n.pt` as downloaded (COCO) | 20.4% | 5 |
| **`Model/v1.pt` (ours)** | **90.7%** | 28 |

Validation: precision 0.94, recall 0.95, mAP50 0.97, mAP50-95 0.86.

### 2. Camera stream
1. Phone: **IP Webcam** at 720×480 with an FPS limit of 15. Start the server.
2. MediaMTX: paste `deploy/mediamtx_paths.yml` into the bottom of `mediamtx.yml` (with your phone's IP) and run `mediamtx`.
3. Check it in VLC: `rtsp://127.0.0.1:8554/cam1`.

### 3. Draw the zones (once per camera position)
```bash
python main.py --setup cam1
```
You'll be asked for the zones in order: **platform → track → A → B**.
- Left-click to add points, right-click to undo, **Enter** to save the zone, Esc to skip, `q` to quit. The keys are also buttons at the bottom of the window.
- `r` clears the points of the current zone. Pressed again with no points, it starts over from the first zone with an empty picture. Zones you don't redraw keep their old outline.
- **platform:** the floor from the yellow line to the platform edge.
- **track:** the whole trackway as seen in the picture, from the platform edge to the far side.
- **A / B:** the two crowd areas.

### 4. Run
```bash
python main.py                     # live view (press q to stop)
python main.py --headless          # no windows
python main.py --source cam1=0     # quick test with the laptop webcam
```
The side panel shows every zone on its own row: the number of people on the **platform** and in the **track** (red when someone is there), and the number of people and how packed **zones A and B** are. The white mark on a bar is `crowded_pct`.

If no new picture arrives for `stale_timeout_s` (3 s), the view turns dark grey and shows **No signal** with the time of the last picture, and who was last seen on the platform or track. It returns to live by itself when the camera is back.

### 5. Tests
```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Detection logic

**Shared detector**
- **One YOLO pass per frame** for the union of classes all analytics need (e.g. `person` + `mouse`). Each analytic filters by its own classes and confidence.
- **ByteTrack** gives every object a stable ID across frames. This is used for incident track IDs.
- **Class-agnostic NMS:** one physical object can never be counted twice as two classes.

**Safety monitor**
- **Platform:** the person's anchor point (feet = bottom-centre of the box) is inside the zone.
- **Track** (checked first, and it wins):
  - the anchor is inside the track zone, **or**
  - the **upper-body rule**: legs hidden by the platform edge give a short box (height/width < `max_aspect`) whose centre is in the track zone and whose bottom isn't clearly on the platform.
- **Debounce:** `enter_frames` consecutive frames → `zone_enter`, and `exit_frames` clear frames → `zone_exit` with duration. One missed frame never ends an incident.
- **Fail-safe:** when the pictures stop, `camera_fault` is sent once for the camera, and an alarm on the laptop is never silently cleared.

**Crowd monitor**
- Each object counts in **at most one zone**, by its centre point (top-down view).
- **Density (% packed)** = zone area covered by the boxes of the objects counted in it ÷ zone area. Overlapping boxes count once and parts outside the zone are ignored, so it stays within 0–100%. Boxes are slightly larger than the objects, so it is an estimate.
- A **rolling median** over `smoothing_frames` means one spurious or missed detection can't change the count or the density.
- **Levels** (from the density): `normal` < `busy_pct` ≤ `busy` < `crowded_pct` ≤ `crowded`.
- **Level hysteresis:** a new level must hold for `level_hold_frames` frames, and the density must fall `hysteresis_pct` below a threshold to leave a level, so it doesn't flap.
- **Guidance:** *"Direct passengers from A to B"*, or *"All zones crowded – hold passengers / deploy staff"*.
- **Announcement:** when one zone is crowded and another is not, the node says *"Please move to zone B. Do not all stay at zone A."* (or the reverse), and repeats it every `repeat_s` seconds while that lasts. Nothing is said when every zone is crowded. Edit the text under `crowd.announcement` in `config.yaml`. It uses the offline system voice: built in on Windows and macOS, `sudo apt install espeak` on Linux.

## Events

Every event is one JSON line in `output/events.jsonl`. The same line is sent by MQTT to `safelrt/STN01/camera` (QoS 1). The format is defined in section 5.3 of `SAFE-LRT_SPEC.md`.

| Event | When |
|---|---|
| `zone_enter` | The platform zone or the track becomes occupied |
| `zone_exit` | The last person has left it. `max_persons` = most people at the same time |
| `crowd_status` | Every 2 s while the camera works |
| `camera_fault` / `camera_restored` | The pictures stop / come back (sent once) |
| `crowd_announcement` | The voice announcement is played |

```json
{"event": "zone_enter", "ts": "2026-12-23T08:15:02.123+08:00", "zone": "platform", "persons": 1, "track_ids": [11], "snapshot": "20261223_081502_123456_cam1_platform.jpg"}
{"event": "zone_exit", "ts": "2026-12-23T08:15:20.456+08:00", "zone": "platform", "duration_s": 18.33, "max_persons": 3}
{"event": "crowd_status", "ts": "2026-12-23T08:15:04.000+08:00", "a_count": 3, "a_density": 82, "a_level": "crowded", "b_count": 1, "b_density": 18, "b_level": "normal", "total": 4, "platform_count": 1, "track_count": 0, "advice": "Direct passengers from A to B"}
{"event": "camera_fault", "ts": "2026-12-23T08:20:11.000+08:00"}
{"event": "crowd_announcement", "ts": "2026-12-23T08:16:30.000+08:00", "from": "A", "to": "B", "message": "Please move to zone B. Do not all stay at zone A."}
```

**MQTT** stays off until `mqtt.host` in `config.yaml` is the external IP of the VM. If the broker can't be reached, the program keeps running and writing the file. It reconnects by itself and then sends the waiting events.

**Snapshots** stay on the laptop in `output/snapshots/`. Events only contain the file name, or `null` if saving failed.

## Extending

- **Another analytic:** subclass `safelrt.analytics.base.Analytic`, register it in `safelrt/analytics/__init__.py`, and add a section with that key under the camera in `config.yaml`.
- **Another camera:** add an entry under `cameras:` with its own `safety` / `crowd` sections.

## Prototype notes

- **Both analytics use computer mice as passengers** (`classes: [mouse]`, `anchor: center`). Only mice are detected. Everything else in the picture is ignored.
- `model.display_names: {mouse: person}` makes the boxes and snapshots read **"person"**. The detector still looks for mice.
- For real deployment, set `classes: [person]`, safety `anchor: bottom`, platform `conf: 0.50`, track `conf: 0.35`, `upper_body_rule: true`, and remove `display_names`.
- Density depends on how large you draw the zones and how close the camera is. After moving the camera or redrawing zones, adjust `busy_pct` / `crowded_pct`. It assumes a top-down view; a side view with people standing behind each other needs a different measure.
- Mice are small: use a plain mat, good light, and fill the frame. If some are missed, lower crowd `conf` to 0.2.
