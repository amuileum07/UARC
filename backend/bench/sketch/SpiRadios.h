#pragma once
// Radio chips on the SPI bus: Semtech SX1276 and SX1262, and Nordic nRF24L01+. Their
// channel, speed and addresses are whatever the sketch's library writes to the chip.
#include "LoRaDevices.h"

namespace uarc {
// The bytes that a stand-in for a chip sends or receives on air.
class SpiRadio : public AirModule, public SpiPeripheral {
  Timer alarm;

 protected:
  int cs = -1, irq = -1, irq2 = -1, reset = -1, busy = -1, ce = -1;
  // Lets the sketch's interrupt run as soon as the chip is done.
  void wakeAt(uint64_t ns) {
    auto &list = timers;
    list.erase(std::remove(list.begin(), list.end(), &alarm), list.end());
    alarm = {[] {}, 0, uint32_t(ns / 1000) + 1};
    list.push_back(&alarm);
  }

 public:
  void configure(const Settings &from) override {
    cs = int(setting(from, "cs", -1));
    irq = int(setting(from, "irq", -1));
    irq2 = int(setting(from, "irq2", -1));
    reset = int(setting(from, "reset", -1));
    busy = int(setting(from, "busy", -1));
    ce = int(setting(from, "ce", -1));
    SPI.attach(byte(cs), *this);
  }
  void start() override {
    hostBaud = 1; // The code has talked to the chip.
    update();
  }
  std::array<int, 3> outputs() const override { return {irq, irq2, -1}; }
};

// What both LoRa chips share: the air time, the wait for a packet and its settings.
class LoRaRadio : public SpiRadio {
 protected:
  struct Setup {
    uint32_t hz = 0, width = 125000;
    int sf = 7, cr = 1, preamble = 8, power = 0;
    byte sync = 0x12, length = 0;
    bool implicit = false, crc = true, inverted = false, slow = false;
    double symbol() const { return double(1u << sf) / width; }
    // Semtech's formula, as in both data sheets.
    uint64_t airTime(size_t bytes) const {
      const double bits = 8.0 * bytes - 4.0 * sf + (sf < 7 ? 20 : 28) + (crc ? 16 : 0) - (implicit ? 20 : 0);
      const double blocks = std::ceil(max(bits, 0.0) / (4.0 * (sf - (slow ? 2 : 0))));
      return uint64_t(1e9 * symbol() * (preamble + (sf < 7 ? 6.25 : 4.25) + 8 + blocks * (cr + 4)));
    }
    // An implicit header holds nothing, so both sides must agree on more.
    uint16_t format() const {
      return uint16_t(inverted | (implicit ? 2 | cr << 2 | crc << 5 | length << 8 : 0));
    }
  };
  enum State { IDLE, SENDING, LISTENING, SCANNING } state = IDLE;
  static constexpr uint64_t LATE = 10000000; // A notice needs up to two samples.
  uint64_t since = 0, until = 0, lockedUntil = 0, channelUntil = 0;
  bool locked = false, single = false;
  byte lockedId = 0, nextId = 0;
  AirFrame frame;
  std::string outgoing;

  virtual Setup setup(bool sending) const = 0;
  virtual void sent() = 0;
  virtual void heard(const std::string &data, const AirFrame &from, double snr) = 0;
  virtual void timedOut() = 0;
  virtual void scanned(bool found) = 0;

