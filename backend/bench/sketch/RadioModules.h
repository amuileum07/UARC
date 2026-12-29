#pragma once
// Radios on a sketch's serial ports. A packet that leaves one becomes a frame, which
// the simulator hands to the other board when the two are within range. Each radio
// then compares its own channel, speed, network, key and address with the frame.
#include "SerialModules.h"
#include <map>

namespace uarc {
enum Family : uint8_t { E220 = 1, E22, E32, HC12, SIK, XBEE, WIFI, RYLR998 };
enum FrameFlag : uint8_t { SHORT_ADDRESS = 1, ACK = 2, BEACON = 4, UDP = 8, JOIN = 16 };
struct AirFrame {
  uint8_t family = 0;
  int8_t power = 0; // dBm
  uint8_t flags = 0, id = 0;
  uint16_t size = 0, network = 0, key = 0, from16 = 0;
  uint32_t channel = 0, rate = 0;
  uint32_t startUs = 0, endUs = 0; // On the clock of the whole flight.
  int32_t rssi = 0;                // dBm at the receiver
  uint64_t from = 0, to = 0;
};
static_assert(sizeof(AirFrame) == 48, "Unexpected frame ABI");
struct Packet {
  AirFrame frame;
  std::string data;
};
struct AirStats {
  uint32_t baud = 0, bytes = 0, packets = 0, lost = 0, garbled = 0, asleep = 0;
  // Received packets, then the ones refused, by reason.
  uint32_t heard = 0, heardBytes = 0, unread = 0, family = 0, channel = 0, rate = 0, network = 0,
           key = 0, address = 0, busy = 0, deaf = 0, acked = 0, failed = 0,
           wrongSpeed = 0, taken = 0;
};
inline std::vector<Packet> airOut;
inline uint64_t epochUs = 0; // Flight time at which this board started.
inline uint32_t flightUs(uint64_t ns) { return uint32_t(epochUs + ns / 1000); }
inline uint16_t hash16(const void *data, size_t n) {
  uint16_t crc = 0xffff;
  for (auto p = static_cast<const uint8_t *>(data); n--; ++p) {
    crc ^= *p;
    for (int i = 0; i < 8; ++i) crc = uint16_t(crc & 1 ? crc >> 1 ^ 0xa001 : crc >> 1);
  }
  return crc ? crc : 1;
}

using Settings = std::map<std::string, std::string>;
inline Settings readSettings(const char *text) {
  Settings out;
  std::istringstream in(text);
  for (std::string item; std::getline(in, item, ';');) {
    const size_t at = item.find('=');
    if (at != std::string::npos) out[item.substr(0, at)] = item.substr(at + 1);
  }
  return out;
}
inline int64_t setting(const Settings &from, const char *name, int64_t fallback) {
  const auto found = from.find(name);
  return found == from.end() || found->second.empty()
             ? fallback
             : int64_t(std::strtoull(found->second.c_str(), nullptr, 0));
}

class AirModule : public Uart {
  std::deque<std::pair<uint32_t, uint32_t>> sending; // When this radio itself was on air.

 protected:
  void transmit(AirFrame frame, const std::string &data, uint64_t startNs, uint64_t endNs) {
    frame.size = uint16_t(data.size());
    frame.startUs = flightUs(startNs);
    frame.endUs = flightUs(endNs);
    sending.push_back({frame.startUs, frame.endUs});
    if (sending.size() > 32) sending.pop_front();
    if (launched && !(frame.flags & ACK)) {
      ++stats.packets;
      stats.bytes += uint32_t(data.size());
    }
    airOut.push_back({frame, data});
  }
  // One antenna cannot hear while it transmits.
  bool talkedOver(const AirFrame &frame) const {
    for (const auto &[start, end] : sending)
      if (int32_t(frame.startUs - end) < 0 && int32_t(start - frame.endUs) < 0) return true;
    return false;
  }
  void took(const Packet &packet) {
    if (!launched) return;
    ++stats.heard;
    stats.heardBytes += uint32_t(packet.data.size());
  }
  static void refuse(uint32_t &reason) { reason += launched; }

