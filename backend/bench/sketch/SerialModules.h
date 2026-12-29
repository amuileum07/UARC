#pragma once
// Modules wired to a sketch's hardware serial ports. Bytes move at the baud rate,
// and the board's own buffers overflow or block as they do on the real port.
#include <cmath>
#include <ctime>
#include <utility>

namespace uarc {
#if defined(ARDUINO_ESP32_DEV) || defined(ARDUINO_ESP32S3_DEV)
constexpr size_t RX_BUFFER = 256, TX_BUFFER = 128;
#elif defined(ARDUINO_RASPBERRY_PI_PICO)
constexpr size_t RX_BUFFER = 32, TX_BUFFER = 32;
#else
constexpr size_t RX_BUFFER = 64, TX_BUFFER = 40;
#endif
inline uint64_t nowNs() { return uint64_t(nowUs) * 1000; }

class Uart {
  struct Item {
    uint64_t time;
    byte value;
    uint32_t baud;
  };
  std::deque<Item> toHost;
  uint64_t toHostFree = 0, toModuleFree = 0;

 protected:
  std::deque<Item> arriving;
  static uint64_t byteNs(uint32_t baud) { return 10000000000ull / max(baud, uint32_t(300)); }
  void answerAt(uint64_t start, byte value, uint32_t baud) {
    toHostFree = max(toHostFree, start) + byteNs(baud);
    toHost.push_back({toHostFree, value, baud});
  }
  void answer(byte value, uint32_t baud, uint64_t delay = 0) {
    answerAt(nowNs() + delay, value, baud);
  }
  uint64_t lineFree() const { return toHostFree; }

 public:
  size_t rxSize = RX_BUFFER, txSize = TX_BUFFER;
  uint32_t hostBaud = 0, lost = 0, wrongSpeed = 0;
  virtual ~Uart() = default;
  virtual void update() {}
  virtual void taken(byte) {}

  // Everything that reached the port by now enters its receive buffer.
  void deliver(std::deque<byte> &rx, uint32_t baud) {
    update();
    while (!toHost.empty() && toHost.front().time <= nowNs()) {
      const Item item = toHost.front();
      toHost.pop_front();
      if (!baud) continue;
      if (rx.size() >= rxSize) {
        if (launched) ++lost;
      } else {
        wrongSpeed += launched && item.baud != baud;
        rx.push_back(item.baud == baud ? item.value : byte(item.value ^ 0xa5) | 0x80);
      }
    }
  }
  size_t waiting(uint32_t baud) const {
    const uint64_t now = nowNs();
    return toModuleFree <= now ? 0 : size_t((toModuleFree - now - 1) / byteNs(baud) + 1);
  }
  size_t room(uint32_t baud) const {
    const size_t used = waiting(baud);
    return used >= txSize ? 0 : txSize - used;
  }
  void drainTo(size_t count, uint32_t baud) {
    const size_t used = waiting(baud);
    if (used > count) spend(uint32_t((used - count) * byteNs(baud) / 1000 + 1));
  }
  void send(byte value, uint32_t baud) {
    drainTo(txSize - 1, baud); // A full buffer blocks write().
    toModuleFree = max(toModuleFree, nowNs()) + byteNs(baud);
    arriving.push_back({toModuleFree, value, baud});
  }
};

// u-blox receivers with the NMEA output they ship with.
class GpsModule : public Uart {
  uint64_t next = 0;
  std::string line;
  byte previous = 0;

