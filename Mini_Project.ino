#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <Wire.h>
#include "MAX30105.h"
#include "heartRate.h"
#include <OneWire.h>
#include <DallasTemperature.h>

// ---- WiFi ----
const char* ssid     = "OPPO F23 5G";
const char* password = "shukiro006";

// ---- Server ----
const char* serverName = "http://10.51.157.93:5000/upload";

// ---- MAX30102 ----
MAX30105 particleSensor;

const byte RATE_SIZE = 8;
byte  rates[RATE_SIZE];
byte  rateSpot    = 0;
long  lastBeat    = 0;
float beatsPerMinute = 0;
int   beatAvg     = 0;
int   validCount  = 0;    // ✅ Track how many valid beats are stored

// ---- DS18B20 ----
#define ONE_WIRE_BUS D4
OneWire oneWire(ONE_WIRE_BUS);
DallasTemperature sensors(&oneWire);

// ---- Timers ----
unsigned long lastHeartSend = 0;
unsigned long lastTempSend  = 0;
unsigned long lastTempRead  = 0;
unsigned long lastIRCheck   = 0;   // ✅ For IR watchdog

// ---- Temperature ----
float temperature = 0;

// ---- IR Watchdog ----
long  lastValidIR    = 0;          // ✅ Last non-zero IR value
bool  sensorHealthy  = true;       // ✅ Sensor state flag

// ---- Forward Declarations ----
void sendHeartRate(int heartRate);
void sendTemperature(float temp);
bool restartSensor();

// ====================
//        SETUP
// ====================
void setup()
{
  Serial.begin(115200);
  Wire.begin(D2, D1);

  // WiFi
  WiFi.begin(ssid, password);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED)
  {
    delay(1000);
    Serial.print(".");
  }
  Serial.println("\n✅ WiFi Connected");
  Serial.print("IP: ");
  Serial.println(WiFi.localIP());

  // MAX30102
  if (!particleSensor.begin(Wire))
  {
    Serial.println("❌ MAX30102 not found. Check wiring.");
    while (1);
  }

  particleSensor.setup(60, 4, 2, 100, 411, 16384);
  particleSensor.setPulseAmplitudeRed(0x3F);
  particleSensor.setPulseAmplitudeIR(0x3F);

  // DS18B20
  sensors.begin();
  sensors.setResolution(12);

  Serial.println("✅ System Ready");
}

// ====================
//    RESTART SENSOR
// ====================
bool restartSensor()
{
  Serial.println("🔄 Restarting MAX30102...");

  particleSensor.shutDown();
  delay(500);
  particleSensor.wakeUp();
  delay(500);

  if (!particleSensor.begin(Wire))
  {
    Serial.println("❌ MAX30102 restart failed");
    return false;
  }

  particleSensor.setup(60, 4, 2, 100, 411, 16384);
  particleSensor.setPulseAmplitudeRed(0x3F);
  particleSensor.setPulseAmplitudeIR(0x3F);

  // Reset HR tracking
  beatAvg        = 0;
  beatsPerMinute = 0;
  validCount     = 0;
  rateSpot       = 0;
  memset(rates, 0, sizeof(rates));

  Serial.println("✅ MAX30102 restarted successfully");
  return true;
}

