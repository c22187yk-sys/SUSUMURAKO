// Heart-rate drop alarm on the SKHK.DGKproto3 main board (ESP32-S3-WROOM-1).
// The PC sends "ALARM <uuid>\n" over the board's native USB port (J28) and waits for
// "OK <uuid>\r\n". This is the same line protocol as arduino/ExternalAlarm, so the
// PC side (watchrtm.devices.SerialAlarm) only needs the board's COM port.
//
// Arduino IDE: board "ESP32S3 Dev Module", USB Mode "Hardware CDC and JTAG",
// USB CDC On Boot "Enabled".
#include <Arduino.h>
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

void handleLine() {
  if (overflow || length != 42) return;
  line[length] = '\0';
  if (strncmp(line, "ALARM ", 6) != 0 || !validId(line + 6)) return;
  const char *id = line + 6;
  if (strcmp(id, lastId) != 0) {  // The PC resends until it reads OK; ring once per alarm.
    strcpy(lastId, id);
    startRinging();
  }
  Serial.print("OK ");
  Serial.println(id);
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
  updateTone();
}
