# VM Setup

The VM is the centre of the system. It runs the MQTT broker, the database and these 2 programs:

| File | What it does |
|---|---|
| `safelrt_vm.py` | Receives the data from the laptop and ESP32, decides the warning, sends the command to the ESP32 and saves everything |
| `safelrt-fastapi.py` | Reads the saved data and gives it to the website |

We use a Google Cloud VM with Ubuntu 26.04 LTS. All the commands below are run in the SSH window of the VM.

## 1. Install Mosquitto (MQTT broker)

```bash
sudo apt-get update
sudo apt-get install -y mosquitto mosquitto-clients
```

Open the configuration file:

```bash
sudo nano /etc/mosquitto/mosquitto.conf
```

Add these 2 lines so that the laptop and ESP32 can connect from outside:

```
listener 1883 0.0.0.0
allow_anonymous true
```

Then restart it:

```bash
sudo systemctl enable mosquitto
sudo systemctl restart mosquitto
```

## 2. Install MongoDB

```bash
sudo apt-get install -y gnupg curl
curl -fsSL https://pgp.mongodb.com/server-9.asc | sudo gpg --yes -o /usr/share/keyrings/mongodb-server-9.gpg --dearmor
echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-9.gpg ] https://repo.mongodb.org/apt/ubuntu resolute/mongodb-org/9.0 multiverse" | sudo tee /etc/apt/sources.list.d/mongodb-org-9.0.list
sudo apt-get update
sudo apt-get install -y mongodb-org
sudo systemctl enable mongod
sudo systemctl start mongod
```

## 3. Install the Python packages

```bash
sudo apt install -y python3-paho-mqtt python3-pymongo python3-fastapi python3-uvicorn
```

## 4. Open the ports

In Google Cloud, go to **VPC Network > Firewall** and create 2 ingress rules:

| Port | Used for |
|---|---|
| TCP 1883 | MQTT messages from the laptop and ESP32 |
| TCP 8000 | The website to get the data from FastAPI |

MongoDB does not need any rule, since both programs are on the same VM as the database.

## 5. Run the programs

Upload `safelrt_vm.py` and `safelrt-fastapi.py` to the VM by using the **Upload file** button in the SSH window.

Open 2 SSH windows, because each program needs its own window.

Window 1:
```bash
python3 safelrt_vm.py
```

Window 2:
```bash
python3 safelrt-fastapi.py
```

The first time you run `safelrt-fastapi.py`, it will ask you to set a password for the staff page. The user name is `admin`. Only the hash of the password is saved on the VM. To change the password later, delete the file and run the program again:

```bash
rm ~/.safelrt_admin
```

## 6. Stop the programs

Press **Ctrl + C** in each window.

If you see `address already in use` when starting FastAPI, the old one is still running. Stop it first and run it again:

```bash
pkill -f safelrt-fastapi.py
```

## Where the data is saved

- **Database:** `safelrt` in MongoDB
- **Incident photos:** `~/safelrt/snapshots`
- **Log of the program:** `safelrt_vm.log`