 public:
  int m0 = -1, m1 = -1, aux = -1;
  AirStats stats;
  void taken(byte) override { stats.taken += launched; }
  virtual bool speaks(uint8_t family) const = 0;
  virtual void configure(const Settings &) = 0;
  virtual void receive(const Packet &) = 0;
  virtual bool ready() { return true; }
};

// Transparent modems whose radio is far slower than their serial port. The EBYTE
// parts differ in their registers and in the mode that opens them.
class RadioModule : public AirModule {
  Family model = E220;
  static constexpr uint32_t UART_RATES[] = {1200,  2400,  4800,  9600,
                                            19200, 38400, 57600, 115200};
  std::vector<byte> registers{0, 0, 0x62, 0, 0x17, 0, 0, 0};
  uint32_t fixedBaud = 57600; // The HC-12 and SiK radios have no mode pins.
  uint32_t fixedChannel = 1, fixedAir = 64000;
  uint16_t fixedNetwork = 0;
  int fixedPower = 20;
  std::vector<byte> command;
  std::string held;
  uint64_t airUntil = 0, lastByte = 0;
  int mode = 0;

  static int level(int pin, int fallback) {
    if (pin < 0) return fallback;
    const bool output = modes[pin] == OUTPUT || modes[pin] == 5;
    return output ? levels[pin] : 1; // Both pins have a weak pull-up in the module.
  }
  bool ebyte() const { return model != HC12 && model != SIK; }
  int setupMode() const { return model == E22 ? 2 : 3; }
  bool deaf() const { return mode == (model == E22 ? 3 : 2); }
  size_t speedAt() const { return model == E22 ? 3 : 2; }
  size_t channelAt() const { return model == E22 ? 5 : model == E32 ? 3 : 4; }
  uint32_t rate() const {
    if (!ebyte()) return fixedBaud;
    if (mode == setupMode()) return 9600;
    return UART_RATES[model == E32 ? registers[2] >> 3 & 7 : registers[speedAt()] >> 5];
  }
  static constexpr uint32_t AIR_E220[] = {2400, 2400, 2400, 4800, 9600, 19200, 38400, 62500};
  static constexpr uint32_t AIR_E22[] = {300, 1200, 2400, 4800, 9600, 19200, 38400, 62500};
  uint32_t airRate() const {
    if (model == SIK) return fixedAir;
    if (model == HC12) // FU3 mode, set by the serial speed.
      return fixedBaud <= 2400 ? 5000 : fixedBaud <= 9600 ? 15000 : fixedBaud <= 38400 ? 58000 : 236000;
    if (model == E22) return AIR_E22[registers[3] & 7];
    if (model == E32) return AIR_E22[min(registers[2] & 7, 5)];
    return AIR_E220[registers[2] & 7];
  }
  size_t packetSize() const {
    constexpr size_t sizes[] = {200, 128, 64, 32};
    if (!ebyte()) return 64; // Assumed.
    if (model == E32) return 58;
    const byte code = registers[model == E22 ? 4 : 3] >> 6;
    return model == E22 && !code ? 240 : sizes[code];
  }
  // E220, HC-12 and SiK sizes are assumed.
  size_t capacity() const {
    return model == E220 ? 400 : model == E22 ? 1000 : model == SIK ? 1024 : 512;
  }
  bool fixedMode() const {
    if (!ebyte()) return false;
    return model == E32 ? registers[4] >> 7 : registers[model == E22 ? 6 : 5] >> 6 & 1;
  }
  uint16_t address() const { return ebyte() ? uint16_t(registers[0] << 8 | registers[1]) : 0; }
  uint32_t channel() const { return ebyte() ? registers[channelAt()] : fixedChannel; }
  uint16_t network() const { return model == E22 ? registers[2] : fixedNetwork; }
  uint16_t key() const {
    if (!ebyte() || model == E32) return 0;
    const size_t at = registers.size() - 2;
    return uint16_t(registers[at] << 8 | registers[at + 1]);
  }
  int power() const {
    if (!ebyte()) return fixedPower;
    constexpr int e22[] = {22, 17, 13, 10}, e32[] = {20, 17, 14, 10};
    if (model == E32) return e32[registers[4] & 3];
    return e22[registers[model == E22 ? 4 : 3] & 3];
  }
  // Common libraries clear the port for 20 ms after a register write, so the
  // module must answer later than that. The exact delay is an assumption.
  void reply(const std::vector<byte> &data, bool stored = false) {
    for (byte b : data) answer(b, 9600, stored ? 50000000 : 0);
  }
  // The E32 repeats a read command three times and always writes every register.
  void setRegistersE32(byte value) {
    command.push_back(value);
    const byte head = command[0];
    const bool write = head == 0xc0 || head == 0xc2, read = head == 0xc1;
    if (!write && !read) {
      command.clear();
      if (launched) ++stats.asleep;
      return;
    }
    if (command.size() < (write ? 6 : 3)) return;
    if (write) std::copy(command.begin() + 1, command.end(), registers.begin());
    command.clear();
    std::vector<byte> out{byte(write ? head : 0xc0)};
    out.insert(out.end(), registers.begin(), registers.end());
    reply(out, write);
  }
  void setRegisters(byte value) {
    if (model == E32) return setRegistersE32(value);
    command.push_back(value);
    const byte head = command[0];
    if (head < 0xc0 || head > 0xc2) {
      command.clear();
      if (launched) ++stats.asleep;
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
    // The last two registers hold the key and are write only.
    for (size_t i = at; i < at + count; ++i)
      out.push_back(i + 2 < registers.size() ? registers[i] : 0);
    command.clear();
    reply(out, head != 0xc1);
  }
  void accept(byte value, uint32_t baud) {
    if (baud != rate()) {
      if (launched) ++stats.garbled;
    } else if (ebyte() && mode == setupMode()) {
      setRegisters(value);
    } else if (ebyte() && deaf()) {
      if (launched) ++stats.asleep;
    } else if (held.size() >= capacity()) {
      if (launched) ++stats.lost;
    } else {
      held += char(value);
    }
  }
  void emit(std::string data, uint64_t start) {
    AirFrame frame;
    frame.family = model;
    frame.power = int8_t(power());
    frame.channel = channel();
    frame.rate = airRate();
    frame.network = network();
    frame.key = key();
    frame.from = frame.to = address();
    if (fixedMode()) { // Each packet starts with the address and channel to call.
      if (data.size() < 4) return;
      frame.to = byte(data[0]) << 8 | byte(data[1]);
      frame.channel = byte(data[2]);
      data.erase(0, 3);
    }
    transmit(frame, data, start, airUntil);
  }

 public:
  bool speaks(uint8_t family) const override { return family == model; }
  void configure(const Settings &from) override {
    const std::string name = from.count("model") ? from.at("model") : "e220";
    if (name == "e22") {
      model = E22;
      registers = {0, 0, 0, 0x62, 0, 18, 3, 0, 0}; // Channel 18 is 868.125 MHz.
    } else if (name == "e32") {
      model = E32;
      registers = {0, 0, 0x1a, 0x17, 0x44};
    } else if (name == "hc12") {
      model = HC12;
    } else if (name == "sik") {
      model = SIK;
      fixedNetwork = 25;
      fixedChannel = 0; // It hops over the whole band.
    }
    fixedBaud = uint32_t(setting(from, "baud", 9600));
    fixedChannel = uint32_t(setting(from, "channel", fixedChannel));
    fixedNetwork = uint16_t(setting(from, "network", fixedNetwork));
    fixedAir = uint32_t(setting(from, "air", fixedAir));
    fixedPower = int(setting(from, "power", fixedPower));
    if (!ebyte()) return;
    byte &speed = registers[speedAt()];
    for (byte code = 0; code < 8; ++code)
      if (UART_RATES[code] == fixedBaud)
        speed = model == E32 ? byte(code << 3 | (speed & 0xc7)) : byte(code << 5 | (speed & 31));
    const uint32_t air = uint32_t(setting(from, "air", 0));
    for (byte code = 8; code-- > 0;)
      if ((model == E220 ? AIR_E220 : AIR_E22)[code] == air) speed = byte((speed & ~7) | code);
    const int address = int(setting(from, "address", 0)), secret = int(setting(from, "key", 0));
    registers[0] = byte(address >> 8);
    registers[1] = byte(address);
    registers[channelAt()] = byte(setting(from, "channel", registers[channelAt()]));
    if (model == E22) registers[2] = byte(setting(from, "network", 0));
    if (model != E32) {
      registers[registers.size() - 2] = byte(secret >> 8);
      registers.back() = byte(secret);
    }
    const bool fixed = setting(from, "fixed", 0);
    if (fixed) registers[model == E32 ? 4 : model == E22 ? 6 : 5] |= model == E32 ? 0x80 : 0x40;
  }
  void update() override {
    const size_t packet = packetSize();
    for (;;) {
      const uint64_t none = ~uint64_t(0);
      const uint64_t byteAt = arriving.empty() ? none : arriving.front().time;
      // A packet leaves when it is full or the port falls silent for three bytes.
      const uint64_t airAt =
          held.empty() ? none
                       : max(airUntil, held.size() >= packet ? lastByte : lastByte + 3 * byteNs(rate()));
      if (min(byteAt, airAt) > nowNs()) break;
      if (byteAt <= airAt) {
        const auto item = arriving.front();
        arriving.pop_front();
        lastByte = item.time;
        accept(item.value, item.baud);
      } else {
        const size_t count = min(held.size(), packet);
        airUntil = airAt + count * 8000000000ull / airRate();
        emit(held.substr(0, count), airAt);
        held.erase(0, count);
      }
    }
    const int next = !ebyte() ? 0 : level(m0, 0) | level(m1, 0) << 1;
    if (next != mode) command.clear();
    mode = next;
  }
  void receive(const Packet &packet) override {
    update();
    const AirFrame &frame = packet.frame;
    if (frame.family != model) return refuse(stats.family);
    if (ebyte() && (mode == setupMode() || deaf())) return refuse(stats.deaf);
    if (frame.channel != channel()) return refuse(stats.channel);
    if (frame.rate != airRate()) return refuse(stats.rate);
    if (frame.network != network()) return refuse(stats.network);
    if (frame.key != key()) return refuse(stats.key);
    if (ebyte() && frame.to != address() && frame.to != 0xffff && address() != 0xffff)
      return refuse(stats.address);
    if (talkedOver(frame)) return refuse(stats.busy);
    took(packet);
    for (char c : packet.data) answer(byte(c), rate());
    const bool report = (model == E220 && registers[5] & 0x80) || (model == E22 && registers[6] & 0x80);
    if (report) answer(byte(256 + frame.rssi), rate());
  }
  bool ready() override {
    update();
    return held.empty() && nowNs() >= airUntil;
  }
};

// Digi XBee 3 with the 802.15.4 firmware: transparent mode, AT commands and API frames.
class XBeeModule : public AirModule {
  std::map<std::string, uint64_t> at{
      {"ID", 0x3332}, {"CH", 0xc}, {"DH", 0}, {"DL", 0},  {"MY", 0},  {"SH", 0}, {"SL", 0},
      {"AP", 0},      {"AO", 2},   {"BD", 3}, {"RO", 3},  {"PL", 4},  {"GT", 1000}, {"CT", 100},
      {"CE", 0},      {"EE", 0},   {"MM", 0}, {"RR", 10}, {"NP", 100}, {"VR", 0x2014}, {"HV", 0x4200}};
  uint16_t linkKey = 0;
  bool pro = true;
  std::string held, frame, command;
  bool commanding = false, inFrame = false, escaped = false;
  size_t expected = 0, counted = 0, pluses = 0;
  uint64_t lastByte = 0, airUntil = 0, commandUntil = 0, plusAt = 0;
  uint8_t nextId = 0;
  struct Waiting {
    uint8_t id, frameId;
    bool modern;
    uint64_t until;
  };
  std::deque<Waiting> waiting;
  static constexpr size_t PAYLOAD = 100, CAPACITY = 1000; // The capacity is assumed.