  void stop() {
    if (state == SENDING && launched) stats.lost += uint32_t(outgoing.size()); // Cut short.
    state = IDLE;
    locked = false;
  }
  void send(const std::string &data) {
    stop();
    const Setup own = setup(true);
    if (data.empty() || !own.hz) return;
    frame = {};
    frame.family = LORA;
    frame.power = int8_t(own.power);
    frame.channel = own.hz;
    frame.rate = uint32_t(own.sf) * 1000000 + own.width;
    frame.network = own.sync;
    frame.key = own.format();
    frame.from16 = own.crc;
    frame.id = ++nextId;
    outgoing = data;
    state = SENDING;
    since = nowNs();
    until = since + own.airTime(data.size());
    wakeAt(until);
    AirFrame notice = frame;
    notice.flags = NOTICE;
    notice.startUs = notice.endUs = flightUs(since);
    notice.to = flightUs(until);
    airOut.push_back({notice, ""});
  }
  void listen(uint64_t limit) {
    if (state == LISTENING && !single && limit == NEVER) return;
    stop();
    state = LISTENING;
    single = limit != NEVER;
    since = nowNs();
    until = limit == NEVER ? NEVER : since + limit;
    if (single) wakeAt(until + LATE);
  }
  void listenOnce() { // Until the first packet, however long that takes.
    listen(NEVER);
    single = true;
  }
  void scan() {
    stop();
    state = SCANNING;
    since = nowNs();
    until = since + uint64_t(2e9 * setup(false).symbol());
    wakeAt(until);
  }
  // Why this frame means nothing to the chip, or null when it fits.
  uint32_t *mismatch(const AirFrame &in) {
    const Setup own = setup(false);
    if (std::llabs(int64_t(in.channel) - int64_t(own.hz)) > own.width / 4) return &stats.channel;
    if (in.rate != uint32_t(own.sf) * 1000000 + own.width) return &stats.rate;
    if (in.network != own.sync) return &stats.network;
    return in.key != own.format() ? &stats.format : nullptr;
  }

 public:
  bool speaks(uint8_t family) const override { return family == LORA; }
  void update() override {
    const uint64_t now = nowNs();
    if (state == SENDING && now >= until) {
      state = IDLE;
      transmit(frame, outgoing, since, until);
      sent();
    }
    if (state == SCANNING && now >= until) {
      state = IDLE;
      scanned(channelUntil > since);
    }
    if (locked && now > lockedUntil + 4 * LATE) locked = false; // Its end never came.
    if (state == LISTENING && !locked && until != NEVER && now >= until + LATE) {
      state = IDLE;
      timedOut();
    }
  }
  void receive(const Packet &packet) override {
    update();
    const AirFrame &in = packet.frame;
    const bool notice = in.flags & NOTICE;
    if (in.family != LORA) return refuse(stats.family);
    uint32_t *const reason = mismatch(in);
    if (notice) {
      // A short frame may have ended before its notice came.
      const int32_t rest = int32_t(uint32_t(in.to) - flightUs(nowNs()));
      const uint64_t left = rest > 0 ? uint64_t(rest) * 1000 : 0;
      if (!reason || reason == &stats.network) channelUntil = nowNs() + left;
      const int32_t late = int32_t(flightUs(since) - in.startUs);
      const bool open = until == NEVER || int32_t(in.startUs - flightUs(until)) <= 0;
      if (reason || state != LISTENING || locked || !open || late > int32_t(3e6 * setup(false).symbol())) return;
      locked = true;
      lockedId = in.id;
      lockedUntil = nowNs() + left;
      return;
    }
    if (reason) return refuse(*reason);
    if (!locked || lockedId != in.id) return refuse(state == SENDING || talkedOver(in) ? stats.busy : stats.deaf);
    locked = false;
    if (single) state = IDLE;
    took(packet);
    const double floor = -174 + 10 * std::log10(double(setup(false).width)) + 6;
    heard(packet.data, in, min(in.rssi - floor, 12.0)); // The chips report no more than this.
  }
};

// SX1276 to SX1279, as on the RFM95W and most 868 and 433 MHz boards.
class Sx1276Radio : public LoRaRadio {
  Sx1276 chip;
  byte at = 0; // Where the next packet goes in the chip's memory.
  size_t left = 0;

