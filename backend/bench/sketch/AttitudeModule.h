#pragma once
// E2BOX EBIMU-9DOFV4 attitude sensor, after its manual rev 1.1. The attitude is
// exact: the errors of the module's own filter are not modelled.
#include "SerialModules.h"

namespace uarc {
class AttitudeModule : public Uart {
  static constexpr uint32_t RATES[] = {9600,   19200,  38400,  57600,
                                       115200, 230400, 460800, 921600};
  static constexpr uint64_t NEVER = ~uint64_t(0), PAUSE = 500000000;
  struct Setup {
    int period = 10, code = 1, format = 1, gyro = 0, accel = 0, magnet = 0, distance = 0,
        temperature = 0, gyroRange = 4, accelRange = 4, autostart = 1;
    uint32_t baud = 115200;
  } setup;
  struct Value {
    double value;
    int decimals;
    double scale;
  };
  std::deque<std::string> frames;
  std::string command, seen;
  uint64_t next = 0;
  bool active = true, listening = false, calibrating = false, online = true;

  bool streaming() const {
    return online && active && setup.period && !listening && !calibrating;
  }
  static double limited(double value, int range, double lowest) {
    const double most = lowest * (1 << (range - 1));
    return min(max(value, -most), most);
  }
  std::vector<Value> values() {
    std::vector<Value> out;
    auto add = [&](const std::array<double, 3> &v, int decimals, double scale) {
      for (double x : v) out.push_back({x, decimals, scale});
    };
    // The angles follow aerospace axes: X forward, Y right, Z down.
    double r[3][3];
    for (int i = 0; i < 3; ++i)
      for (int j = 0; j < 3; ++j) r[i][j] = (!i == !j ? 1 : -1) * axes[i][j];
    if (setup.format == 1) {
      add({std::atan2(r[2][1], r[2][2]) * RAD_TO_DEG,
           std::asin(min(max(-r[2][0], -1.0), 1.0)) * RAD_TO_DEG,
           std::atan2(r[1][0], r[0][0]) * RAD_TO_DEG},
          2, 100);
    } else {
      // Take the largest component first so that no divisor is near zero.
      const double squares[] = {r[0][0] + r[1][1] + r[2][2], r[0][0] - r[1][1] - r[2][2],
                                r[1][1] - r[0][0] - r[2][2], r[2][2] - r[0][0] - r[1][1]};
      const int top = int(std::max_element(squares, squares + 4) - squares);
      const double big = std::sqrt(1 + squares[top]) / 2, k = 0.25 / big;
      const double a = (r[2][1] - r[1][2]) * k, b = (r[0][2] - r[2][0]) * k,
                   c = (r[1][0] - r[0][1]) * k, d = (r[1][0] + r[0][1]) * k,
                   e = (r[0][2] + r[2][0]) * k, f = (r[2][1] + r[1][2]) * k;
      const double q[4][4] = {{big, a, b, c}, {a, big, d, e}, {b, d, big, f}, {c, e, f, big}};
      const double sign = q[top][0] < 0 ? -1 : 1;
      for (int i : {3, 2, 1, 0}) out.push_back({sign * q[top][i], 4, 10000});
      if (launched) ++quaternions;
    }
    std::array<double, 3> v{};
    if (setup.gyro) {
      for (int i = 0; i < 3; ++i) v[i] = limited(rates[i], setup.gyroRange, 250);
      add(v, 2, 10);
    }
    if (setup.accel) {
      for (int i = 0; i < 3; ++i) v[i] = limited(force[i], setup.accelRange, 2);
      if (setup.accel == 2)
        for (int i = 0; i < 3; ++i) v[i] -= axes[2][i];
      if (setup.accel == 3) {
        const auto f = v;
        for (int i = 0; i < 3; ++i)
          v[i] = axes[i][0] * f[0] + axes[i][1] * f[1] + axes[i][2] * f[2] - (i == 2);
      }
      if (setup.accel > 3) v = {};
      add(v, 3, 1000);
    }
    if (setup.magnet) add({}, 1, 10);
    if (setup.distance) add({}, 3, 1000);
    if (setup.temperature) out.push_back({25, 1, 10});
    if (launched && (setup.accel > 3 || setup.magnet || setup.distance)) ++zeroed;
    return out;
  }
  void emit(uint64_t at) {
    std::string frame;
    if (setup.code == 1) {
      char buf[32];
      for (const auto &v : values()) {
        std::snprintf(buf, sizeof(buf), "%c%.*f", frame.empty() ? '*' : ',', v.decimals, v.value);
        frame += buf;
      }
      frame += "\r\n";
    } else {
      frame = "\x55\x55";
      for (const auto &v : values()) {
        const long n = min(max(std::lround(v.value * v.scale), -32768l), 32767l);
        frame += char(n >> 8 & 0xff);
        frame += char(n & 0xff);
      }
      unsigned sum = 0;
      for (char c : frame) sum += byte(c);
      frame += char(sum >> 8 & 0xff);
      frame += char(sum & 0xff);
    }
    for (char c : frame) answerAt(at, byte(c), setup.baud);
    frames.push_back(frame);
    if (frames.size() > 256) frames.pop_front();
    if (launched) ++sent;
  }
  // Returns the answer. Some commands go on until the next '>'.
  std::string execute(const std::string &text) {
    const size_t split = min(text.find_first_not_of("abcdefghijklmnopqrstuvwxyz_+"), text.size());
    const std::string name = text.substr(0, split), data = text.substr(split);
    const bool numeric = !data.empty() && data.find_first_not_of("0123456789") == std::string::npos &&
                         data.size() < 6;
    const int value = numeric ? std::stoi(data) : -1;
    const struct {
      const char *name;
      int &field;
      int low, high;
    } fields[] = {
        {"sor", setup.period, 0, 1000},    {"soc", setup.code, 1, 2},
        {"sof", setup.format, 1, 2},       {"sog", setup.gyro, 0, 1},
        {"soa", setup.accel, 0, 5},        {"som", setup.magnet, 0, 1},
        {"sod", setup.distance, 0, 2},     {"sot", setup.temperature, 0, 1},
        {"ssg", setup.gyroRange, 1, 4},    {"ssa", setup.accelRange, 1, 4},
        {"pons", setup.autostart, 0, 1},
    };
    for (const auto &f : fields)
      if (name == f.name) {
        if (value < f.low || value > f.high) return "<er>";
        f.field = value;
        return "<ok>";
      }
    auto among = [&](std::initializer_list<const char *> names) {
      return std::find(names.begin(), names.end(), name) != names.end();
    };
    // Filters and calibration change nothing here, as the attitude is exact.
    if (among({"sem", "lpf", "lpfg", "lpfa", "sff", "sffa", "sffm", "raa_l", "raa_t", "rha_l",
               "rha_t", "agc_e", "agc_t", "agc_d", "posf_sl", "posf_st", "posf_sr", "posf_ar"}))
      return data.empty() ? "<er>" : "<ok>";
    if (name == "sb" && value >= 1 && value <= 8) {
      setup.baud = RATES[value - 1];
      return "<ok>";
    }
    if (!data.empty()) return "<er>";
    if (among({"cg", "cas", "posz", "cmco"})) return "<ok>";
    if (name == "cmo") {
      ++offsets;
      return "<ok>";
    }
    if (among({"caf", "cmf", "cnxy", "cnz", "+cnxy", "+cnz", "cfg"})) {
      calibrating = true;
      return "";
    }
    if (name == "start" || name == "stop") {
      active = name == "start";
      return "<ok>";
    }
    if (name == "lf") {
      setup = Setup{};
      return "<ok>";
    }
    if (name == "reset") {
      active = setup.autostart;
      return "";
    }
    return name == "ver" ? "<imu9dofv400>" : "<er>";
  }
  void reply(const std::string &text, uint64_t at, uint32_t rate) {
    for (char c : text) answerAt(at, byte(c), rate);
    next = max(at, lineFree()) + PAUSE; // The manual shows "about 500ms" before new data.
  }
  void accept(byte value, uint64_t at) {
    const uint32_t rate = setup.baud; // A new speed starts after the answer.
    if (calibrating) {
      if (value != '>') return;
      calibrating = false;
      reply("<ok>", at, rate);
    } else if (value == '<') {
      listening = true;
      command.clear();
    } else if (listening && value == '>') {
      listening = false;
      const std::string text = execute(command);
      if (text == "<er>") ++rejected;
      reply(text, at, rate);
    } else if (listening) {
      if (command.size() < 32) command += char(value);
    } else if (value == '*' && !setup.period && active) {
      emit(at);
    }
  }
  // Commands and data leave in the order of their time.
  void advance(uint64_t limit) {
    for (;;) {
      const uint64_t byteAt = arriving.empty() ? NEVER : arriving.front().time;
      const uint64_t lineAt = streaming() ? max(next, lineFree()) : NEVER;
      if (min(byteAt, lineAt) > limit) return;
      if (byteAt <= lineAt) {
        const auto item = arriving.front();
        arriving.pop_front();
        if (online && item.baud == setup.baud) accept(item.value, item.time);
      } else {
        emit(lineAt);
        next = lineAt + uint64_t(setup.period) * 1000000;
      }
    }
  }

