// WatchRTM buzzer alarm: rings a buzzer when ExternalAlarmRTC detects a heart-rate drop.
//
// Runs on any Arduino board that has tone(). Set buzzerPin below to the pin the buzzer is
// wired to; a passive (piezo) buzzer is expected. The PC reaches the board in one of two ways:
//
// - Bluetooth LE (alarm_target "board_ble"): the board advertises the alarm service below.
//   The PC (watchrtm.alarm_ble) connects and writes the alarm's 16-byte UUID to the alarm
//   characteristic with a write request; the write response is the acknowledgement.
//   ESP32 boards with Bluetooth LE (ESP32, ESP32-S3, ESP32-C3, ...) use the ESP32 core's BLE
//   library. The Arduino boards listed under "Bluetooth LE backend" use the ArduinoBLE
//   library (install it from the Library Manager). Other boards build without Bluetooth.
// - Serial (alarm_target "serial"): the PC sends "ALARM <uuid>\n" on the board's Serial port
//   and waits for "OK <uuid>\r\n". Every board supports this.
//
// Tested on the SKHK.DGKproto3 main board (ESP32-S3-WROOM-1, buzzer BZ1 on IO14) with
// Arduino IDE board "ESP32S3 Dev Module", USB Mode "Hardware CDC and JTAG" and
// USB CDC On Boot "Enabled". Without CDC On Boot, Serial is UART0, which that board does not
// wire to its USB connector. If the sketch is too big for an ESP32, pick a partition scheme
// with a larger app, such as "Huge APP (3MB No OTA/1MB SPIFFS)".
#include <Arduino.h>
#include <stdio.h>
#include <string.h>

// ---- Settings for your board ----

// Pin the buzzer is wired to. SKHK.DGKproto3 main board: IO14 -> BZ1.
const uint8_t buzzerPin = 14;

// Baud rate of Serial. Must match output.serial_baud on the PC (9600 by default).
// Native USB ports (such as the ESP32-S3's) ignore it.
const unsigned long serialBaud = 9600;

// How the alarm sounds: beepFrequency on for beepOn ms, off for beepOff ms, for ringDuration ms.
// BZ1 on the main board (3.00 Vp-p square wave, 10 cm, read from its datasheet plot) is
// loudest near 6.9 kHz (about 87 dB) and next near 4.8 kHz (about 82 dB); 6.9 kHz sounded too
// harsh in testing. For another buzzer, a frequency near its resonant frequency is loudest.
// tone() drives a 50% square wave.
const unsigned int beepFrequency = 4800;  // Hz
const unsigned long beepOn = 150;         // ms
const unsigned long beepOff = 150;        // ms
const unsigned long ringDuration = 3000;  // ms

// ---- Bluetooth LE backend ----

#if defined(ARDUINO_ARCH_ESP32)
#include "sdkconfig.h"
#if defined(CONFIG_BLUEDROID_ENABLED) || defined(CONFIG_NIMBLE_ENABLED)
#define ALARM_BLE_ESP32
#endif
#elif defined(ARDUINO_ARDUINO_NANO33BLE) || defined(ARDUINO_SAMD_NANO_33_IOT) ||      \
    defined(ARDUINO_SAMD_MKRWIFI1010) || defined(ARDUINO_AVR_UNO_WIFI_REV2) ||        \
    defined(ARDUINO_UNOR4_WIFI) || defined(ARDUINO_NANO_RP2040_CONNECT)
#if __has_include(<ArduinoBLE.h>)
#define ALARM_BLE_ARDUINOBLE
#else
#warning "Install the ArduinoBLE library for Bluetooth LE; this build uses serial only"
#endif
#endif

#if defined(ALARM_BLE_ESP32)
#include <BLEDevice.h>
#include <BLEServer.h>
#elif defined(ALARM_BLE_ARDUINOBLE)
#include <ArduinoBLE.h>
#endif

// Must match watchrtm/alarm_ble.py.
const char *bleName = "WatchRTM Alarm";
const char *alarmServiceUuid = "f2239bea-6ff4-4056-9f1e-09713e2e782b";
const char *alarmCharacteristicUuid = "f2239beb-6ff4-4056-9f1e-09713e2e782b";

char line[43];  // "ALARM " plus a 36-byte UUID and NUL.
char lastId[37] = "";
uint8_t length = 0;
bool overflow = false;
bool ringing = false;
bool sounding = false;
unsigned long started = 0;
unsigned long lastToggle = 0;

bool validId(const char *id) {
  for (uint8_t i = 0; i < 36; ++i) {
    char c = id[i];
    if (i == 8 || i == 13 || i == 18 || i == 23) {
      if (c != '-') return false;
    } else if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
      return false;
    }
  }
  return true;
}

void startRinging() {
  started = millis();
  lastToggle = started;
  ringing = true;
  sounding = true;
  tone(buzzerPin, beepFrequency);
}

// The PC may resend an alarm it has not seen acknowledged; ring once per alarm id.
void requestAlarm(const char *id) {
  if (strcmp(id, lastId) == 0) return;
  strcpy(lastId, id);
  startRinging();
}

