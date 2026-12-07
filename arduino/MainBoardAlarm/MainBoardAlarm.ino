// Heart-rate drop alarm on the SKHK.DGKproto3 main board (ESP32-S3-WROOM-1).
//
// Bluetooth LE (normal use): the board advertises the alarm service below. The PC
// (watchrtm.alarm_ble) connects and writes the alarm's 16-byte UUID to the alarm
// characteristic with a write request; the write response is the acknowledgement.
// The ESP32-S3 has no Bluetooth Classic, so SPP as used with the Arduino Nano is not
// available on this board.
//
// USB (wired fallback): the PC sends "ALARM <uuid>\n" over the native USB port (J28)
// and waits for "OK <uuid>\r\n", the same line protocol as arduino/ExternalAlarm.
//
// Arduino IDE: board "ESP32S3 Dev Module", USB Mode "Hardware CDC and JTAG",
// USB CDC On Boot "Enabled". If the sketch is too big, pick a partition scheme with a
// larger app, such as "Huge APP (3MB No OTA/1MB SPIFFS)".
#include <Arduino.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <string.h>

#if !defined(CONFIG_IDF_TARGET_ESP32S3)
#error "Select an ESP32-S3 board (ESP32S3 Dev Module)"
#endif
#if !defined(ARDUINO_USB_MODE) || ARDUINO_USB_MODE != 1 || !defined(ARDUINO_USB_CDC_ON_BOOT) || !ARDUINO_USB_CDC_ON_BOOT
#error "Set USB Mode to Hardware CDC and JTAG and USB CDC On Boot to Enabled"
#endif

constexpr uint8_t buzzer = 14;  // IO14 -> BZ1
// VNH5019A inputs INA_L, INB_L, PWM_L (U1) and INA_R, INB_R, PWM_R (U6).
// Held low, both motors stay free-wheeling while this sketch runs.
constexpr uint8_t motorInputs[] = {15, 16, 40, 47, 48, 41};
constexpr unsigned long ringDuration = 3000;

// BZ1 frequency response (3.00 Vp-p square wave, 10 cm), read from its datasheet plot:
// the loudest band is a narrow peak of about 87 dB near 6.9 kHz, the next is about 82 dB
// near 4.8 kHz. A sweep across the 6.9 kHz peak sounded too harsh in testing, so the
// alarm beeps a steady 4.8 kHz tone on and off. tone() drives a 50% square wave, the
// waveform the plot was measured with.
constexpr unsigned int beepFrequency = 4800;  // Hz
constexpr unsigned long beepOn = 150;         // ms
constexpr unsigned long beepOff = 150;        // ms

// Must match watchrtm/alarm_ble.py.
const char *bleName = "WatchRTM Alarm";
const char *alarmServiceUuid = "f2239bea-6ff4-4056-9f1e-09713e2e782b";
const char *alarmCharacteristicUuid = "f2239beb-6ff4-4056-9f1e-09713e2e782b";

// Alarm id written over BLE, handed from the Bluetooth task to loop().
portMUX_TYPE bleLock = portMUX_INITIALIZER_UNLOCKED;
uint8_t bleId[16];
volatile bool bleIdReady = false;

char line[43];  // "ALARM " plus a 36-byte UUID and NUL.
char lastId[37] = "";
byte length = 0;
bool overflow = false;
bool ringing = false;
bool sounding = false;
unsigned long started = 0;
unsigned long lastToggle = 0;

bool validId(const char *id) {
  for (byte i = 0; i < 36; ++i) {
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
  tone(buzzer, beepFrequency);
}

// The PC may resend an alarm it has not seen acknowledged; ring once per alarm id.
void requestAlarm(const char *id) {
  if (strcmp(id, lastId) == 0) return;
  strcpy(lastId, id);
  startRinging();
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

void handleBleId() {
  if (!bleIdReady) return;
  uint8_t raw[16];
  portENTER_CRITICAL(&bleLock);
  memcpy(raw, bleId, sizeof(raw));
  bleIdReady = false;
  portEXIT_CRITICAL(&bleLock);
  char id[37];
  snprintf(id, sizeof(id),
           "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
           raw[0], raw[1], raw[2], raw[3], raw[4], raw[5], raw[6], raw[7],
           raw[8], raw[9], raw[10], raw[11], raw[12], raw[13], raw[14], raw[15]);
  requestAlarm(id);
}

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
}

void updateTone() {
  if (!ringing) return;
  unsigned long now = millis();
  if (now - started >= ringDuration) {
    noTone(buzzer);
    ringing = false;
    sounding = false;
    return;
  }
  if (now - lastToggle < (sounding ? beepOn : beepOff)) return;
  lastToggle = now;
  sounding = !sounding;
  if (sounding) tone(buzzer, beepFrequency);
  else noTone(buzzer);
}

void setup() {
  for (uint8_t pin : motorInputs) {
    digitalWrite(pin, LOW);
    pinMode(pin, OUTPUT);
  }
  pinMode(buzzer, OUTPUT);
  digitalWrite(buzzer, LOW);
  Serial.begin(115200);  // USB CDC; the baud rate is not used on the wire.
  startBle();
  Serial.print("WatchRTM Alarm BLE address: ");
  Serial.println(BLEDevice::getAddress().toString().c_str());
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
  handleBleId();
  updateTone();
}