  void restore() {
    chip.reset();
    constexpr std::pair<byte, byte> values[] = {
        {0x06, 0x6c}, {0x07, 0x80}, {0x09, 0x4f}, {0x0b, 0x2b}, {0x0c, 0x20}, {0x1d, 0x72},
        {0x1e, 0x70}, {0x1f, 0x64}, {0x21, 0x08}, {0x22, 0x01}, {0x23, 0xff}, {0x31, 0xc3},
        {0x33, 0x27}, {0x37, 0x0a}, {0x39, 0x12}, {0x3b, 0x1d}, {0x4b, 0x09}, {0x4d, 0x84}};
    for (const auto &[a, value] : values) chip.reg[a] = value;
  }
  void rest() { chip.reg[1] = byte((chip.reg[1] & 0xf8) | 1); }
  void flag(byte bits) { chip.reg[0x12] |= bits & ~chip.reg[0x11]; }
  int offset() const { return setup(false).hz < 525000000 ? 164 : 157; }
  Setup setup(bool sending) const override {
    constexpr uint32_t widths[] = {7800, 10400, 15600, 20800, 31250, 41700, 62500, 125000, 250000, 500000};
    const auto &r = chip.reg;
    Setup out;
    out.hz = uint32_t(std::llround((uint32_t(r[6]) << 16 | r[7] << 8 | r[8]) * 32e6 / 524288));
    out.width = widths[min(r[0x1d] >> 4, 9)];
    out.cr = min(max(r[0x1d] >> 1 & 7, 1), 4);
    out.implicit = r[0x1d] & 1;
    out.sf = min(max(r[0x1e] >> 4, 6), 12);
    out.crc = r[0x1e] & 4;
    out.preamble = r[0x20] << 8 | r[0x21];
    out.length = r[0x22];
    out.sync = r[0x39];
    out.slow = r[0x26] & 8;
    out.inverted = sending ? !(r[0x33] & 1) : (r[0x33] & 0x40) != 0;
    const int level = r[9] & 15;
    out.power = r[9] & 0x80 ? level + ((r[0x4d] & 7) == 7 ? 5 : 2)
                            : int(std::lround(10.8 + 0.6 * (r[9] >> 4 & 7) - (15 - level)));
    return out;
  }
  void sent() override {
    flag(0x08);
    rest();
  }
  void heard(const std::string &data, const AirFrame &from, double snr) override {
    auto &r = chip.reg;
    if (r[0x12] & 0x40) lost += launched ? uint32_t(left) : 0; // The last packet was never read.
    for (size_t i = 0; i < data.size(); ++i) chip.fifo[byte(at + i)] = byte(data[i]);
    r[0x10] = at;
    r[0x13] = byte(data.size());
    at = byte(at + data.size());
    left = data.size();
    r[0x1c] = byte((r[0x1c] & ~0x40) | (from.from16 ? 0x40 : 0));
    r[0x19] = byte(int8_t(std::lround(snr * 4)));
    r[0x1a] = byte(max(from.rssi + offset() - int(min(snr, 0.0)), 0));
    flag(0x50);
    if (single) rest();
  }
  void timedOut() override {
    flag(0x80);
    rest();
  }
  void scanned(bool found) override {
    flag(found ? 0x05 : 0x04);
    rest();
  }
  void enter(byte mode) {
    if (!(mode & 0x80)) return stop(); // The FSK modem is not modelled.
    const auto &r = chip.reg;
    switch (mode & 7) {
    case 3: {
      const auto data = chip.take(r[0x0e], r[0x22]);
      return send(std::string(data.begin(), data.end()));
    }
    case 5:
      if (state != LISTENING) at = r[0x0f];
      return listen(NEVER);
    case 6:
      at = r[0x0f];
      return listen(uint64_t(((r[0x1e] & 3) << 8 | r[0x1f]) * 1e9 * setup(false).symbol()));
    case 7:
      return scan();
    default:
      return stop();
    }
  }

 public:
  Sx1276Radio() { restore(); }
  void start() override {
    SpiRadio::start();
    chip.start();
  }
  void finish() override {}
  byte exchange(byte b) override {
    if (chip.command) return chip.exchange(b);
    const byte a = chip.address;
    const bool writing = chip.writing;
    if (a == 0x1b) chip.reg[a] = byte(max(offset() - 110, 0)); // Quiet, about -110 dBm.
    if (a == 0x2c) chip.reg[a] = byte(esp());
    const byte out = chip.exchange(b);
    if (writing && a == 1) enter(b);
    if (!writing && a == 0 && left) {
      --left;
      stats.taken += launched;
    }
    return out;
  }
  static long esp() { return random(0, 256); }
  int levelOn(int pin) override {
    if (pin != irq && pin != irq2) return -1;
    update();
    constexpr byte second[] = {0x80, 0x02, 0x01, 0};
    if (pin == irq) return chip.irq();
    return (chip.reg[0x12] & second[chip.reg[0x40] >> 4 & 3]) != 0;
  }
  void onPin(int pin, bool high) override {
    if (pin != reset || high) return;
    stop();
    restore();
  }
};

class Sx1262Radio : public LoRaRadio {
  Sx1262 chip;
  Setup own;
  int cap = 22, power = 0;
  size_t left = 0;
  int rssi = -110;
  double snr = 0;

