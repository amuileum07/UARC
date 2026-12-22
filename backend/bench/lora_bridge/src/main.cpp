// A separate, unidirectional bench radio, never linked into the flight controller.
#include <Arduino.h>
#include <RadioLib.h>
#include <cmath>

#if defined(UARC_SX1262)
SX1262 radio = new Module(UARC_CS, UARC_IRQ, UARC_RESET, UARC_AUX);
constexpr char hello[] = "UARC-LORA/1 SX1262\n";
#elif defined(UARC_SX1276)
SX1276 radio = new Module(UARC_CS, UARC_IRQ, UARC_RESET, UARC_AUX);
constexpr char hello[] = "UARC-LORA/1 SX1276\n";
#else
#error "Select a UARC radio bridge environment"
#endif

constexpr size_t packet_size = 32;
enum Mode { IDLE, SENDER, RECEIVER, FAILED };
Mode mode = IDLE;
volatile bool ready = false;
void IRAM_ATTR receive_irq() { ready = true; }

bool telemetry(const uint8_t *bytes) {
  if (memcmp(bytes, "UR\x01\x14", 4) != 0) return false;
  uint32_t crc = 0xffffffff, expected;
  for (size_t i = 0; i < packet_size - 4; i++) {
    crc ^= bytes[i];
    for (int bit = 0; bit < 8; ++bit)
      crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0u);
  }
  memcpy(&expected, bytes + packet_size - 4, 4);
  return ~crc == expected;
}

void configure(const char *line) {
  char role[3] = {}, extra;
  float mhz, tcxo;
  int bw, sf, cr, power;
  if (sscanf(line, "OPEN %2s %f %d %d %d %d %f %c", role, &mhz, &bw, &sf,
             &cr, &power, &tcxo, &extra) != 7 ||
      (strcmp(role, "RX") && strcmp(role, "TX")) ||
      !std::isfinite(mhz) || mhz <= 0 || mhz > 1000 || !std::isfinite(tcxo) ||
      (bw != 125 && bw != 250 && bw != 500) || sf < 7 || sf > 12 ||
      cr < 5 || cr > 8 || power < 2 || power > 17 || tcxo < 0 || tcxo > 3.3f) {
    Serial.println("+ERR=FORMAT");
    return;
  }
#ifndef UARC_SX1262
  if (tcxo != 0) {
    Serial.println("+ERR=FORMAT");
    return;
  }
#endif
  const bool rx = !strcmp(role, "RX");
#ifdef UARC_SX1262
  radio.XTAL = tcxo == 0;
  int status = radio.begin(mhz, bw, sf, cr, 0x12, power, 8, tcxo);
  if (!status) status = radio.setCRC(2);
#else
  int status = radio.begin(mhz, bw, sf, cr, 0x12, power, 8);
  if (!status) status = radio.setCRC(true);
#endif
  if (!status && rx) {
    radio.setPacketReceivedAction(receive_irq);
    status = radio.startReceive();
  }
  if (status) {
    Serial.printf("+ERR=%d\n", status);
    mode = FAILED;
    return;
  }
  mode = rx ? RECEIVER : SENDER;
  Serial.println("+READY");
}

int nibble(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

void transmit(const char *line) {
  uint8_t data[packet_size];
  if (strlen(line) != 3 + 2 * packet_size || strncmp(line, "TX ", 3)) {
    Serial.println("+ERR=FORMAT");
    return;
  }
  for (size_t i = 0; i < packet_size; ++i) {
    const int hi = nibble(line[3 + 2 * i]), lo = nibble(line[4 + 2 * i]);
    if (hi < 0 || lo < 0) { Serial.println("+ERR=HEX"); return; }
    data[i] = (hi << 4) | lo;
  }
  if (!telemetry(data)) { Serial.println("+ERR=PACKET"); return; }
  const int status = radio.transmit(data, sizeof(data));
  if (status) Serial.printf("+ERR=%d\n", status);
  else Serial.println("+OK");
}

void receive() {
  ready = false;
  uint8_t data[255];
  const size_t length = radio.getPacketLength();
  if (length && length <= sizeof(data) && radio.readData(data, length) == 0 &&
      length == packet_size && telemetry(data)) {
    Serial.print("RX ");
    for (size_t i = 0; i < length; ++i) Serial.printf("%02X", data[i]);
    Serial.printf(" %.2f %.2f\n", radio.getRSSI(), radio.getSNR());
  }
  const int status = radio.startReceive();
  if (status) { Serial.printf("+ERR=%d\n", status); mode = FAILED; }
}

void setup() { Serial.begin(115200); }

void loop() {
  static uint32_t last_hello = 0;
  static char line[112];
  static size_t count = 0;
  if (mode == IDLE && Serial && millis() - last_hello >= 250) {
    Serial.print(hello);
    last_hello = millis();
  }
  if (mode == RECEIVER && ready) receive();
  while (Serial.available()) {
    const char c = Serial.read();
    if (c == '\n') {
      if (count < sizeof(line)) {
        line[count] = 0;
        if (mode == IDLE) configure(line);
        else if (mode == SENDER) transmit(line);
      } else if (mode == IDLE || mode == SENDER) {
        Serial.println("+ERR=FORMAT");
      }
      count = 0;
    } else if (c != '\r' && count < sizeof(line)) {
      line[count++] = c;
    }
  }
  delay(1);
}