  uint32_t rate() const {
    constexpr uint32_t rates[] = {1200,  2400,  4800,   9600,   19200, 38400,
                                  57600, 115200, 230400, 460800, 921600};
    const uint64_t code = at.at("BD");
    return code < 11 ? rates[code] : uint32_t(code);
  }
  uint64_t serial() const { return at.at("SH") << 32 | at.at("SL"); }
  void say(const std::string &text) {
    for (char c : text) answer(byte(c), rate());
  }
  static bool reserved(byte b) { return b == 0x7e || b == 0x7d || b == 0x11 || b == 0x13; }
  void sendFrame(const std::string &body) {
    std::string wire;
    auto append = [&](byte b) {
      if (at["AP"] == 2 && reserved(b)) {
        wire += char(0x7d);
        b ^= 0x20;
      }
      wire += char(b);
    };
    append(byte(body.size() >> 8));
    append(byte(body.size()));
    byte sum = 0xff;
    for (char c : body) {
      sum = byte(sum - byte(c));
      append(byte(c));
    }
    append(sum);
    say(char(0x7e) + wire);
  }
  static std::string big(uint64_t value, int bytes) {
    std::string out;
    while (bytes--) out += char(value >> (8 * bytes));
    return out;
  }
  static uint64_t number(const std::string &text) {
    uint64_t value = 0;
    for (char c : text) value = value << 8 | byte(c);
    return value;
  }
  // Zero for a known command, else the module's own error code.
  int execute(const std::string &name, const uint64_t *value, uint64_t &result) {
    static const char *actions[] = {"WR", "AC", "FR", "RE", "CN"};
    for (const char *action : actions)
      if (name == action) return 0;
    if (!at.count(name)) return 2;
    if (value) {
      if (name == "SH" || name == "SL" || name == "NP" || name == "VR" || name == "HV") return 2;
      at[name] = *value;
    }
    result = at[name];
    return 0;
  }
  int power() const {
    constexpr int plain[] = {-5, -1, 2, 5, 8}, strong[] = {-5, 3, 8, 15, 19};
    const size_t level = min(size_t(at.at("PL")), size_t(4));
    return at.at("CH") == 0x1a ? min(pro ? strong[level] : plain[level], 8) : pro ? strong[level] : plain[level];
  }
  AirFrame header() const {
    AirFrame out;
    out.family = XBEE;
    out.power = int8_t(power());
    out.channel = uint32_t(at.at("CH"));
    out.rate = 250000;
    out.network = uint16_t(at.at("ID"));
    out.key = at.at("EE") ? linkKey : 0;
    out.from = serial();
    out.from16 = uint16_t(at.at("MY"));
    return out;
  }
  bool broadcast(uint64_t to) const { return to == 0xffff; }
  // Headers, checks and the random back-off add about 3 ms to each packet.
  uint8_t launch(uint64_t to, bool brief, const std::string &data) {
    AirFrame out = header();
    out.to = to;
    out.flags = brief ? SHORT_ADDRESS : 0;
    out.id = ++nextId;
    const uint64_t start = max(airUntil, nowNs());
    airUntil = start + 3000000 + data.size() * 8000000000ull / 250000;
    transmit(out, data, start, airUntil);
    return out.id;
  }
  void process() {
    const byte op = byte(frame[0]);
    if ((op == 0x08 || op == 0x09) && frame.size() >= 4) {
      const std::string name = frame.substr(2, 2), text = frame.substr(4);
      const uint64_t value = number(text);
      uint64_t result = 0;
      const int code = execute(name, text.empty() ? nullptr : &value, result);
      if (!frame[1]) return;
      std::string body = char(0x88) + frame.substr(1, 3) + char(code);
      if (!code && text.empty()) {
        const bool wide = name == "SH" || name == "SL" || name == "DH" || name == "DL";
        const bool narrow = name == "AP" || name == "AO" || name == "CH" || name == "PL" || name == "CE";
        body += big(result, wide ? 4 : narrow ? 1 : 2);
      }
      return sendFrame(body);
    }
    const bool modern = op == 0x10, brief = op == 1;
    const size_t start = modern ? 14 : brief ? 5 : 11;
    if ((!modern && op > 1) || frame.size() < start) {
      if (launched) ++stats.asleep;
      return;
    }
    const uint8_t id = byte(frame[1]);
    uint64_t to = brief ? number(frame.substr(2, 2)) : number(frame.substr(2, 8));
    bool shortened = brief;
    if (modern && to == ~uint64_t(0)) { // Unknown: the 16-bit field holds the address.
      to = number(frame.substr(10, 2));
      shortened = true;
    }
    const std::string data = frame.substr(start);
    if (data.empty() || data.size() > size_t(at["NP"]) + 14) {
      if (id) finish(id, modern, 0x74);
      if (launched) ++stats.lost;
      return;
    }
    const uint8_t packet = launch(to, shortened && !broadcast(to), data);
    if (broadcast(to)) {
      if (id) finish(id, modern, 0);
    } else {
      waiting.push_back({packet, id, modern, airUntil + 60000000});
    }
  }
  void finish(uint8_t id, bool modern, byte code) {
    if (modern)
      sendFrame(std::string("\x8b", 1) + char(id) + "\xff\xfe" + char(0) + char(code) + char(0));
    else
      sendFrame(std::string("\x89", 1) + char(id) + char(code));
  }
  void line() {
    commandUntil = nowNs() + at["CT"] * 100000000ull;
    std::string text;
    for (char c : command) text += char(std::toupper(byte(c)));
    command.clear();
    if (text.empty()) return;
    std::istringstream items(text.rfind("AT", 0) == 0 ? text.substr(2) : "?");
    if (text == "AT") return say("OK\r");
    std::string answerText;
    for (std::string item; std::getline(items, item, ',');) {
      const std::string name = item.substr(0, 2);
      std::string digits = item.size() > 2 ? item.substr(2) : "";
      digits.erase(std::remove(digits.begin(), digits.end(), ' '), digits.end());
      const uint64_t value = std::strtoull(digits.c_str(), nullptr, 16);
      uint64_t result = 0;
      const uint32_t before = rate();
      const int code = execute(name, digits.empty() ? nullptr : &value, result);
      if (code) return say("ERROR\r");
      const uint64_t after = at["BD"];
      if (rate() != before) { // The answer still leaves at the old speed.
        for (char c : std::string("OK\r")) answer(byte(c), before);
        at["BD"] = after;
        continue;
      }
      if (digits.empty() && at.count(name)) {
        std::ostringstream out;
        out << std::uppercase << std::hex << result;
        answerText += out.str() + "\r";
      } else {
        answerText += "OK\r";
      }
      if (name == "CN") commanding = false;
    }
    say(answerText);
  }
  void accept(byte b, uint64_t time) {
    const bool quiet = time - lastByte >= at["GT"] * 1000000ull;
    if (commanding) {
      if (b == '\r')
        line();
      else if (b != '\n')
        command += char(b);
      return;
    }
    if (at["AP"] == 0) {
      pluses = b != '+' ? 0 : quiet ? 1 : pluses ? pluses + 1 : 0;
      if (pluses == 3) plusAt = time;
      if (held.size() >= CAPACITY) {
        if (launched) ++stats.lost;
      } else {
        held += char(b);
      }
      return;
    }
    if (b == 0x7e && (!inFrame || at["AP"] == 2)) {
      inFrame = true;
      escaped = false;
      expected = counted = 0;
      frame.clear();
      return;
    }
    if (!inFrame) {
      if (launched) ++stats.asleep; // Plain text is not a frame.
      return;
    }
    if (at["AP"] == 2) {
      if (escaped) {
        b ^= 0x20;
        escaped = false;
      } else if (b == 0x7d) {
        escaped = true;
        return;
      }
    }
    if (counted < 2) {
      expected = expected << 8 | b;
      if (++counted == 2 && (!expected || expected > 512)) inFrame = false;
      return;
    }
    if (frame.size() < expected) {
      frame += char(b);
      return;
    }
    inFrame = false;
    for (char c : frame) b = byte(b + byte(c));
    if (b != 0xff) {
      if (launched) ++stats.garbled;
      return;
    }
    process();
  }

