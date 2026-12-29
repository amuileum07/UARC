// Runs one sketch against the simulated flight. It opens no serial port, network
// or board: pins, buses and the clock exist only in this process.
#include "Arduino.h"
#include "SPI.h"
#include "Wire.h"
#include "FlightRig.h"
#include <condition_variable>
#include <cstdlib>
#include <mutex>
#include <thread>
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
  uint32_t crc;
};
struct Reply {
  uint32_t magic, seq, active, fired, activations, first_us, loops, bus_reads, bus_nacks,
      nack_address, gps_baud, gps_sent, gps_read, gps_lost, gps_ubx, lora_baud, lora_bytes,
      lora_packets, lora_lost, lora_garbled, lora_asleep, crc;
};
static_assert(sizeof(Request) == 68 && sizeof(Reply) == 88, "Unexpected sketch ABI");
constexpr uint32_t PERIOD_US = 5000, NO_IMU = 4, NO_BARO = 8, NO_FIX = 16;
constexpr size_t LOG_LIMIT = 256 * 1024;

std::mutex lock;
std::condition_variable changed;
bool sketchTurn = false;
uint32_t loops = 0;
std::string failure;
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

void sketchThread() {
  try {
    {
      std::unique_lock<std::mutex> guard(lock);
      changed.wait(guard, [] { return sketchTurn; });
    }
    for (int pin = 0; pin < 256; ++pin) uarc::edges[pin].level = uarc::inputLevel(pin);
    setup();
    for (;;) {
      loop();
      ++loops;
      uarc::spend(200); // A fixed stand-in for the board's own run time.
    }
  } catch (const std::exception &error) {
    failure = error.what();
  } catch (...) {
    failure = "Unknown C++ exception";
  }
  std::lock_guard<std::mutex> guard(lock);
  uarc::running = sketchTurn = false;
  changed.notify_all();
}
void runSketch() {
  std::unique_lock<std::mutex> guard(lock);
  uarc::running = sketchTurn = true;
  changed.notify_all();
  changed.wait(guard, [] { return !sketchTurn; });
}
void saveSerial() {
  byte buf[4096];
  const size_t n = Serial.drain(buf, sizeof(buf));
  if (!serialLog || !n || logged >= LOG_LIMIT) return;
  logged += std::fwrite(buf, 1, min(n, LOG_LIMIT - logged), serialLog);
  std::fflush(serialLog);
}

uarc::FlightSensors selection(Wire);
uarc::FlightRig rig(selection);
void attachSensors() {
#include "sensor_selection.inc"
  // Boards strap these parts to either address, so both answer. All buses of a
  // sketch share the same devices, whichever Wire object it uses.
  rig.attach(Wire);
  selection.imuAddress ^= 1;
  selection.baroAddress ^= 1;
  selection.gyroAddress ^= 1;
  rig.attach(Wire);
}
} // namespace

// Called by the sketch thread once it has used up the current 5 ms.
void uarc::waitForSample() {
  std::unique_lock<std::mutex> guard(lock);
  running = sketchTurn = false;
  changed.notify_all();
  changed.wait(guard, [] { return sketchTurn; });
}

int main() {
#ifdef _WIN32
  _setmode(_fileno(stdin), _O_BINARY);
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  if (const char *path = std::getenv("UARC_SERIAL_LOG")) serialLog = std::fopen(path, "wb");
  auto &cfg = uarc::sketch;
  if (const char *text = std::getenv("UARC_DEPLOY")) {
    std::istringstream list(text);
    for (std::string item; std::getline(list, item, ',');) cfg.deploy.push_back(std::stoi(item));
  }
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
  if (const int port = number("UARC_LORA", 0)) {
    uarc::wired.at(port) = &uarc::lora;
    if (const char *model = std::getenv("UARC_LORA_MODEL")) uarc::lora.setModel(model);
    uarc::lora.setBaud(number("UARC_LORA_BAUD", 9600));
    uarc::lora.m0 = number("UARC_LORA_M0", -1);
    uarc::lora.m1 = number("UARC_LORA_M1", -1);
    uarc::lora.aux = number("UARC_LORA_AUX", -1);
  }

  std::fputs("UARC-SKETCH/1 5000 " UARC_SOURCE_ID "\n", stdout);
  std::fflush(stdout);
  std::thread worker(sketchThread);
  worker.detach();

  // Body axes to sensor axes, for the sensor axis that points to the nose.
  auto turn = [&](float x, float y, float z) -> std::array<float, 3> {
    if (nose == "-z") return {x, -y, -z};
    if (nose == "+y") return {x, z, -y};
    if (nose == "-y") return {x, -z, y};
    if (nose == "+x") return {z, y, -x};
    if (nose == "-x") return {-z, y, x};
    return {x, y, z};
  };
  uint32_t expected = 0;
  Request in{};
  while (std::fread(&in, 1, sizeof(in), stdin) == sizeof(in)) {
    if (in.magic != 0x31435255 || in.seq != expected ||
        in.crc != crc32(&in, offsetof(Request, crc)))
      std::_Exit(2);
    uarc::nowUs = expected++ * PERIOD_US;
    uarc::tickEnd = uarc::nowUs + PERIOD_US;
    uarc::armed = in.flags & 1;
    uarc::launched = in.flags & 2;
    const auto a = turn(in.ax, in.ay, in.az), g = turn(in.gx, in.gy, in.gz);
    // FlightRig applies the club mounting. Undo it before the sample goes in.
    rig.sample(in.pressure, a[0], -a[2], a[1], g[0], -g[2], g[1], !(in.flags & NO_IMU),
               !(in.flags & NO_BARO));
    auto &gps = uarc::gps;
    auto &lora = uarc::lora;
    gps.latitude = in.latitude / 1e7;
    gps.longitude = in.longitude / 1e7;
    gps.altitude = in.altitude;
    gps.east = in.east;
    gps.north = in.north;
    gps.fixed = !(in.flags & NO_FIX);
    if (gpsWired) gps.tick();
    lora.update();
    runSketch();
    saveSerial();
    if (!failure.empty()) {
      if (serialLog) {
        std::fprintf(serialLog, "\n[UARC] %s\n", failure.c_str());
        std::fflush(serialLog);
      }
      std::_Exit(3);
    }
    const auto &o = uarc::outputs;
    Reply out{0x31534255,  in.seq,         o.active,         o.fired,           o.activations,
              o.firstUs,   loops,          uarc::busReads,   uarc::busNacks,    uarc::nackAddress,
              gps.hostBaud, gps.sent,      gps.read,         gps.lost,         gps.ubx,
              lora.hostBaud, lora.bytes,   lora.packets,     lora.lost,        lora.garbled,
              lora.asleep, 0};
    out.crc = crc32(&out, offsetof(Reply, crc));
    if (std::fwrite(&out, 1, sizeof(out), stdout) != sizeof(out)) std::_Exit(4);
    std::fflush(stdout);
  }
  std::_Exit(0);
}
