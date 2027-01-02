# SafeLRT

SafeLRT is an IoT-based LRT platform safety system. It uses a camera to detect the people on the platform and IR sensors to detect the train. Both data are combined to decide whether the situation is dangerous and the system will then give the suitable warning by using LEDs and a buzzer.

This project is developed for CPC357 IoT Architecture and Smart Applications, Universiti Sains Malaysia.

## Why we build this

There are still cases of passengers falling onto the LRT track in Malaysia. A yellow line on the floor only works when the passengers notice it and it gets harder during peak hours when the platform is crowded.

SafeLRT gives the warning earlier, which is when a person steps into the yellow zone and not only after the person falls onto the track. This project supports **SDG 11: Sustainable Cities and Communities**, specifically **Target 11.2**, which is about safe and accessible public transport for everyone.

## What it can do

- **Platform safety warning** - detects people in the yellow zone or on the track. The warning becomes stronger when the train is coming closer.
- **Crowd distribution** - calculates how full Zone A and Zone B are. When one zone is crowded while the other is not, a voice announcement is played to ask the passengers to move.
- **Website for passengers** - shows the current crowd level and the usual crowd level of each zone, no login needed.
- **Website for station staff** - shows the live status, alerts, incident photos, daily report, safety trends, and the forecast of the crowd and risk.
- **Offline detection** - the system knows when the camera or ESP32 is disconnected and records the downtime.

## How it works

```
Phone camera ──> Laptop ───┐
                           ├──> MQTT broker <──> Python script ──> MongoDB + photos
IR sensors ────> ESP32 <───┘                                            │
                   │                                                    v
             LEDs + buzzer                       Flutter website <── FastAPI
```

1. The phone camera sends the live video to the laptop. The laptop detects the people and checks which zone they are in.
2. The IR sensors tell the ESP32 where the train is.
3. The laptop and ESP32 send their data to the VM through MQTT.
4. The Python script on the VM combines both data, decides the warning and sends the command back to the ESP32 to control the LEDs and buzzer.
5. The data and photos are saved on the VM and the website gets them through FastAPI.

This is a prototype of 1 station. Computer mice are used to represent the passengers on the model platform.

## Folder structure

| Folder / File | What is inside |
|---|---|
| `main.py`, `safelrt/` | Camera program that runs on the laptop |
| `config/` | Camera settings and the zones drawn |
| `Model/` | The trained YOLO11n model |
| `deploy/` | Camera path for MediaMTX |
| `ESP32_Code/` | Arduino code for the ESP32 |
| `VM_Script/` | Python programs that run on the VM |
| `safelrt_dashboard/` | Flutter website |

## What you need

**Hardware**
- DOIT ESP32 DEVKIT V1 and a USB cable
- 4 IR sensors (HW-201)
- Red, yellow and green LEDs with resistors
- Active buzzer
- Breadboard and jumper wires
- Android phone for the camera
- Laptop

**Software**

| Part | Main dependencies |
|---|---|
| Camera | Python 3.10 or above, Ultralytics YOLO, OpenCV, Paho MQTT, MediaMTX, IP Webcam app |
| ESP32 | Arduino IDE, PubSubClient, ArduinoJson |
| VM | Ubuntu on Google Cloud, Mosquitto, MongoDB, PyMongo, Paho MQTT, FastAPI, Uvicorn |
| Website | Flutter, http, fl_chart, material_ui |

## Setup

Please follow this order, because the other parts need the VM to be running first.

1. [Set up the VM](VM_Script/README.md)
2. [Set up the camera](safelrt/README.md)
3. [Set up the ESP32](ESP32_Code/README.md)
4. [Set up the website](safelrt_dashboard/README.md)

The external IP of the VM needs to be filled in at 3 places:

| File | What to change |
|---|---|
| `config/config.yaml` | `host` under `mqtt` |
| `ESP32_Code/ESP32_Code.ino` | `MQTT_SERVER` |
| `safelrt_dashboard/lib/fastapi_service.dart` | `serverUrl` |

The external IP may change after the VM is stopped and started again. If nothing is connected, check this first.