 public:
  bool speaks(uint8_t family) const override { return family == XBEE; }
  void configure(const Settings &from) override {
    pro = setting(from, "pro", 1);
    const uint64_t own = uint64_t(setting(from, "serial", 0x0013a20040000001));
    at["SH"] = own >> 32;
    at["SL"] = own & 0xffffffff;
    const uint64_t to = uint64_t(setting(from, "to", 0));
    at["DH"] = to >> 32;
    at["DL"] = to & 0xffffffff;
    at["ID"] = uint64_t(setting(from, "network", 0x3332));
    at["CH"] = uint64_t(setting(from, "channel", 0xc));
    at["MY"] = uint64_t(setting(from, "address", 0));
    at["AP"] = uint64_t(setting(from, "api", 0));
    at["AO"] = uint64_t(setting(from, "output", 2));
    linkKey = uint16_t(setting(from, "key", 0));
    at["EE"] = linkKey != 0;
    const uint32_t baud = uint32_t(setting(from, "baud", 9600));
    for (uint64_t code = 0; code < 11; ++code) {
      at["BD"] = code;
      if (rate() == baud) return;
    }
    at["BD"] = baud;
  }
  void update() override {
    while (!arriving.empty() && arriving.front().time <= nowNs()) {
      const auto item = arriving.front();
      arriving.pop_front();
      if (item.baud != rate()) {
        if (launched) ++stats.garbled;
        continue;
      }
      accept(item.value, item.time);
      lastByte = item.time;
    }
    const uint64_t now = nowNs(), silent = now - min(lastByte, now);
    if (pluses == 3 && now - plusAt >= at["GT"] * 1000000ull) {
      pluses = 0;
      held.erase(held.size() - min(held.size(), size_t(3)));
      commanding = true;
      commandUntil = now + at["CT"] * 100000000ull;
      say("OK\r");
    }
    if (commanding && now > commandUntil) commanding = false;
    while (!held.empty() && pluses != 3 && airUntil <= now &&
           (held.size() >= PAYLOAD || silent >= at["RO"] * byteNs(rate()))) {
      const std::string data = held.substr(0, PAYLOAD);
      held.erase(0, data.size());
      const uint64_t to = at["DH"] << 32 | at["DL"];
      const uint8_t id = launch(to, to < 0xffff, data);
      if (!broadcast(to)) waiting.push_back({id, 0, false, airUntil + 60000000});
    }
    while (!waiting.empty() && waiting.front().until <= now) {
      const Waiting lost = waiting.front();
      waiting.pop_front();
      if (launched) ++stats.failed;
      if (lost.frameId) finish(lost.frameId, lost.modern, 1);
    }
  }
  void receive(const Packet &packet) override {
    update();
    const AirFrame &in = packet.frame;
    if (in.family != XBEE) return refuse(stats.family);
    if (in.channel != at["CH"]) return refuse(stats.channel);
    if (in.network != at["ID"] && in.network != 0xffff) return refuse(stats.network);
    const bool everyone = broadcast(in.to) && !(in.flags & SHORT_ADDRESS);
    const bool mine = in.flags & SHORT_ADDRESS ? in.to == at["MY"] && at["MY"] < 0xfffe
                                               : in.to == serial();
    if (!mine && !everyone) {
      if (!(in.flags & ACK)) refuse(stats.address);
      return;
    }
    if (in.flags & ACK) {
      for (auto it = waiting.begin(); it != waiting.end(); ++it)
        if (it->id == in.id) {
          if (launched) ++stats.acked;
          if (it->frameId) finish(it->frameId, it->modern, 0);
          waiting.erase(it);
          break;
        }
      return;
    }
    if (mine) { // The radio itself confirms, even when it cannot read the data.
      AirFrame out = header();
      out.flags = ACK;
      out.id = in.id;
      out.to = in.from;
      transmit(out, "", nowNs(), nowNs() + 500000);
    }
    if (in.key != (at["EE"] ? linkKey : 0)) return refuse(stats.key);
    took(packet);
    if (at["AP"] == 0) {
      if (!commanding) say(packet.data);
      return;
    }
    // The sender names itself with MY, unless MY is 0xFFFE or more or it encrypts.
    const bool brief = in.from16 < 0xfffe && !in.key;
    const std::string level(1, char(-in.rssi)), options(1, char(everyone ? 2 : 0));
    if (at["AO"] == 2)
      sendFrame((brief ? "\x81" + big(in.from16, 2) : "\x80" + big(in.from, 8)) + level + options +
                packet.data);
    else
      sendFrame("\x90" + big(brief ? ~uint64_t(0) : in.from, 8) + big(brief ? in.from16 : 0xfffe, 2) + char(everyone ? 2 : 1) + packet.data);
  }
};

// Reyax RYLR998 LoRa module, driven by AT commands.
class RylrModule : public AirModule {
  uint32_t baud = 115200, address = 0, network = 18, band = 915000000, sf = 9, bw = 7, cr = 1,
           preamble = 12, crfop = 22;
  std::string password, text;
  uint64_t airUntil = 0;

