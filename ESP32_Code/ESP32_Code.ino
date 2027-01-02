// SafeLRT - ESP32 code

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

#define THINGNAME "safelrt-esp32"  // name of this ESP32 in the MQTT broker

const int irPin1 = 4;   // far from the platform
const int irPin2 = 5;   // near the platform
const int irPin3 = 18;  // at platform, in front of the train 
const int irPin4 = 19;  // at platform, at the back of the train
const int irPin[4] = {irPin1, irPin2, irPin3, irPin4};  // to read the 4 sensors in a for loop

const int redPin = 33;
const int yellowPin = 25;
const int greenPin = 26;
const int buzzerPin = 27;

// WiFi configuration
const char* WIFI_SSID = "-";
const char* WIFI_PWD = "-";

// MQTT configuration
const char* MQTT_SERVER = "-";  // VM external IP
const int MQTT_PORT = 1883;
const char* TRAIN_TOPIC = "safelrt/STN01/train";
const char* CMD_TOPIC = "safelrt/STN01/cmd";

char buffer[128] = "";

WiFiClient espClient;
PubSubClient client(espClient);

// IR sensor readings
bool blocked[4];
bool lastReading[4];
unsigned long lastChange[4];

// Train position: none, approaching, arriving, at_platform
String trainState = "none";
String sentState = "";
unsigned long lastSeenTime = 0;  // last time the train is seen at the platform

// Command from the VM
String led = "off";
String buzzer = "off";
bool noCommand = true;
unsigned long lastCommandTime = 0;
unsigned long buzzerStart = 0;

unsigned long lastPublishTime = 0;
unsigned long lastWifiTry = 0;
unsigned long lastMqttTry = 0;

// Connect to WiFi
void setup_wifi() {
  Serial.print("\nConnecting to ");
  Serial.print(WIFI_SSID);

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PWD);

  // Blink the yellow LED while waiting, if cannot connect in 10s then try again in loop
  for (int i = 0; i < 20 && WiFi.status() != WL_CONNECTED; i++) {
    digitalWrite(yellowPin, i % 2 == 0 ? HIGH : LOW);
    delay(500);
    Serial.print(".");
  }
  lastWifiTry = millis();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nWiFi connected");
    Serial.print("IP address: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\nCannot connect to WiFi, will try again");
  }
}

// Connect or reconnect to MQTT broker
void reconnect() {
  Serial.print("Connecting to MQTT: ");

  if (client.connect(THINGNAME)) {
    Serial.println("Connected");
    client.subscribe(CMD_TOPIC, 1);
    sentState = "";  // so that the train position is sent again after reconnect
  } else {
    Serial.print("Failed, rc = ");
    Serial.print(client.state());
    Serial.println(". Try again in 5 seconds");
  }
  lastMqttTry = millis();
}

// Run when a command is received from the VM
void callback(char* topic, byte* payload, unsigned int length) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, length)) {
    Serial.println("Cannot read the command");
    return;
  }

  String newLed = doc["led"] | "off";
  String newBuzzer = doc["buzzer"] | "off";

  if (noCommand || newLed != led || newBuzzer != buzzer) {
    Serial.println("Command received: LED " + newLed + ", buzzer " + newBuzzer);
  }

  // Only restart the beep when the buzzer pattern is different
  if (noCommand || newBuzzer != buzzer) {
    buzzerStart = millis();
  }

  led = newLed;
  buzzer = newBuzzer;
  noCommand = false;
  lastCommandTime = millis();
}

void setup() {
  Serial.begin(115200);

  pinMode(redPin, OUTPUT);
  pinMode(yellowPin, OUTPUT);
  pinMode(greenPin, OUTPUT);
  pinMode(buzzerPin, OUTPUT);

  for (int i = 0; i < 4; i++) {
    pinMode(irPin[i], INPUT);
    blocked[i] = !digitalRead(irPin[i]);
    lastReading[i] = blocked[i];
  }

  setup_wifi();

  client.setServer(MQTT_SERVER, MQTT_PORT);
  client.setCallback(callback);
  client.setSocketTimeout(3);

  if (WiFi.status() == WL_CONNECTED) {
    reconnect();
  }
}

