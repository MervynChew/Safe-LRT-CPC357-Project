# ESP32 Setup

The ESP32 reads the 4 IR sensors to know where the train is and sends it to the VM. It also receives the command from the VM to control the LEDs and buzzer.

The pin numbers are at the top of `ESP32_Code.ino`. The wiring is explained in the project report.

## 1. Prepare the Arduino IDE

1. Install [Arduino IDE](https://www.arduino.cc/en/software).
2. Go to **File > Preferences** and paste this link into **Additional boards manager URLs**:
   ```
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   ```
3. Open **Boards Manager**, search for `esp32` and install the one by **Espressif Systems**.
4. Open **Library Manager** and install these 2 libraries:

| Library | Version we used |
|---|---|
| PubSubClient by Nick O'Leary | 2.8 |
| ArduinoJson by Benoit Blanchon | 7.4.3 |

## 2. Fill in your details

Open `ESP32_Code.ino` and change these 3 lines:

```cpp
const char* WIFI_SSID = "-";
const char* WIFI_PWD = "-";
const char* MQTT_SERVER = "-";  // VM external IP
```

The ESP32 only supports **2.4 GHz** WiFi. Thus, if use a phone hotspot, make sure it is not set to 5 GHz.

## 3. Upload

1. Connect the ESP32 to the laptop with the USB cable.
2. Choose the board **DOIT ESP32 DEVKIT V1** and the correct port.
3. Click **Upload**.

If the port is not shown, install the USB driver of your board (CP210x or CH340).

## 4. Check whether it works

Open the **Serial Monitor** and set it to **115200** baud. Type one of these keys and press Enter:

| Key | What it does |
|---|---|
| `a` | Turns on the red, yellow and green LEDs one by one, then the buzzer |
| `s` | Shows the sensors, train position, WiFi, MQTT and the current command |

Then put the train in front of each IR sensor. If it is not detected, turn the blue screw on the sensor slowly until it is.

## What the LEDs and buzzer mean

| LED | Buzzer | Situation |
|---|---|---|
| Red | Continuous | There is a person on the track, or in the yellow zone when the train is arriving |
| Yellow | Fast | There is a person in the yellow zone when the train is approaching |
| Off | Slow | There is a person in the yellow zone but no train |
| Yellow | Off | The camera is offline |
| Green | Off | The train is at the platform |
| Yellow blinking | Off | The ESP32 did not receive any command from the VM for 15 seconds |

The yellow LED also blinks when the ESP32 is just turned on. It stops after the first command is received from the VM.