  void say(const std::string &line) {
    for (char c : line + "\r\n") answer(byte(c), baud);
  }
  static std::vector<uint32_t> numbers(const std::string &list) {
    std::vector<uint32_t> out;
    std::istringstream in(list);
    for (std::string item; std::getline(in, item, ',');)
      out.push_back(uint32_t(std::strtoul(item.c_str(), nullptr, 10)));
    return out;
  }
  uint32_t width() const { return bw == 9 ? 500000 : bw == 8 ? 250000 : 125000; }
  // LoRa packet time after Semtech's formula, with an explicit header and a CRC.
  uint64_t airTime(size_t bytes) const {
    const double symbol = double(1u << sf) / width();
    const int slow = symbol > 0.016 ? 2 : 0;
    const double blocks = std::ceil((8.0 * (bytes + 8) - 4.0 * sf + 44) / (4.0 * (int(sf) - slow)));
    return uint64_t(1e9 * symbol * (preamble + 4.25 + 8 + max(blocks, 0.0) * (cr + 4)));
  }
  AirFrame header() const {
    AirFrame out;
    out.family = RYLR998;
    out.power = int8_t(crfop);
    out.channel = band / 1000;
    out.rate = sf * 1000 + width() / 1000;
    out.network = uint16_t(network);
    out.key = password.empty() ? 0 : hash16(password.data(), password.size());
    out.from = address;
    return out;
  }
  void execute(const std::string &line) {
    if (line == "AT") return say("+OK");
    if (line.rfind("AT+", 0) != 0) return say("+ERR=2");
    const size_t equals = line.find('=');
    const std::string name = line.substr(3, equals == std::string::npos ? std::string::npos : equals - 3);
    if (equals == std::string::npos) {
      if (name == "ADDRESS?") return say("+ADDRESS=" + std::to_string(address));
      if (name == "NETWORKID?") return say("+NETWORKID=" + std::to_string(network));
      if (name == "BAND?") return say("+BAND=" + std::to_string(band));
      if (name == "CRFOP?") return say("+CRFOP=" + std::to_string(crfop));
      if (name == "PARAMETER?")
        return say("+PARAMETER=" + std::to_string(sf) + "," + std::to_string(bw) + "," +
                   std::to_string(cr) + "," + std::to_string(preamble));
      if (name == "VER?") return say("+VER=RYLR998_UARC");
      if (name == "RESET") return say("+RESET"), say("+READY");
      return say("+ERR=4");
    }
    const std::string value = line.substr(equals + 1);
    const auto list = numbers(value);
    if (list.empty()) return say("+ERR=5");
    if (name == "SEND") {
      const size_t a = value.find(','), b = a == std::string::npos ? a : value.find(',', a + 1);
      if (b == std::string::npos) return say("+ERR=5");
      const std::string data = value.substr(b + 1);
      if (list[1] > 240) return say("+ERR=13");
      if (data.empty() || data.size() != list[1]) return say("+ERR=5");
      if (nowNs() < airUntil) {
        if (launched) stats.lost += uint32_t(data.size());
        return say("+ERR=17"); // The last packet is still on air.
      }
      AirFrame out = header();
      out.to = list[0];
      airUntil = nowNs() + airTime(data.size());
      transmit(out, data, nowNs(), airUntil);
      return say("+OK");
    }
    if (name == "ADDRESS" && list[0] <= 65535)
      address = list[0];
    else if (name == "NETWORKID" && list[0] <= 18)
      network = list[0];
    else if (name == "BAND")
      band = list[0];
    else if (name == "CRFOP" && list[0] <= 22)
      crfop = list[0];
    else if (name == "CPIN")
      password = value;
    else if (name == "PARAMETER" && list.size() == 4 && list[0] >= 5 && list[0] <= 11) {
      sf = list[0];
      bw = list[1];
      cr = list[2];
      preamble = list[3];
    } else if (name == "MODE") {
    } else if (name == "IPR") {
      say("+OK");
      baud = list[0];
      return;
    } else
      return say("+ERR=4");
    say("+OK");
  }

