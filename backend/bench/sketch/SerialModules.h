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
  void answer(byte value, uint32_t baud, uint64_t delay = 0) {
    toHostFree = max(toHostFree, nowNs() + delay) + byteNs(baud);
    toHost.push_back({toHostFree, value, baud});
  }

 public:
  size_t rxSize = RX_BUFFER, txSize = TX_BUFFER;
  uint32_t hostBaud = 0, lost = 0;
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

// u-blox M10 receiver of the Holybro M10 GPS with its shipped NMEA output.
class GpsModule : public Uart {
  uint64_t next = 0;
  std::string line;
  byte previous = 0;

  void sentence(const std::string &body) {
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
    if (!fixed) {
      sentence("GNRMC," + time + ",V,,,,,,," + date + ",,,N,V");
      sentence("GNVTG,,,,,,,,,N");
      sentence("GNGGA," + time + ",,,,,0,00,99.99,,,,,,");
      sentence("GNGSA,A,1,,,,,,,,,,,,,99.99,99.99,99.99,1");
      sentence("GNGLL,,,,," + time + ",V,N");
      return;
    }
    const std::string place = angle(latitude, 2, "NS") + "," + angle(longitude, 3, "EW");
    const double speed = std::hypot(east, north);
    const std::string course =
        speed < 0.5 ? "" : text("%.2f", std::fmod(std::atan2(east, north) * 57.29577951308232 + 360, 360));
    const std::string knots = text("%.3f", speed * 1.9438444924406);
    sentence("GNRMC," + time + ",A," + place + "," + knots + "," + course + "," + date + ",,,A,V");
    sentence("GNVTG," + course + ",T,,M," + knots + ",N," + text("%.3f", speed * 3.6) + ",K,A");
    sentence("GNGGA," + time + "," + place + ",1,12,0.80," + text("%.1f", altitude) + ",M,0.0,M,,");
    sentence("GNGSA,A,3,01,02,03,04,05,06,07,08,09,10,11,12,1.20,0.80,0.90,1");
    sentence("GNGLL," + place + "," + time + ",A,A");
  }

 public:
  uint32_t baud = 115200, sent = 0, read = 0, ubx = 0;
  int64_t start = 0;
  double latitude = 0, longitude = 0, altitude = 0, east = 0, north = 0;
  bool fixed = true;

  void tick() {
    if (nowNs() >= next) {
      next += 200000000; // 5 Hz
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

// EBYTE E220: a transparent modem whose radio is far slower than its serial port.
class E220Module : public Uart {
  static constexpr size_t BUFFER = 400; // Assumed. The product page gives no size.
  static constexpr uint32_t UART_RATES[] = {1200,  2400,  4800,  9600,
                                            19200, 38400, 57600, 115200};
  std::array<byte, 8> registers{0, 0, 0x62, 0, 0x17, 0, 0, 0};
  std::vector<byte> command;
  size_t held = 0;
  uint64_t airUntil = 0, lastByte = 0;
  int mode = 0;

  static int level(int pin, int fallback) {
    if (pin < 0) return fallback;
    const bool output = modes[pin] == OUTPUT || modes[pin] == 5;
    return output ? levels[pin] : 1; // Both pins have a weak pull-up in the module.
  }
  uint32_t rate() const {
    return mode == 3 ? 9600 : UART_RATES[registers[2] >> 5];
  }
  // Common libraries clear the port for 20 ms after a register write, so the
  // module must answer later than that. The exact delay is an assumption.
  void reply(const std::vector<byte> &data, bool stored = false) {
    for (byte b : data) answer(b, 9600, stored ? 50000000 : 0);
  }
  void configure(byte value) {
    command.push_back(value);
    const byte head = command[0];
    if (head < 0xc0 || head > 0xc2) {
      command.clear();
      if (launched) ++asleep;
      reply({0xff, 0xff, 0xff});
      return;
    }
    if (command.size() < 3) return;
    const size_t at = command[1], count = command[2];
    if (!count || at + count > registers.size()) {
      command.clear();
      reply({0xff, 0xff, 0xff});
      return;
    }
    if (head != 0xc1) {
      if (command.size() < 3 + count) return;
      std::copy(command.begin() + 3, command.end(), registers.begin() + at);
    }
    std::vector<byte> out{0xc1, byte(at), byte(count)};
    // The key registers at 6 and 7 are write only.
    for (size_t i = at; i < at + count; ++i) out.push_back(i < 6 ? registers[i] : 0);
    command.clear();
    reply(out, head != 0xc1);
  }
  void accept(byte value, uint32_t baud) {
    if (baud != rate()) {
      if (launched) ++garbled;
    } else if (mode == 3) {
      configure(value);
    } else if (mode == 2) {
      if (launched) ++asleep;
    } else if (held >= BUFFER) {
      if (launched) ++lost;
    } else {
      ++held;
    }
  }

 public:
  int m0 = -1, m1 = -1, aux = -1;
  uint32_t bytes = 0, packets = 0, garbled = 0, asleep = 0;

  void setBaud(uint32_t baud) {
    for (byte code = 0; code < 8; ++code)
      if (UART_RATES[code] == baud) registers[2] = byte(code << 5 | (registers[2] & 31));
  }
  void update() override {
    constexpr uint32_t airRates[] = {2400, 2400, 2400, 4800, 9600, 19200, 38400, 62500};
    constexpr size_t sizes[] = {200, 128, 64, 32};
    const size_t packet = sizes[registers[3] >> 6];
    for (;;) {
      const uint64_t none = ~uint64_t(0);
      const uint64_t byteAt = arriving.empty() ? none : arriving.front().time;
      // A packet leaves when it is full or the port falls silent for three bytes.
      const uint64_t airAt =
          !held ? none : max(airUntil, held >= packet ? lastByte : lastByte + 3 * byteNs(rate()));
      if (min(byteAt, airAt) > nowNs()) break;
      if (byteAt <= airAt) {
        const auto item = arriving.front();
        arriving.pop_front();
        lastByte = item.time;
        accept(item.value, item.baud);
      } else {
        const size_t count = min(held, packet);
        held -= count;
        airUntil = airAt + count * 8000000000ull / airRates[registers[2] & 7];
        if (launched) {
          ++packets;
          bytes += uint32_t(count);
        }
      }
    }
    const int next = level(m0, 0) | level(m1, 0) << 1;
    if (next != mode) command.clear();
    mode = next;
  }
  bool ready() {
    update();
    return !held && nowNs() >= airUntil;
  }
};

inline GpsModule gps;
inline E220Module lora;
inline std::array<Uart *, 9> wired{};
} // namespace uarc
