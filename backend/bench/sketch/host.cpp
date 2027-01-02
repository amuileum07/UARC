// Runs one sketch against the simulated flight. It opens no serial port, network
// or board: pins, buses and the clock exist only in this process.
#include "Arduino.h"
#include "SPI.h"
#include "Wire.h"
#include "FlightRig.h"
#include "SpiFlash.h"
#include "SpiRadios.h"
#include <cstdlib>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

void setup();
void loop();

namespace {
struct Request {
  uint32_t magic, seq, flags;
  float pressure, ax, ay, az, gx, gy, gz;
  int32_t latitude, longitude; // 1e-7 degrees
  float altitude, east, north, up;
  float qw, qx, qy, qz; // Body to East, North, Up. Body Z is the nose.
  uint32_t extra; // Bytes of radio frames that follow
  uint32_t crc;
};
struct Reply {
  uint32_t magic, seq, active, fired, activations, first_us, main_us, drogue_pulse_us, main_pulse_us, restart,
      tasks, stalled, loops, bus_reads, bus_nacks, nack_address, gps_baud, gps_sent, gps_read, gps_lost, gps_ubx,
      imu_baud, imu_speed, imu_sent, imu_read, imu_total, imu_lost, imu_zeroed, imu_quaternions,
      imu_offsets, imu_rejected, fram_written, fram_read, battery_reads,
      flash_written, flash_read, flash_unerased, flash_ignored, radios,
      extra; // Bytes of radio counters and frames that follow
  uint32_t crc;
};
static_assert(sizeof(Request) == 88 && sizeof(Reply) == 164, "Unexpected sketch ABI");
constexpr uint32_t PERIOD_US = 5000, NO_IMU = 4, NO_BARO = 8, NO_FIX = 16, SAVE = 32;
constexpr size_t LOG_LIMIT = 256 * 1024;

uint32_t loops = 0;
FILE *serialLog = nullptr;
size_t logged = 0;

uint32_t crc32(const void *data, size_t n) {
  uint32_t crc = 0xffffffff;
  for (auto p = static_cast<const uint8_t *>(data); n--; ++p) {
    crc ^= *p;
    for (int i = 0; i < 8; ++i) crc = crc >> 1 ^ (0xedb88320 & -(crc & 1));
  }
  return ~crc;
}
int number(const char *name, int fallback) {
  const char *text = std::getenv(name);
  return text && *text ? std::atoi(text) : fallback;
}

void sketchTask() {
  for (int pin = 0; pin < 256; ++pin) uarc::edges[pin].level = uarc::inputLevel(uint8_t(pin));
  setup();
  for (;;) {
    loop();
    ++loops;
    uarc::spend(200); // A fixed stand-in for the board's own run time.
  }
}
void runSketch() {
  std::unique_lock<std::mutex> guard(uarc::lock);
  uarc::running = true;
  uarc::holder = uarc::current;
  uarc::current->ready.notify_all();
  uarc::hostReady.wait(guard, [] { return !uarc::holder; });
  uarc::running = false;
}
// All stores in one file, so that a rebooted board finds them again.
void saveStores(const char *path) {
  std::string out;
  for (const auto &store : uarc::stores()) {
    uarc::packText(out, store.name);
    uarc::packText(out, store.save());
  }
  if (FILE *file = std::fopen(path, "wb")) {
    std::fwrite(out.data(), 1, out.size(), file);
    std::fclose(file);
  }
}
void loadStores(const char *path) {
  FILE *file = std::fopen(path, "rb");
  if (!file) return;
  std::string in;
  char buf[4096];
  for (size_t n; (n = std::fread(buf, 1, sizeof(buf), file)) > 0;) in.append(buf, n);
  std::fclose(file);
  for (size_t at = 0; at < in.size();) {
    const std::string name = uarc::unpackText(in, at), data = uarc::unpackText(in, at);
    for (const auto &store : uarc::stores())
      if (store.name == name) store.load(data);
  }
}
// Hands arriving packets to the radio of their kind, or else to every radio.
void receive(const uarc::Packet &packet) {
#ifdef ESP32
  if (packet.frame.family == uarc::WIFI) {
    uarc::wifi.inbox.push_back(packet);
    return;
  }
#endif
#ifdef ESP32
  if (packet.frame.family == uarc::BLE) {
    uarc::bluetooth.inbox.push_back(packet);
    return;
  }
#endif
  bool known = false;
  for (auto *radio : uarc::radios) known = known || radio->speaks(packet.frame.family);
  for (auto *radio : uarc::radios)
    if (!known || radio->speaks(packet.frame.family)) radio->receive(packet);
}
void saveSerial() {
  byte buf[4096];
  const size_t n = Serial.drain(buf, sizeof(buf));
  if (!serialLog || !n || logged >= LOG_LIMIT) return;
  logged += std::fwrite(buf, 1, min(n, LOG_LIMIT - logged), serialLog);
  std::fflush(serialLog);
}

// Fujitsu MB85RC256V: 32 KB behind a two-byte address, written without a delay.
struct Fram : uarc::Registers {
  std::array<byte, 32768> cells{};
  uint16_t at = 0;
  uint32_t written = 0, taken = 0;
  Fram() { sensor = false; }
  bool transmit(const byte *data, size_t n, bool) override {
    if (n > 1) at = uint16_t(data[0] << 8 | data[1]);
    for (size_t i = 2; i < n; ++i, ++written) cells[at++ % cells.size()] = data[i];
    return true;
  }
  size_t receive(byte *data, size_t n, bool) override {
    for (size_t i = 0; i < n; ++i, ++taken) data[i] = cells[at++ % cells.size()];
    return n;
  }
} fram;
// Its device ID answers at an address of its own.
struct FramId : uarc::Registers {
  FramId() { sensor = false; }
  bool transmit(const byte *, size_t, bool) override { return true; }
  size_t receive(byte *data, size_t n, bool) override {
    constexpr byte id[] = {0x00, 0xa5, 0x10};
    for (size_t i = 0; i < n; ++i) data[i] = id[i % 3];
    return n;
  }
} framId;

uarc::SpiFlash flash;
uarc::FlightSensors selection(Wire);
uarc::FlightRig rig(selection);
void attachSensors() {
#include "sensor_selection.inc"
  const int imu = number("UARC_IMU_CS", -1), baro = number("UARC_BARO_CS", -1), chip = number("UARC_FLASH_CS", -1);
  if (imu >= 0) rig.attachMotion(SPI, byte(imu), number("UARC_GYRO_CS", -1));
  if (baro >= 0) rig.attachPressure(SPI, byte(baro));
  if (chip >= 0) SPI.attach(byte(chip), flash);
  // Boards strap these parts to either address, so both answer. All buses of a
  // sketch share the same devices, whichever Wire object it uses.
  for (int i = 0; i < 2; ++i) {
    if (imu < 0) rig.attachMotion(Wire);
    if (baro < 0) rig.attachPressure(Wire);
    selection.imuAddress ^= 1;
    selection.baroAddress ^= 1;
    selection.gyroAddress ^= 1;
  }
}
} // namespace