  void restore() {
    chip.reset();
    chip.reg[0x740] = 0x14;
    chip.reg[0x741] = 0x24;
    own = {};
    own.width = 125000;
    cap = 22;
    power = 0;
  }
  Setup setup(bool) const override {
    Setup out = own;
    out.sync = byte((chip.reg[0x740] & 0xf0) | chip.reg[0x741] >> 4);
    out.length = chip.txLen;
    out.power = power - (22 - cap);
    return out;
  }
  void raise(uint16_t bits) { chip.flags |= bits & chip.mask; }
  void sent() override {
    raise(0x01);
    chip.mode = Sx1262::Standby;
  }
  void heard(const std::string &data, const AirFrame &from, double noise) override {
    if (chip.flags & 2) lost += launched ? uint32_t(left) : 0;
    for (size_t i = 0; i < data.size(); ++i) chip.fifo[byte(chip.rxBase + i)] = byte(data[i]);
    chip.rxLen = byte(data.size());
    left = data.size();
    rssi = from.rssi;
    snr = noise;
    raise(0x1e);
    if (single) chip.mode = Sx1262::Standby;
  }
  void timedOut() override {
    raise(0x200);
    chip.mode = Sx1262::Standby;
  }
  void scanned(bool found) override {
    raise(found ? 0x180 : 0x80);
    chip.mode = Sx1262::Standby;
  }
  void act(const std::array<byte, 260> &c, size_t n) {
    switch (c[0]) {
    case 0x86:
      if (n >= 5) own.hz = uint32_t(std::llround((uint32_t(c[1]) << 24 | c[2] << 16 | c[3] << 8 | c[4]) * 32e6 / 33554432));
      break;
    case 0x8b: {
      constexpr uint32_t widths[] = {7800, 15600, 31250, 62500, 125000, 250000, 500000, 125000, 10400, 20800, 41700};
      if (n < 5 || chip.packetType != 1) break;
      own.sf = min(max(int(c[1]), 5), 12);
      own.width = widths[min(int(c[2]), 10)];
      own.cr = min(max(int(c[3]), 1), 4);
      own.slow = c[4];
      break;
    }
    case 0x8c:
      if (n < 7 || chip.packetType != 1) break;
      own.preamble = c[1] << 8 | c[2];
      own.implicit = c[3];
      own.crc = c[5];
      own.inverted = c[6];
      break;
    case 0x95:
      if (n >= 3) cap = c[2] >= 7 ? 22 : c[2] >= 5 ? 20 : c[2] >= 3 ? 17 : 14;
      break;
    case 0x8e:
      if (n >= 2) power = int8_t(c[1]);
      break;
    case 0x83:
      if (chip.mode == Sx1262::Tx) {
        const auto data = chip.take(chip.txBase, chip.txLen);
        send(std::string(data.begin(), data.end()));
      }
      break;
    case 0x82:
    case 0x94: {
      if (n < 4 || chip.packetType != 1) break;
      const uint32_t wait = uint32_t(c[1]) << 16 | c[2] << 8 | c[3];
      chip.mode = Sx1262::Rx;
      stop();
      if (c[0] == 0x94 || !wait)
        listenOnce();
      else
        listen(wait == 0xffffff ? NEVER : uint64_t(wait) * 15625);
      break;
    }
    case 0xc5:
      scan();
      break;
    case 0x80:
    case 0x84:
    case 0xc1:
      stop();
      break;
    }
  }

