#pragma once
#include "Arduino.h"
#include <vector>

namespace uarc {
// The two endpoints represent the UARTs of the flight computer and the
// ground station. Each link is downlink only. Replies go to the sender.
struct SerialModem {
  using Bytes = std::vector<byte>;
  HardwareSerial &host, &peer;
  bool link = true;
  size_t malformed = 0, lost = 0, overflow = 0;
  uint64_t fraction = 0;
  SerialModem(HardwareSerial &tx, HardwareSerial &rx) : host(tx), peer(rx) {}
  virtual ~SerialModem() = default;
  void emit(HardwareSerial &port, const byte *buf, size_t count) {
    if (!port.injectFrame(buf, count)) ++overflow;
  }
  virtual void accept(byte b) {
    if (link)
      emit(peer, &b, 1);
    else
      ++lost;
  }
  // 8N1 input rate, including partial characters. Idle time cannot be
  // banked for a later burst. Replies enqueue atomically on completion.
  void advance(uint32_t elapsedUs) {
    const uint64_t ticks = fraction + uint64_t(host.baud) * elapsedUs;
    uint64_t budget = ticks / 10000000;
    fraction = ticks % 10000000;
    byte b;
    while (budget && host.drain(&b, 1)) {
      accept(b);
      --budget;
    }
    if (!host.pendingWrite()) fraction = 0;
  }
};

struct Rylr998 : SerialModem {
  using SerialModem::SerialModem;
  unsigned source = 1, destination = 2;
  std::string line;
  bool discard = false;
  static bool number(const std::string &s, unsigned &v) {
    if (s.empty() || s.size() > 5) return false;
    v = 0;
    for (char c : s) {
      if (c < '0' || c > '9') return false;
      v = v * 10 + (c - '0');
    }
    return v <= 65535;
  }
  void text(HardwareSerial &port, const std::string &s) {
    emit(port, reinterpret_cast<const byte *>(s.data()), s.size());
  }
  void error(int code) {
    ++malformed;
    text(host, "+ERR=" + std::to_string(code) + "\r\n");
  }
  void execute() {
    if (line == "AT") return text(host, "+OK\r\n");
    if (line == "AT+ADDRESS?") return text(host, "+ADDRESS=" + std::to_string(source) + "\r\n");
    if (line.rfind("AT+ADDRESS=", 0) == 0) {
      unsigned address;
      if (!number(line.substr(11), address)) return error(4);
      source = address;
      return text(host, "+OK\r\n");
    }
    if (line.rfind("AT+SEND=", 0) != 0) return error(line.rfind("AT", 0) == 0 ? 4 : 2);
    const size_t a = line.find(',', 8), b = a == line.npos ? a : line.find(',', a + 1);
    unsigned to = 0, n = 0;
    if (b == line.npos || !number(line.substr(8, a - 8), to) ||
        !number(line.substr(a + 1, b - a - 1), n))
      return error(5);
    if (n > 240) return error(13);
    if (!n || n != line.size() - b - 1) return error(5);
    text(host, "+OK\r\n");
    if (!link || to != destination) {
      ++lost;
      return;
    }
    text(peer, "+RCV=" + std::to_string(source) + line.substr(a) + ",0,0\r\n");
  }
  void accept(byte b) override {
    if (b == '\n') {
      if (discard)
        error(13);
      else if (line.empty() || line.back() != '\r')
        error(1);
      else {
        line.pop_back();
        execute();
      }
      line.clear();
      discard = false;
    } else if (line.size() >= 264)
      discard = true;
    else
      line.push_back(char(b));
  }
};

struct XBee3 : SerialModem {
  const bool ieee, escapedApi;
  std::array<byte, 8> source{0, 0x13, 0xa2, 0, 0, 0, 0, 1},
      destination{0, 0x13, 0xa2, 0, 0, 0, 0, 2};
  uint16_t source16 = 1, destination16 = 2;
  bool active = false, escape = false;
  size_t expected = 0, count = 0;
  Bytes frame;
  XBee3(HardwareSerial &tx, HardwareSerial &rx, bool ieee802154, int api)
      : SerialModem(tx, rx), ieee(ieee802154), escapedApi(api == 2) {
    if (api != 1 && api != 2) throw std::invalid_argument("XBee requires AP=1 or AP=2");
  }
  static bool reserved(byte b) { return b == 0x7e || b == 0x7d || b == 0x11 || b == 0x13; }
  void send(HardwareSerial &port, const Bytes &body) {
    Bytes wire{0x7e};
    auto append = [&](byte b) {
      if (escapedApi && reserved(b)) {
        wire.push_back(0x7d);
        b ^= 0x20;
      }
      wire.push_back(b);
    };
    append(byte(body.size() >> 8));
    append(byte(body.size()));
    byte checksum = 255;
    for (byte b : body) {
      checksum -= b;
      append(b);
    }
    append(checksum);
    emit(port, wire.data(), wire.size());
  }
  void process() {
    const byte op = frame[0];
    if (op == 0x08 && frame.size() == 4) {
      Bytes reply{0x88, frame[1], frame[2], frame[3], 0};
      if (frame[2] == 'A' && frame[3] == 'P')
        reply.push_back(escapedApi ? 2 : 1);
      else if (frame[2] == 'M' && frame[3] == 'Y') {
        reply.push_back(byte(source16 >> 8));
        reply.push_back(byte(source16));
      } else
        reply[4] = 2;
      if (frame[1]) send(host, reply);
      return;
    }
    const bool modern = op == 0x10, shortAddress = op == 1;
    const size_t header = modern ? 14 : (shortAddress ? 5 : 11);
    if ((!modern && (!ieee || op > 1)) || frame.size() <= header) {
      ++malformed;
      return;
    }
    const bool addressed =
        shortAddress ? ((frame[2] << 8) | frame[3]) == destination16
                     : std::equal(destination.begin(), destination.end(), frame.begin() + 2);
    const byte code = addressed && link ? 0 : 1;
    if (frame[1]) {
      if (modern)
        send(host, {0x8b, frame[1], 0xff, 0xfe, 0, code, 0});
      else
        send(host, {0x89, frame[1], code});
    }
    if (code) {
      ++lost;
      return;
    }
    Bytes indication;
    if (shortAddress)
      indication = {0x81, byte(source16 >> 8), byte(source16), 0, 0};
    else {
      indication.push_back(modern ? 0x90 : 0x80);
      indication.insert(indication.end(), source.begin(), source.end());
      if (modern) {
        indication.push_back(byte(source16 >> 8));
        indication.push_back(byte(source16));
      } else
        indication.push_back(0);
      indication.push_back(0);
    }
    indication.insert(indication.end(), frame.begin() + header, frame.end());
    send(peer, indication);
  }
  void accept(byte b) override {
    if (b == 0x7e && (!active || escapedApi)) {
      if (active) ++malformed;
      active = true;
      escape = false;
      count = expected = 0;
      frame.clear();
      return;
    }
    if (!active) return;
    if (escapedApi) {
      if (escape) {
        b ^= 0x20;
        escape = false;
        if (!reserved(b)) {
          active = false;
          ++malformed;
          return;
        }
      } else if (b == 0x7d) {
        escape = true;
        return;
      } else if (reserved(b)) {
        active = false;
        ++malformed;
        return;
      }
    }
    if (count++ < 2) {
      expected = (expected << 8) | b;
      if (count == 2 && (!expected || expected > 512)) {
        active = false;
        ++malformed;
      }
      return;
    }
    if (frame.size() < expected) {
      frame.push_back(b);
      return;
    }
    active = false;
    byte sum = b;
    for (byte v : frame) sum += v;
    if (sum != 0xff) {
      ++malformed;
      return;
    }
    process();
  }
};
} // namespace uarc