// Called by the running task once it has used up the current 5 ms.
void uarc::waitForSample() { pass(nullptr); }
void uarc::afterSample() {
#ifdef ESP32
  wifi.tick();
  bluetooth.tick();
#endif
}

int main() {
#ifdef _WIN32
  _setmode(_fileno(stdin), _O_BINARY);
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  if (const char *path = std::getenv("UARC_SERIAL_LOG")) serialLog = std::fopen(path, number("UARC_REBOOT", 0) ? "ab" : "wb");
  auto &cfg = uarc::sketch;
  if (const char *text = std::getenv("UARC_DEPLOY")) {
    std::istringstream list(text);
    for (std::string item; std::getline(list, item, ',');) cfg.deploy.push_back(std::stoi(item));
  }
  cfg.mainFrom = size_t(number("UARC_MAIN_FROM", 32));
  cfg.deployLevel = number("UARC_DEPLOY_LEVEL", 1);
  cfg.arm = number("UARC_ARM", -1);
  cfg.armLevel = number("UARC_ARM_LEVEL", 0);
  cfg.launch = number("UARC_LAUNCH", -1);
  cfg.launchLevel = number("UARC_LAUNCH_LEVEL", 1);
  const std::string nose = std::getenv("UARC_NOSE") ? std::getenv("UARC_NOSE") : "+z";
  attachSensors();
  const bool gpsWired = number("UARC_GPS", 0);
  if (const int port = number("UARC_GPS", 0)) {
    uarc::wired.at(port) = &uarc::gps;
    if (const char *model = std::getenv("UARC_GPS_MODEL")) uarc::gps.setModel(model);
    uarc::gps.baud = number("UARC_GPS_BAUD", 115200);
    uarc::gps.start = number("UARC_GPS_TIME", 0);
  }
  for (int i = 0;; ++i) {
    const char *text = std::getenv(("UARC_RADIO" + std::to_string(i)).c_str());
    if (!text || !*text) break;
    const uarc::Settings from = uarc::readSettings(text);
    uarc::AirModule *radio = uarc::makeSpiRadio(from.at("model"));
    radio->configure(from);
    radio->m0 = int(uarc::setting(from, "m0", -1));
    radio->m1 = int(uarc::setting(from, "m1", -1));
    radio->aux = int(uarc::setting(from, "aux", -1));
    if (const auto port = uarc::setting(from, "port", 0)) uarc::wired.at(size_t(port)) = radio;
    uarc::radios.push_back(radio);
  }
  const int imuPort = number("UARC_IMU", 0);
  if (imuPort) {
    uarc::wired.at(imuPort) = &uarc::attitude;
    const char *setup = std::getenv("UARC_IMU_SETUP");
    uarc::attitude.configure(number("UARC_IMU_BAUD", 115200), setup ? setup : "");
  }
  if (const int address = number("UARC_FRAM", 0)) {
    Wire.attach(byte(address), fram);
    Wire.attach(0x7c, framId);
  }
  if (const char *text = std::getenv("UARC_BATTERY")) {
    std::istringstream list(text);
    for (std::string item; std::getline(list, item, ',');) cfg.battery.push_back(std::stoi(item));
    cfg.batteryVolts = number("UARC_BATTERY_MV", 0) / 1000.0;
  }

  uarc::keep("fram", [] { return std::string(fram.cells.begin(), fram.cells.end()); },
             [](const std::string &data) {
               std::copy_n(data.begin(), min(data.size(), fram.cells.size()), fram.cells.begin());
             });
  uarc::keep("flash", [] { return flash.save(); }, [](const std::string &data) { flash.load(data); });
  const char *storePath = std::getenv("UARC_STORE");
  if (const int reboot = number("UARC_REBOOT", 0)) {
    uarc::rebooted = true;
    if (storePath) loadStores(storePath);
#ifdef ESP32
    uarc::resetReason = reboot == 2 ? ESP_RST_SW : reboot == 3 ? ESP_RST_TASK_WDT : ESP_RST_BROWNOUT;
#endif
    if (serialLog) std::fputs("\n[UARC] ---- reboot ----\n", serialLog);
  }
#ifdef ESP32
  if (const char *mac = std::getenv("UARC_MAC")) uarc::baseMac = std::strtoull(mac, nullptr, 16);
  if (const char *kind = std::getenv("UARC_PHONE")) {
    using uarc::Phone;
    uarc::phone.kind = !std::strcmp(kind, "web") ? Phone::WEB : !std::strcmp(kind, "ble") ? Phone::BLE_APP
                       : !std::strcmp(kind, "spp") ? Phone::SPP_APP : Phone::NONE;
  }
  if (const char *path = std::getenv("UARC_PHONE_PATH")) uarc::phone.path = path;
  if (const char *text = std::getenv("UARC_PHONE_TEXT")) uarc::phone.text = text;
#endif

  std::fputs("UARC-SKETCH/2 5000 " UARC_SOURCE_ID "\n", stdout);
  std::fflush(stdout);
  uarc::current = uarc::startTask("loopTask", 1, sketchTask);

  // Body axes to sensor axes, for the sensor axis that points to the nose.
  auto turn = [&](float x, float y, float z) -> std::array<float, 3> {
    if (nose == "-z") return {x, -y, -z};
    if (nose == "+y") return {x, z, -y};
    if (nose == "-y") return {x, -z, y};
    if (nose == "+x") return {z, y, -x};
    if (nose == "-x") return {-z, y, x};
    return {x, y, z};
  };
  uint32_t expected = 0, first = 0;
  Request in{};
  while (std::fread(&in, 1, sizeof(in), stdin) == sizeof(in)) {
    if (!expected) { // A rebooted board starts in the middle of the flight.
      expected = first = in.seq;
      uarc::epochUs = uint64_t(first) * PERIOD_US;
    }
    if (in.magic != 0x31435255 || in.seq != expected || in.extra > 1 << 20 ||
        in.crc != crc32(&in, offsetof(Request, crc)))
      std::_Exit(2);
    std::string air(in.extra, 0);
    if (in.extra && std::fread(&air[0], 1, air.size(), stdin) != air.size()) std::_Exit(2);
    uarc::nowUs = (expected++ - first) * PERIOD_US;
    uarc::tickEnd = uarc::nowUs + PERIOD_US;
    uarc::armed = in.flags & 1;
    uarc::launched = in.flags & 2;
    const auto a = turn(in.ax, in.ay, in.az), g = turn(in.gx, in.gy, in.gz);
    auto &imu = uarc::attitude;
    if (imuPort) {
      imu.before();
      const float w = in.qw, x = in.qx, y = in.qy, z = in.qz;
      const std::array<float, 3> south = turn(-2 * (x * y + w * z), -1 + 2 * (x * x + z * z), -2 * (y * z - w * x)),
                                 east = turn(1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
                                 up = turn(2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y));
      for (int i = 0; i < 3; ++i) {
        imu.axes[0][i] = south[i];
        imu.axes[1][i] = east[i];
        imu.axes[2][i] = up[i];
        imu.force[i] = a[i];
        imu.rates[i] = g[i];
      }
      imu.setOnline(!(in.flags & NO_IMU));
      imu.update();
    }
    // FlightRig applies the club mounting. Undo it before the sample goes in.
    rig.sample(in.pressure, a[0], -a[2], a[1], g[0], -g[2], g[1], !(in.flags & NO_IMU),
               !(in.flags & NO_BARO));
    auto &gps = uarc::gps;
    gps.latitude = in.latitude / 1e7;
    gps.longitude = in.longitude / 1e7;
    gps.altitude = in.altitude;
    gps.east = in.east;
    gps.north = in.north;
    gps.fixed = !(in.flags & NO_FIX);
    if (gpsWired) gps.tick();
#ifdef ESP32
    static const Request pad = in; // The phone stays where the board first started.
    const double north = (in.latitude - pad.latitude) * 0.0111195,
                 east = (in.longitude - pad.longitude) * 0.0111195 * std::cos(pad.latitude * 1.745329e-9);
    uarc::phone.distance = std::sqrt(north * north + east * east + std::pow(in.altitude - pad.altitude, 2.0));
#endif
    for (auto *radio : uarc::radios) radio->update();
    for (size_t at = 0; at + sizeof(uarc::AirFrame) <= air.size();) {
      uarc::Packet packet;
      std::memcpy(&packet.frame, air.data() + at, sizeof(uarc::AirFrame));
      at += sizeof(uarc::AirFrame);
      packet.data = air.substr(at, packet.frame.size);
      at += packet.frame.size;
      receive(packet);
    }
    runSketch();
    saveSerial();
    if (!uarc::failure.empty()) {
      if (serialLog) {
        std::fprintf(serialLog, "\n[UARC] %s\n", uarc::failure.c_str());
        std::fflush(serialLog);
      }
      std::_Exit(3);
    }
    if (storePath && (in.flags & SAVE || uarc::restartReason)) saveStores(storePath);
    std::string extra;
    uint32_t count = 0;
    auto add = [&](const uarc::AirStats &stats) {
      extra.append(reinterpret_cast<const char *>(&stats), sizeof(stats));
      ++count;
    };
    for (auto *radio : uarc::radios) {
      radio->update();
      radio->stats.baud = radio->hostBaud;
      radio->stats.unread = radio->lost;
      radio->stats.wrongSpeed = radio->wrongSpeed;
      add(radio->stats);
    }
    uint32_t stalled = 0;
#ifdef ESP32
    uarc::wifi.stats.baud = uarc::wifi.started;
    add(uarc::wifi.stats);
    uarc::bluetooth.stats.baud = uarc::bluetooth.started;
    add(uarc::bluetooth.stats);
    add(uarc::phone.stats);
    if (serialLog && !uarc::phone.notes.empty()) {
      std::fputs(uarc::phone.notes.c_str(), serialLog);
      std::fflush(serialLog); // The process may end without closing its files.
    }
    uarc::phone.notes.clear();
    stalled = uarc::watchdog.reported;
#endif
    for (const auto &packet : uarc::airOut) {
      extra.append(reinterpret_cast<const char *>(&packet.frame), sizeof(uarc::AirFrame));
      extra += packet.data;
    }
    uarc::airOut.clear();
    auto &o = uarc::outputs;
    for (size_t i = 0; i < 32; ++i)
      if (o.active >> i & 1) o.measure(i, uarc::sketch.mainFrom);
    Reply out{0x31534255,     in.seq,       o.active,        o.fired,         o.activations,
              o.firstUs[0],   o.firstUs[1], o.longestUs[0], o.longestUs[1],
              uarc::restartReason, uarc::taskCount(), stalled,
              loops,          uarc::busReads, uarc::busNacks, uarc::nackAddress,
              gps.hostBaud,   gps.sent,     gps.read,        gps.lost,        gps.ubx,
              imu.hostBaud,   imu.speed(),  imu.sent,        imu.read,
              imu.total,      imu.lost,     imu.zeroed,      imu.quaternions, imu.offsets,
              imu.rejected,   fram.written, fram.taken,      uarc::batteryReads,
              flash.written, flash.taken,   flash.unerased,  flash.ignored, count,
              uint32_t(extra.size()), 0};
    out.crc = crc32(&out, offsetof(Reply, crc));
    if (std::fwrite(&out, 1, sizeof(out), stdout) != sizeof(out) ||
        std::fwrite(extra.data(), 1, extra.size(), stdout) != extra.size())
      std::_Exit(4);
    std::fflush(stdout);
  }
  std::_Exit(0);
}