 public:
  Sx1262Radio() { restore(); }
  void start() override {
    SpiRadio::start();
    chip.start();
  }
  byte exchange(byte b) override {
    const size_t i = chip.n;
    const byte out = chip.exchange(b);
    if (i < 2) return out;
    if (chip.cmd[0] == 0x14)
      return i == 2 || i == 4 ? byte(min(-2 * rssi, 255)) : i == 3 ? byte(int8_t(std::lround(snr * 4))) : out;
    if (chip.cmd[0] == 0x15 && i == 2) return 220; // Quiet, -110 dBm.
    if (chip.cmd[0] == 0x1d && i >= 4 && chip.word(1) == 0x819) return byte(random(0, 256));
    if (chip.cmd[0] == 0x1e && i >= 3 && left) {
      --left;
      stats.taken += launched;
    }
    return out;
  }
  void finish() override {
    const size_t n = chip.n;
    chip.finish();
    if (n && n <= chip.cmd.size()) act(chip.cmd, n);
  }
  std::array<int, 3> outputs() const override { return {irq, -1, -1}; }
  int levelOn(int pin) override {
    if (pin == busy) return 0; // Every command is done at once.
    if (pin != irq) return -1;
    update();
    return chip.irq();
  }
  void onPin(int pin, bool high) override {
    if (pin != reset || high) return;
    stop();
    restore();
  }
};

// nRF24L01+ with Enhanced ShockBurst. An acknowledgement needs two samples here, so a
// confirmed packet takes about 10 ms instead of less than one.
class Nrf24Radio : public SpiRadio {
  enum Register : byte { CONFIG, EN_AA, EN_RXADDR, SETUP_AW, SETUP_RETR, RF_CH, RF_SETUP, STATUS, OBSERVE_TX, RPD, RX_ADDR_P0, TX_ADDR = 0x10, RX_PW_P0, FIFO_STATUS = 0x17, DYNPD = 0x1c, FEATURE };
  static constexpr byte RX_DR = 0x40, TX_DS = 0x20, MAX_RT = 0x10;
  struct Load {
    std::string data;
    byte pipe = 0;
    bool confirm = true;
  };
  std::array<byte, 32> reg{};
  std::array<std::array<byte, 5>, 3> address{}; // Pipe 0, pipe 1 and the target.
  std::deque<Load> rx, tx, answers;
  bool enabled = false, sending = false, waiting = false, strong = false;
  byte op = 0, id = 0;
  std::string data, reply;
  uint64_t since = 0, until = 0;
  // When the receiver was on. A frame reaches the chip up to 5 ms after its end.
  std::deque<std::pair<uint64_t, uint64_t>> open;
  std::map<uint64_t, uint32_t> last; // Of each sender, to drop repeated packets.