  void sentence(const std::string &fields) {
    const std::string body = talker + fields;
    unsigned sum = 0;
    for (char c : body) sum ^= byte(c);
    char tail[8];
    std::snprintf(tail, sizeof(tail), "*%02X\r\n", sum);
    for (char c : "$" + body + tail) answer(byte(c), baud);
    if (launched) ++sent;
  }
  static std::string text(const char *format, double value) {
    char buf[40];
    std::snprintf(buf, sizeof(buf), format, value);
    return buf;
  }
  // Degrees and minutes with the five decimals of the receiver's NMEA output.
  static std::string angle(double value, int width, const char *sides) {
    const double total = std::round(std::fabs(value) * 6000000) / 100000;
    const int whole = int(total / 60);
    char buf[40];
    std::snprintf(buf, sizeof(buf), "%0*d%08.5f,%c", width, whole, total - whole * 60,
                  sides[value < 0]);
    return buf;
  }
  void report() {
    const time_t seconds = time_t(start + nowUs / 1000000);
    const std::tm *utc = std::gmtime(&seconds);
    char clock[16], date[16];
    std::strftime(date, sizeof(date), "%d%m%y", utc);
    std::strftime(clock, sizeof(clock), "%H%M%S", utc);
    const std::string time = clock + text(".%02.0f", double(nowUs / 10000 % 100));
    // NMEA 4.1 added the navigation status and the system of the satellites.
    const std::string status = modern ? ",V" : "", system = modern ? ",1" : "";
    if (!fixed) {
      sentence("RMC," + time + ",V,,,,,,," + date + ",,,N" + status);
      sentence("VTG,,,,,,,,,N");
      sentence("GGA," + time + ",,,,,0,00,99.99,,,,,,");
      sentence("GSA,A,1,,,,,,,,,,,,,99.99,99.99,99.99" + system);
      sentence("GLL,,,,," + time + ",V,N");
      return;
    }
    const std::string place = angle(latitude, 2, "NS") + "," + angle(longitude, 3, "EW");
    const double speed = std::hypot(east, north);
    const std::string course =
        speed < 0.5 ? "" : text("%.2f", std::fmod(std::atan2(east, north) * 57.29577951308232 + 360, 360));
    const std::string knots = text("%.3f", speed * 1.9438444924406);
    sentence("RMC," + time + ",A," + place + "," + knots + "," + course + "," + date + ",,,A" +
             status);
    sentence("VTG," + course + ",T,,M," + knots + ",N," + text("%.3f", speed * 3.6) + ",K,A");
    sentence("GGA," + time + "," + place + ",1,12,0.80," + text("%.1f", altitude) + ",M,0.0,M,,");
    sentence("GSA,A,3,01,02,03,04,05,06,07,08,09,10,11,12,1.20,0.80,0.90" + system);
    sentence("GLL," + place + "," + time + ",A,A");
  }

 public:
  std::string talker = "GN";
  bool modern = true;
  uint64_t period = 200000000; // 5 Hz
  uint32_t baud = 115200, sent = 0, read = 0, ubx = 0;
  int64_t start = 0;
  double latitude = 0, longitude = 0, altitude = 0, east = 0, north = 0;
  bool fixed = true;

  void setModel(const std::string &name) {
    if (name == "m10") return;
    period = 1000000000;
    modern = name == "m9n";
    if (name == "neo6m") talker = "GP";
  }
  void tick() {
    if (nowNs() >= next) {
      next += period;
      report();
    }
    update();
  }
  void update() override {
    while (!arriving.empty() && arriving.front().time <= nowNs()) {
      const byte value = arriving.front().value;
      if (previous == 0xb5 && value == 0x62) ++ubx;
      previous = value;
      arriving.pop_front();
    }
  }
  // Counts the sentences that the sketch received whole.
  void taken(byte value) override {
    if (value == '$') line.clear();
    line += char(value);
    if (value != '\n' || line[0] != '$') {
      if (line.size() > 100) line.clear();
      return;
    }
    const size_t star = line.rfind('*');
    unsigned sum = 0;
    if (star != std::string::npos) {
      for (size_t i = 1; i < star; ++i) sum ^= byte(line[i]);
      if (launched && std::strtoul(line.c_str() + star + 1, nullptr, 16) == sum) ++read;
    }
    line.clear();
  }
};

inline GpsModule gps;
inline std::array<Uart *, 9> wired{};
} // namespace uarc
