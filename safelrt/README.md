# Camera Setup

This program runs on the laptop. It reads the live video from the phone, detects the people, and checks whether they are in the yellow zone, on the track, in Zone A or in Zone B. The results are sent to the VM through MQTT.

All the commands below are run in the **main folder** of the project, not in this folder.

## 1. Install the packages

Python 3.10 or above is needed.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

For macOS or Linux, use `source .venv/bin/activate` for the second line.

## 2. Connect the phone camera

1. Connect the phone and laptop to the same WiFi.
2. Install the **IP Webcam** app on the phone. Set the video to 720x480 with 15 FPS, then start the server. The app will show an IP address.
3. Download [MediaMTX](https://github.com/bluenviron/mediamtx/releases) on the laptop.
4. Open `deploy/mediamtx_paths.yml`, change the IP address to the one shown on your phone, and paste the content over the `paths:` section at the bottom of `mediamtx.yml`.
5. Run MediaMTX and leave it open.

To check the video, open `rtsp://127.0.0.1:8554/cam1` in VLC.

## 3. Draw the zones

Place the phone above the platform first. The zones need to be drawn again whenever the phone is moved.

```bash
python main.py --setup cam1
```

It will ask for 4 zones, one by one:

| Zone | What to draw |
|---|---|
| `platform` | The yellow zone, from the yellow line to the edge of the platform |
| `track` | The whole track |
| `A` and `B` | The 2 waiting areas |

Left click to add a point, right click to undo, **Enter** to save the zone, **R** to clear, **Esc** to skip and **Q** to quit.

## 4. Fill in the VM IP

Open `config/config.yaml` and change the `host` under `mqtt` to the external IP of your VM. Nothing will be sent to the VM until this is changed.

## 5. Run

```bash
python main.py
```

Press **Q** in the video window to stop.

To try it without the phone, use the laptop webcam:

```bash
python main.py --source cam1=0
```

## Settings you may want to change

All of them are in `config/config.yaml`.

| Setting | Meaning | Value now |
|---|---|---|
| `conf` | How sure the model needs to be before a detection is counted | 0.30 |
| `busy_pct` | The zone is busy when it is this full | 40% |
| `crowded_pct` | The zone is crowded when it is this full | 70% |
| `repeat_s` | How often the voice announcement is repeated | 15 s |
| `message` | What the voice announcement says | |

If some people are not detected, try better lighting or lower the `conf` a bit.

## About the model

`Model/v1.pt` is a YOLO11n model that we trained for 100 epochs to detect computer mice, since they are used as the passengers in our prototype. ByteTrack is used to give each of them an ID, so that the same person is not counted as a new one in every frame.

| Tested on 252 images | Mice found |
|---|---|
| Original YOLO11n | 20.4% |
| Our model | 90.7% |

The images are from the [Mouse dataset](https://universe.roboflow.com/dddd-aitpc/mouse-sq6yb) on Roboflow Universe (CC BY 4.0).

## Where the results go

- **Crowd level** is sent to the VM every 2 seconds.
- **Incidents** are sent immediately, together with a photo.
- A copy is also kept on the laptop in the `output` folder.
