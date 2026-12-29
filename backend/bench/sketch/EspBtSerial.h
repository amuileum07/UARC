#pragma once
// The serial port of classic Bluetooth, which only the first ESP32 has.
#include "Arduino.h"
#include "EspSystem.h"
#include "BluetoothRadio.h"
#ifndef CONFIG_IDF_TARGET_ESP32
#error Bluetooth Serial is only available for the ESP32 chip, not for the ESP32-S3.
#endif

enum esp_spp_cb_event_t { ESP_SPP_INIT_EVT = 0, ESP_SPP_OPEN_EVT = 26, ESP_SPP_CLOSE_EVT = 27, ESP_SPP_START_EVT = 28, ESP_SPP_DATA_IND_EVT = 30, ESP_SPP_WRITE_EVT = 33, ESP_SPP_SRV_OPEN_EVT = 34 };
struct esp_spp_cb_param_t {
  struct {
    uint16_t len = 0;
    uint8_t *data = nullptr;
  } data_ind;
};
using BluetoothSerialDataCb = std::function<void(const uint8_t *, size_t)>;
using esp_spp_cb_t = void (*)(esp_spp_cb_event_t, esp_spp_cb_param_t *);

class BluetoothSerial : public Stream {
  uarc::PipePtr pipe;
  std::map<std::string, uint64_t> names;
  esp_spp_cb_t watcher = nullptr;
  BluetoothSerialDataCb taker;
  bool master = false, open = false;
  static uarc::Pipes &links() { return uarc::bluetooth.links; }
  bool live() const { return pipe && pipe->state == uarc::Pipe::OPEN && !pipe->ended; }
  void tell(esp_spp_cb_event_t event) {
    esp_spp_cb_param_t param;
    if (watcher) uarc::interrupt([&] { watcher(event, &param); });
  }
  void work() {
    auto &radio = uarc::bluetooth;
    if (!live()) {
      if (open) {
        open = false;
        links().finish(*pipe);
        tell(ESP_SPP_CLOSE_EVT);
      }
      if (const auto next = links().accept(uarc::SPP_PORT)) {
        pipe = next;
        open = true;
        tell(ESP_SPP_SRV_OPEN_EVT);
      }
    }
    radio.visible = !master && !live();
    if (live() && taker && !pipe->in.empty()) {
      const std::string data = links().read(*pipe, 4096);
      if (uarc::launched) radio.stats.taken += uint32_t(data.size());
      uarc::interrupt([&] { taker(reinterpret_cast<const uint8_t *>(data.data()), data.size()); });
    }
  }

 public:
  bool begin(const String &name = "ESP32", bool isMaster = false, bool = false) {
    auto &radio = uarc::bluetooth;
    if (!radio.started) delay(200);
    radio.started = true;
    master = isMaster;
    radio.serialOwn.name = name.c_str();
    radio.serialOwn.serial = true;
    if (!master) links().doors[uarc::SPP_PORT];
    radio.seen = [this](const uarc::Advert &from) {
      if (from.serial) names[from.name] = from.from;
    };
    radio.work = [this] { work(); };
    return true;
  }
  void end() {
    if (pipe) links().finish(*pipe);
    uarc::bluetooth.visible = uarc::bluetooth.started = false;
  }
  // Looks for the name for up to 10 s, as an inquiry does.
  bool connect(const String &name) {
    for (int ms = 0; ms < 10000 && !names.count(name.c_str()); ms += 10) delay(10);
    const auto found = names.find(name.c_str());
    return found != names.end() && reach(found->second);
  }
  bool connect(uint8_t *mac, int = 0) { return reach(uarc::macNumber(mac)); }
  bool reach(uint64_t to) {
    pipe = links().connect(to, uarc::SPP_PORT);
    for (int ms = 0; ms < 10000 && pipe->state == uarc::Pipe::OPENING; ms += 5) delay(5);
    open = live();
    if (open) tell(ESP_SPP_OPEN_EVT);
    return open;
  }
  bool connected(int timeout = 0) {
    for (int ms = 0; ms < timeout && !live(); ms += 10) delay(10);
    return live();
  }
  bool hasClient() {
    uarc::spend(2);
    return live();
  }
  bool disconnect() {
    if (pipe) links().finish(*pipe);
    return true;
  }
  bool isReady(bool = false, int = 0) { return uarc::bluetooth.started; }
  bool isClosed() { return !live(); }
  void setPin(const char *, uint8_t = 0) {}
  void enableSSP() {}
  void register_callback(esp_spp_cb_t f) { watcher = f; }
  void onData(BluetoothSerialDataCb f) { taker = f; }
  using Print::write;
  size_t write(uint8_t b) override { return write(&b, 1); }
  size_t write(const uint8_t *data, size_t n) override {
    uarc::spend(20);
    if (!live()) return 0;
    if (pipe->out.size() + n > 8192) { // The queue of the ESP32's library is full.
      if (uarc::launched) uarc::bluetooth.stats.lost += uint32_t(n);
      return 0;
    }
    pipe->out.append(reinterpret_cast<const char *>(data), n);
    links().push(*pipe);
    return n;
  }
  int available() override {
    uarc::spend(2);
    return pipe ? int(pipe->in.size()) : 0;
  }
  int peek() override { return pipe && !pipe->in.empty() ? byte(pipe->in[0]) : -1; }
  int read() override {
    if (!pipe || pipe->in.empty()) return -1;
    if (uarc::launched) ++uarc::bluetooth.stats.taken;
    return byte(links().read(*pipe, 1)[0]);
  }
  int timedRead() override {
    for (uint32_t ms = 0; ms < waitMs && !available(); ++ms) uarc::spend(1000);
    return read();
  }
  explicit operator bool() const { return uarc::bluetooth.started; }
};