 public:
  // Sensor axes seen from South, East and Up. All zero angles mean that X points
  // to the south and Y to the east, as the manual draws its compass.
  double axes[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
  std::array<double, 3> force{0, 0, 1}, rates{};
  uint32_t sent = 0, read = 0, total = 0, zeroed = 0, quaternions = 0, offsets = 0, rejected = 0;

  uint32_t speed() const { return setup.baud; }
  /** Settings that the module already keeps in its own memory. */
  void configure(uint32_t baud, const std::string &commands) {
    setup.baud = baud;
    for (size_t at = 0, end; (end = commands.find('>', at)) != std::string::npos; at = end + 1)
      if (execute(commands.substr(at + 1, end - at - 1)) == "<er>") ++rejected;
    calibrating = false;
    active = setup.autostart;
  }
  /** Everything before this moment still carries the previous sample. */
  void before() {
    if (nowNs()) advance(nowNs() - 1);
  }
  void setOnline(bool value) {
    if (value && !online) next = nowNs();
    online = value;
  }
  void update() override { advance(nowNs()); }
  /** Counts the frames that the sketch received whole. */
  void taken(byte value) override {
    seen += char(value);
    if (seen.size() > 512) seen.erase(0, 256);
    for (size_t i = 0; i < frames.size(); ++i) {
      const std::string &frame = frames[i];
      if (seen.size() < frame.size() ||
          seen.compare(seen.size() - frame.size(), frame.size(), frame))
        continue;
      frames.erase(frames.begin(), frames.begin() + long(i) + 1);
      seen.clear();
      ++total;
      if (launched) ++read;
      return;
    }
  }
};
inline AttitudeModule attitude;
} // namespace uarc