// An alarm id written over Bluetooth LE: the UUID's 16 bytes.
void requestAlarmBytes(const uint8_t *raw) {
  char id[37];
  snprintf(id, sizeof(id),
           "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
           raw[0], raw[1], raw[2], raw[3], raw[4], raw[5], raw[6], raw[7],
           raw[8], raw[9], raw[10], raw[11], raw[12], raw[13], raw[14], raw[15]);
  requestAlarm(id);
}

void handleLine() {
  if (overflow || length != 42) return;
  line[length] = '\0';
  if (strncmp(line, "ALARM ", 6) != 0 || !validId(line + 6)) return;
  const char *id = line + 6;
  requestAlarm(id);
  Serial.print("OK ");
  Serial.println(id);
}

#if defined(ALARM_BLE_ESP32)
// The ESP32 BLE library calls back from its own task: hand the id to loop().
portMUX_TYPE bleLock = portMUX_INITIALIZER_UNLOCKED;
uint8_t bleId[16];
volatile bool bleIdReady = false;

class AlarmWrite : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic *characteristic) override {
    if (characteristic->getLength() != sizeof(bleId)) return;
    portENTER_CRITICAL(&bleLock);
    memcpy(bleId, characteristic->getData(), sizeof(bleId));
    bleIdReady = true;
    portEXIT_CRITICAL(&bleLock);
  }
};

class Advertise : public BLEServerCallbacks {
  void onDisconnect(BLEServer *) override {
    BLEDevice::startAdvertising();  // Accept the next alarm after the PC disconnects.
  }
};

void startBle() {
  BLEDevice::init(bleName);
  BLEServer *server = BLEDevice::createServer();
  server->setCallbacks(new Advertise());
  BLEService *service = server->createService(alarmServiceUuid);
  BLECharacteristic *characteristic =
      service->createCharacteristic(alarmCharacteristicUuid, BLECharacteristic::PROPERTY_WRITE);
  characteristic->setCallbacks(new AlarmWrite());
  service->start();
  BLEAdvertising *advertising = BLEDevice::getAdvertising();
  advertising->addServiceUUID(alarmServiceUuid);
  advertising->setScanResponse(true);  // The name goes in the scan response; the UUID fills the advert.
  BLEDevice::startAdvertising();
  Serial.print("WatchRTM Alarm BLE address: ");
  Serial.println(BLEDevice::getAddress().toString().c_str());
}

void pollBle() {
  if (!bleIdReady) return;
  uint8_t raw[16];
  portENTER_CRITICAL(&bleLock);
  memcpy(raw, bleId, sizeof(raw));
  bleIdReady = false;
  portEXIT_CRITICAL(&bleLock);
  requestAlarmBytes(raw);
}

#elif defined(ALARM_BLE_ARDUINOBLE)
// ArduinoBLE calls back from BLE.poll() in loop(), and advertises again after a disconnect.
BLEService alarmService(alarmServiceUuid);
BLECharacteristic alarmCharacteristic(alarmCharacteristicUuid, BLEWrite, 16, true);
bool bleStarted = false;

void alarmWritten(BLEDevice, BLECharacteristic characteristic) {
  if (characteristic.valueLength() == 16) requestAlarmBytes(characteristic.value());
}

void startBle() {
  if (!BLE.begin()) {
    Serial.println("WatchRTM Alarm: Bluetooth LE did not start; serial only");
    return;
  }
  BLE.setLocalName(bleName);  // ArduinoBLE puts the name in the scan response.
  BLE.setDeviceName(bleName);
  BLE.setAdvertisedService(alarmService);
  alarmService.addCharacteristic(alarmCharacteristic);
  BLE.addService(alarmService);
  alarmCharacteristic.setEventHandler(BLEWritten, alarmWritten);
  BLE.advertise();
  bleStarted = true;
  Serial.print("WatchRTM Alarm BLE address: ");
  Serial.println(BLE.address());
}

void pollBle() {
  if (bleStarted) BLE.poll();
}

#else
void startBle() {
  Serial.println("WatchRTM Alarm: no Bluetooth LE on this build; serial only");
}

void pollBle() {}
#endif

void updateTone() {
  if (!ringing) return;
  unsigned long now = millis();
  if (now - started >= ringDuration) {
    noTone(buzzerPin);
    ringing = false;
    sounding = false;
    return;
  }
  if (now - lastToggle < (sounding ? beepOn : beepOff)) return;
  lastToggle = now;
  sounding = !sounding;
  if (sounding) tone(buzzerPin, beepFrequency);
  else noTone(buzzerPin);
}

void setup() {
  pinMode(buzzerPin, OUTPUT);
  digitalWrite(buzzerPin, LOW);
  Serial.begin(serialBaud);
  startBle();
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      handleLine();
      length = 0;
      overflow = false;
    } else if (c != '\r') {
      if (length < sizeof(line) - 1) line[length++] = c;
      else overflow = true;
    }
  }
  pollBle();
  updateTone();
}
