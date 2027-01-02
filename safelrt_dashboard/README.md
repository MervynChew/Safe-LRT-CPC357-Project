# Website Setup

This is the SafeLRT website that built with Flutter. It has a page for the passengers and a page for the station staff. All the data comes from FastAPI on the VM, so make sure the VM is running first.

## 1. Install Flutter

Follow the [Flutter installation guide](https://docs.flutter.dev/get-started/install), then check it with:

```bash
flutter doctor
```

Only Flutter and Chrome need to be OK. Android Studio and Visual Studio are not needed for this website.


## 2. Fill in the VM IP

Open `lib/fastapi_service.dart` and change `serverUrl` to the external IP of your VM:

```dart
const String serverUrl = 'http://YOUR_VM_IP:8000';
```

Keep the `http://` and `:8000`.

## 3. Run

Run these commands in the `safelrt_dashboard` folder:

```bash
flutter pub get
flutter run -d chrome --web-port=8080
```

The port must be **8080**, because FastAPI only accepts the website from this port. If you use Microsoft Edge, change `chrome` to `edge`.

Press `R` in the terminal to restart the website after changing the code, and `q` to stop.

## What is on the website

**Passenger page** (no login)
- How crowded Zone A and Zone B are now, and which zone is better to wait in
- How crowded each zone usually is during the day

**Staff page** (login needed)
- **Live status** - camera, ESP32, train position, people in danger, LED and buzzer
- **Forecast** - expected crowd and incident risk for the next hour
- **Daily report** - summary, crowd graph, incidents with photos, and device downtime
- **Safety trends** - key findings and the hours when incidents usually happen
- **Alerts** - a pop-up when there is a person on the track, and a full red screen for a possible collision

Click **Staff login** to go to the staff page. The username is `admin`, and the password is the one you set when running `safelrt-fastapi.py` for the first time.

## Note

The usual crowd graph, forecast and safety trends use the data from the previous days. For a new setup, they will be empty until the system has collected enough data.