  bool powered() const { return reg[CONFIG] & 2; }
  bool listens() const { return powered() && reg[CONFIG] & 1 && enabled; }
  size_t width() const { return size_t(max((reg[SETUP_AW] & 3) + 2, 3)); }
  uint32_t speed() const { return reg[RF_SETUP] & 0x20 ? 250000 : reg[RF_SETUP] & 8 ? 2000000 : 1000000; }
  uint64_t number(const std::array<byte, 5> &from) const {
    uint64_t out = 0;
    for (size_t i = width(); i--;) out = out << 8 | from[i];
    return out;
  }
  uint64_t pipe(int i) const {
    if (i < 2) return number(address[size_t(i)]);
    return (number(address[1]) & ~uint64_t(0xff)) | reg[size_t(RX_ADDR_P0 + i)];
  }
  bool enhanced() const { return reg[EN_AA] || reg[SETUP_RETR] & 15; }
  bool dynamic(int i) const { return reg[FEATURE] & 4 && reg[DYNPD] >> i & 1; }
  // Address width, CRC length and packet layout must be the same on both sides.
  uint16_t format() const {
    const int crc = reg[EN_AA] || reg[CONFIG] & 8 ? 1 + (reg[CONFIG] >> 2 & 1) : 0;
    return uint16_t(width() | crc << 4 | (enhanced() ? 0x40 : 0));
  }
  uint64_t airTime(size_t n) const {
    const int crc = format() >> 4 & 3;
    return 130000 + ((1 + width() + n + size_t(crc)) * 8 + (enhanced() ? 9 : 0)) * 1000000000ull / speed();
  }
  AirFrame header() const {
    constexpr int levels[] = {-18, -12, -6, 0};
    AirFrame out;
    out.family = NRF24;
    out.power = int8_t(levels[reg[RF_SETUP] >> 1 & 3] + (strong ? 20 : 0));
    out.channel = reg[RF_CH] & 127;
    out.rate = speed();
    out.key = format();
    return out;
  }
  byte status() const { return byte((reg[STATUS] & 0x70) | (rx.empty() ? 0x0e : rx.front().pipe << 1) | (tx.size() >= 3)); }
  void track() {
    const bool on = !open.empty() && !open.back().second;
    if (listens() == on) return;
    if (on)
      open.back().second = nowNs();
    else
      open.push_back({nowNs() + 130000, 0});
    if (open.size() > 16) open.pop_front();
  }
  bool heardAll(const AirFrame &in) const {
    for (const auto &[from, to] : open)
      if (int32_t(flightUs(from) - in.startUs) <= 0 && (!to || int32_t(in.endUs - flightUs(to)) <= 0)) return true;
    return false;
  }
  void launch(uint64_t at) {
    const Load &load = tx.front();
    AirFrame frame = header();
    frame.to = number(address[2]);
    frame.id = ++id;
    if (!load.confirm) frame.flags = NO_ACK;
    since = max(at, nowNs() > 5000000 ? nowNs() - 5000000 : 0);
    until = since + airTime(load.data.size());
    transmit(frame, load.data, since + 130000, until);
    sending = true;
    // The chip itself repeats the packet. All its attempts count as one here.
    waiting = load.confirm && reg[EN_AA] & 1;
    if (waiting) {
      const uint64_t tries = 1 + (reg[SETUP_RETR] & 15);
      until += max(tries * ((reg[SETUP_RETR] >> 4) + 1) * 250000 + (tries - 1) * airTime(load.data.size()), uint64_t(20000000));
    }
    wakeAt(until);
  }
  void done(byte flag) {
    reg[STATUS] |= flag;
    sending = waiting = false;
    if (flag == TX_DS && !tx.empty()) tx.pop_front();
    if (flag == MAX_RT) stats.failed += launched;
    reg[OBSERVE_TX] = byte(flag == MAX_RT ? (min((reg[OBSERVE_TX] >> 4) + 1, 15) << 4) | (reg[SETUP_RETR] & 15) : reg[OBSERVE_TX] & 0xf0);
  }
  byte read(byte a, size_t i) const {
    if (a == STATUS) return status();
    if (a == FIFO_STATUS) return byte(rx.empty() | (rx.size() >= 3) << 1 | tx.empty() << 4 | (tx.size() >= 3) << 5);
    if (a == RX_ADDR_P0 || a == RX_ADDR_P0 + 1 || a == TX_ADDR) return i < 5 ? address[a == TX_ADDR ? 2 : size_t(a - RX_ADDR_P0)][i] : 0;
    return reg[a];
  }
  void write(byte a) {
    if (data.empty()) return;
    const byte value = byte(data[0]);
    if (a == STATUS) {
      reg[STATUS] &= byte(~(value & 0x70));
    } else if (a == RX_ADDR_P0 || a == RX_ADDR_P0 + 1 || a == TX_ADDR) {
      auto &to = address[a == TX_ADDR ? 2 : size_t(a - RX_ADDR_P0)];
      for (size_t i = 0; i < min(data.size(), size_t(5)); ++i) to[i] = byte(data[i]);
    } else if (a != OBSERVE_TX && a != RPD && a != FIFO_STATUS && a <= FEATURE) {
      reg[a] = value;
      if (a == RF_CH) reg[OBSERVE_TX] &= 15;
    }
    track();
  }