 public:
  bool speaks(uint8_t family) const override { return family == RYLR998; }
  void configure(const Settings &from) override {
    baud = uint32_t(setting(from, "baud", 115200));
    address = uint32_t(setting(from, "address", 0));
    network = uint32_t(setting(from, "network", 18));
    band = uint32_t(setting(from, "channel", 915000)) * 1000;
    if (const auto secret = setting(from, "key", 0)) password = std::to_string(secret);
  }
  void update() override {
    while (!arriving.empty() && arriving.front().time <= nowNs()) {
      const auto item = arriving.front();
      arriving.pop_front();
      if (item.baud != baud) {
        if (launched) ++stats.garbled;
      } else if (item.value != '\n') {
        if (text.size() < 300) text += char(item.value);
      } else {
        if (!text.empty() && text.back() == '\r') text.pop_back();
        const std::string line = text;
        text.clear();
        if (!line.empty()) execute(line);
      }
    }
  }
  void receive(const Packet &packet) override {
    update();
    const AirFrame &in = packet.frame, own = header();
    if (in.family != RYLR998) return refuse(stats.family);
    if (in.channel != own.channel) return refuse(stats.channel);
    if (in.rate != own.rate) return refuse(stats.rate);
    if (in.network != own.network) return refuse(stats.network);
    if (in.key != own.key) return refuse(stats.key);
    if (in.to && in.to != address) return refuse(stats.address);
    if (talkedOver(in)) return refuse(stats.busy);
    took(packet);
    // The signal-to-noise ratio is a round stand-in.
    say("+RCV=" + std::to_string(in.from) + "," + std::to_string(packet.data.size()) + "," +
        packet.data + "," + std::to_string(in.rssi) + ",10");
  }
};

inline std::vector<AirModule *> radios;
inline AirModule *makeRadio(const std::string &model) {
  if (model == "xbee3" || model == "xbee3pro") return new XBeeModule;
  if (model == "rylr998") return new RylrModule;
  return new RadioModule;
}
} // namespace uarc