void loop() {
  // Check the WiFi and MQTT connection
  // Did not use while loop here because the sensors and LED still need to run when it is disconnected
  if (WiFi.status() != WL_CONNECTED) {
    if (millis() - lastWifiTry >= 10000) {
      Serial.println("WiFi disconnected, connecting again...");
      WiFi.disconnect();
      WiFi.begin(WIFI_SSID, WIFI_PWD);
      lastWifiTry = millis();
    }
  } else if (!client.connected()) {
    if (millis() - lastMqttTry >= 5000) {
      reconnect();
    }
  } else {
    client.loop();
  }

  // Read the IR sensors (the sensor gives LOW when it detects something)
  bool justBlocked[4] = {false, false, false, false};

  for (int i = 0; i < 4; i++) {
    bool reading = !digitalRead(irPin[i]);

    if (reading != lastReading[i]) {
      lastReading[i] = reading;
      lastChange[i] = millis();
    }

    // Only accept the reading after it is stable for 50ms
    if (reading != blocked[i] && millis() - lastChange[i] >= 50) {
      blocked[i] = reading;
      justBlocked[i] = reading;
      Serial.print("IR sensor ");
      Serial.print(i + 1);
      Serial.println(reading ? ": train detected" : ": clear");
    }
  }

  // Find the train position
  String oldState = trainState;

  if (blocked[2] || blocked[3]) {
    lastSeenTime = millis();
  }

  if (blocked[2] && blocked[3]) {
    trainState = "at_platform";  // both must be blocked, so the train has fully stopped
  } else if (trainState == "at_platform") {
    // Train has left when both sensors are clear for 2s
    if (millis() - lastSeenTime >= 2000) {
      if (blocked[1]) trainState = "arriving";
      else if (blocked[0]) trainState = "approaching";
      else trainState = "none";
    }
  } else if (justBlocked[1]) {
    trainState = "arriving";
  } else if (justBlocked[0]) {
    trainState = "approaching";
  }

  if (trainState != oldState) {
    Serial.println("Train position: " + trainState);
  }

  // Publish when the train position changes, or every 3s to let the VM know the ESP32 is still online
  if (client.connected() && (trainState != sentState || millis() - lastPublishTime >= 3000)) {
    sprintf(buffer, "{\"state\": \"%s\"}", trainState.c_str());
    if (!client.publish(TRAIN_TOPIC, buffer)) {
      Serial.println("MQTT publish failed!");
    }
    sentState = trainState;
    lastPublishTime = millis();
  }

  // Connection to the VM is considered lost if there is no command for 15s
  if (!noCommand && millis() - lastCommandTime >= 15000) {
    noCommand = true;
    Serial.println("No command from the VM for 15 seconds");
  }

  // Control the LEDs and buzzer
  if (noCommand) {
    // Blink the yellow LED
    digitalWrite(redPin, LOW);
    digitalWrite(yellowPin, millis() % 1000 < 500 ? HIGH : LOW);
    digitalWrite(greenPin, LOW);
    digitalWrite(buzzerPin, LOW);
  } else {
    digitalWrite(redPin, led == "red" ? HIGH : LOW);
    digitalWrite(yellowPin, led == "yellow" ? HIGH : LOW);
    digitalWrite(greenPin, led == "green" ? HIGH : LOW);

    unsigned long t = millis() - buzzerStart;
    if (buzzer == "continuous") {
      digitalWrite(buzzerPin, HIGH);
    } else if (buzzer == "fast") {
      digitalWrite(buzzerPin, t % 200 < 100 ? HIGH : LOW);  // 5 beeps in 1s
    } else if (buzzer == "slow") {
      digitalWrite(buzzerPin, t % 1000 < 200 ? HIGH : LOW);  // 1 beep in 1s
    } else {
      digitalWrite(buzzerPin, LOW);
    }
  }

  // Type a in Serial Monitor to test the LEDs and buzzer, s to check the status
  if (Serial.available()) {
    char key = Serial.read();

    if (key == 'a') {
      Serial.println("Testing red, yellow, green and buzzer");
      digitalWrite(buzzerPin, LOW);
      digitalWrite(yellowPin, LOW);
      digitalWrite(greenPin, LOW);
      digitalWrite(redPin, HIGH);
      delay(500);
      digitalWrite(redPin, LOW);
      digitalWrite(yellowPin, HIGH);
      delay(500);
      digitalWrite(yellowPin, LOW);
      digitalWrite(greenPin, HIGH);
      delay(500);
      digitalWrite(greenPin, LOW);
      digitalWrite(buzzerPin, HIGH);
      delay(300);
      digitalWrite(buzzerPin, LOW);
    } else if (key == 's') {
      for (int i = 0; i < 4; i++) {
        Serial.print("IR sensor ");
        Serial.print(i + 1);
        Serial.println(blocked[i] ? ": blocked" : ": clear");
      }
      Serial.println("Train position: " + trainState);
      Serial.println(WiFi.status() == WL_CONNECTED ? "WiFi: connected" : "WiFi: not connected");
      Serial.println(client.connected() ? "MQTT: connected" : "MQTT: not connected");
      if (noCommand) Serial.println("No command from the VM");
      else Serial.println("LED: " + led + ", buzzer: " + buzzer);
    }
  }
}