 public:
  Nrf24Radio() {
    constexpr byte start[] = {0x08, 0x3f, 0x03, 0x03, 0x03, 0x02, 0x0e, 0, 0, 0, 0, 0, 0xc3, 0xc4, 0xc5, 0xc6};
    std::copy(std::begin(start), std::end(start), reg.begin());
    address[0].fill(0xe7);
    address[1].fill(0xc2);
    address[2].fill(0xe7);
  }
  void configure(const Settings &from) override {
    SpiRadio::configure(from);
    strong = setting(from, "pa", 0);
  }
  bool speaks(uint8_t family) const override { return family == NRF24; }
  void start() override {
    SpiRadio::start();
    op = 0xff;
    data.clear();
    reply.clear();
    first = true;
  }
  byte exchange(byte b) override {
    if (first) {
      first = false;
      op = b;
      return status();
    }
    const size_t i = data.size();
    data += char(b);
    if (op < 0x20) return read(op, i);
    if (op == 0x60) return byte(rx.empty() ? 0 : rx.front().data.size());
    if (op == 0x61) return i < 32 && !rx.empty() && i < rx.front().data.size() ? byte(rx.front().data[i]) : 0;
    return 0;
  }
  void finish() override {
    if (first) return;
    if (op >= 0x20 && op < 0x40) {
      write(op & 31);
    } else if (op == 0x61 && !data.empty()) {
      if (!rx.empty()) {
        if (launched) stats.taken += uint32_t(min(data.size(), rx.front().data.size()));
        rx.pop_front();
      }
    } else if (op == 0xa0 || op == 0xb0) {
      if (tx.size() < 3 && !data.empty())
        tx.push_back({data.substr(0, 32), 0, op == 0xa0 || !(reg[FEATURE] & 1)});
      else if (launched)
        stats.lost += uint32_t(data.size());
      if (!powered() && launched) ++stats.asleep;
    } else if ((op & 0xf8) == 0xa8) {
      if (answers.size() < 3 && reg[FEATURE] & 2) answers.push_back({data.substr(0, 32), byte(op & 7)});
    } else if (op == 0xe1) {
      tx.clear();
      answers.clear();
      sending = waiting = false;
    } else if (op == 0xe2) {
      rx.clear();
    }
    update();
  }
  void update() override {
    while (sending && nowNs() >= until) {
      const uint64_t end = until;
      done(waiting ? MAX_RT : TX_DS);
      if (enabled && powered() && !(reg[CONFIG] & 1) && !tx.empty() && !(reg[STATUS] & MAX_RT)) launch(end);
    }
    if (!sending && enabled && powered() && !(reg[CONFIG] & 1) && !tx.empty() && !(reg[STATUS] & MAX_RT)) launch(nowNs());
  }
  void onPin(int pin, bool high) override {
    if (pin != ce || high == enabled) return;
    update();
    enabled = high;
    track();
    update();
  }
  int levelOn(int pin) override {
    if (pin != irq) return -1;
    update();
    return !(reg[STATUS] & 0x70 & ~reg[CONFIG]);
  }
  std::array<int, 3> outputs() const override { return {irq, -1, -1}; }
  void receive(const Packet &packet) override {
    update();
    const AirFrame &in = packet.frame;
    if (in.family != NRF24) return refuse(stats.family);
    if (in.flags & ACK) { // It comes back on pipe 0, which must hold the target's address.
      if (!waiting || in.id != id || in.channel != (reg[RF_CH] & 127) || pipe(0) != in.to) return;
      if (!packet.data.empty() && rx.size() < 3) {
        rx.push_back({packet.data, 0});
        reg[STATUS] |= RX_DR;
        took(packet);
      }
      stats.acked += launched;
      done(TX_DS);
      return update();
    }
    if (in.channel != (reg[RF_CH] & 127)) return refuse(stats.channel);
    if (in.rate != speed()) return refuse(stats.rate);
    if (in.key != format()) return refuse(stats.format);
    int to = -1;
    for (int i = 5; i >= 0; --i)
      if (reg[EN_RXADDR] >> i & 1 && pipe(i) == in.to) to = i;
    if (to < 0) return refuse(stats.address);
    if (!heardAll(in)) return refuse(talkedOver(in) ? stats.busy : stats.deaf);
    if (!dynamic(to) && packet.data.size() != (reg[size_t(RX_PW_P0 + to)] & 63)) return refuse(stats.format);
    if (rx.size() >= 3) { // The chip drops the packet and confirms nothing.
      if (launched) lost += uint32_t(packet.data.size());
      return;
    }
    rx.push_back({packet.data, byte(to)});
    reg[STATUS] |= RX_DR;
    reg[RPD] = in.rssi > -64;
    took(packet);
    if (reg[EN_AA] >> to & 1 && !(in.flags & NO_ACK)) {
      AirFrame out = header();
      out.flags = ACK;
      out.id = in.id;
      out.to = in.to;
      std::string load;
      for (auto it = answers.begin(); it != answers.end(); ++it)
        if (it->pipe == to) {
          load = it->data;
          answers.erase(it);
          reg[STATUS] |= TX_DS;
          break;
        }
      transmit(out, load, nowNs(), nowNs() + airTime(load.size()));
    }
  }

 private:
  bool first = true;
};

inline AirModule *makeSpiRadio(const std::string &model) {
  if (model == "sx1276") return new Sx1276Radio;
  if (model == "sx1262") return new Sx1262Radio;
  if (model.rfind("nrf24", 0) == 0) return new Nrf24Radio;
  return makeRadio(model);
}
} // namespace uarc