// ====================
//        LOOP
// ====================
void loop()
{
  long irValue = particleSensor.getIR();

  // ============================
  //     IR WATCHDOG
  // ============================

  // ✅ If IR is non-zero, update last valid time
  if (irValue > 0)
    lastValidIR = millis();

  // ✅ If IR has been 0 for more than 10 seconds — restart sensor
  if (millis() - lastValidIR > 10000 && lastValidIR != 0)
  {
    Serial.println("⚠️ IR stuck at 0 — sensor hung, restarting...");
    sensorHealthy = restartSensor();
    lastValidIR   = millis(); // reset watchdog timer
    return;                   // skip rest of loop this cycle
  }

  // ============================
  //       HEART RATE
  // ============================
  if (irValue < 20000)
  {
    // No finger — reset
    if (beatAvg != 0 || beatsPerMinute != 0)
    {
      Serial.println("👆 No finger — resetting HR");
      beatAvg        = 0;
      beatsPerMinute = 0;
      validCount     = 0;
      rateSpot       = 0;
      memset(rates, 0, sizeof(rates));
    }
  }
  else
  {
    // Finger detected
    if (checkForBeat(irValue))
    {
      long delta     = millis() - lastBeat;
      lastBeat       = millis();
      beatsPerMinute = 60 / (delta / 1000.0);

      if (beatsPerMinute > 40 && beatsPerMinute < 180)
      {
        rates[rateSpot++] = (byte)beatsPerMinute;
        rateSpot %= RATE_SIZE;

        // ✅ Track how many valid values are actually in the buffer
        if (validCount < RATE_SIZE)
          validCount++;

        // ✅ Only average over VALID slots, not the whole buffer
        int sum = 0;
        for (byte i = 0; i < validCount; i++)
        {
          // Read backwards from rateSpot to get most recent values
          int idx = ((int)rateSpot - 1 - i + RATE_SIZE) % RATE_SIZE;
          sum += rates[idx];
        }
        beatAvg = sum / validCount;
      }
    }

    // Send HR every 5 seconds only if buffer has at least 3 valid beats
    if (millis() - lastHeartSend > 5000 && validCount >= 3 && beatAvg > 0)
    {
      sendHeartRate(beatAvg);
      lastHeartSend = millis();
    }
  }

  // ============================
  //       TEMPERATURE
  // ============================
  if (millis() - lastTempRead > 1000)
  {
    sensors.requestTemperatures();
    float newTemp = sensors.getTempCByIndex(0);

    if (newTemp != DEVICE_DISCONNECTED_C && newTemp > 20 && newTemp < 50)
      temperature = newTemp;

    lastTempRead = millis();
  }

  // Send temp every 5 seconds independently
  if (millis() - lastTempSend > 5000 && temperature > 0)
  {
    sendTemperature(temperature);
    lastTempSend = millis();
  }

  // ============================
  //      SERIAL MONITOR
  // ============================
  Serial.print("IR=");
  Serial.print(irValue);

  if (irValue < 20000)
    Serial.print("  | No finger");
  else
  {
    Serial.print("  | BPM=");
    Serial.print(beatsPerMinute, 1);
    Serial.print("  Avg BPM=");
    Serial.print(beatAvg);
    Serial.print("  ValidBeats=");
    Serial.print(validCount);
  }

  Serial.print("  | Temp=");
  Serial.print(temperature, 2);
  Serial.println(" C");

  delay(10);
}

// ====================
//   SEND HEART RATE
// ====================
void sendHeartRate(int heartRate)
{
  if (WiFi.status() != WL_CONNECTED)
  {
    Serial.println("⚠️ WiFi disconnected. Reconnecting...");
    WiFi.begin(ssid, password);
    return;
  }

  WiFiClient client;
  HTTPClient http;

  http.begin(client, serverName);
  http.addHeader("Content-Type", "application/json");

  String json = "{\"heartRate\":";
  json += heartRate;
  json += "}";

  int response = http.POST(json);

  Serial.print("❤️  HR Sent: ");
  Serial.print(json);
  Serial.print("  | Response: ");
  Serial.println(response);

  if (response < 0)
  {
    Serial.print("HTTP Error: ");
    Serial.println(http.errorToString(response));
  }

  http.end();
}

// ====================
//   SEND TEMPERATURE
// ====================
void sendTemperature(float temp)
{
  if (WiFi.status() != WL_CONNECTED)
  {
    Serial.println("⚠️ WiFi disconnected. Reconnecting...");
    WiFi.begin(ssid, password);
    return;
  }

  WiFiClient client;
  HTTPClient http;

  http.begin(client, serverName);
  http.addHeader("Content-Type", "application/json");

  String json = "{\"temperature\":";
  json += String(temp, 2);
  json += "}";

  int response = http.POST(json);

  Serial.print("🌡️  Temp Sent: ");
  Serial.print(json);
  Serial.print("  | Response: ");
  Serial.println(response);

  if (response < 0)
  {
    Serial.print("HTTP Error: ");
    Serial.println(http.errorToString(response));
  }

  http.end();
}