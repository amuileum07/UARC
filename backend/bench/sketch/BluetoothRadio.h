#pragma once
// The ESP32's Bluetooth: advertisements, connections and attributes of Bluetooth Low
// Energy, and the serial port of classic Bluetooth. The phone and the other board use
// the same messages. Pairing, encryption and the choice of radio channels are left out.
#include "Phone.h"

namespace uarc {
constexpr uint16_t GATT_PORT = 1, SPP_PORT = 2;
enum GattProperty : uint32_t { GATT_READ = 1, GATT_WRITE = 2, GATT_NOTIFY = 4, GATT_BROADCAST = 8, GATT_INDICATE = 16, GATT_WRITE_NR = 32 };
struct GattMessage {
  enum Op : uint8_t { TABLE = 1, NOTIFY, INDICATE, READ, VALUE, WRITE, WRITE_NR, DONE, SUBSCRIBE, MTU } op = TABLE;
  uint16_t handle = 0;
  std::string data;
  std::string wire() const {
    const uint16_t size = uint16_t(data.size());
    std::string out(5, 0);
    std::memcpy(&out[0], &size, 2);
    out[2] = char(op);
    std::memcpy(&out[3], &handle, 2);
    return out + data;
  }
};
// Takes the next whole message out of a stream.
inline bool nextMessage(Pipes &pipes, Pipe &p, GattMessage &out) {
  uint16_t size;
  if (p.in.size() < 5) return false;
  std::memcpy(&size, p.in.data(), 2);
  if (p.in.size() < size_t(5 + size)) return false;
  const std::string all = pipes.read(p, 5 + size);
  out.op = GattMessage::Op(all[2]);
  std::memcpy(&out.handle, &all[3], 2);
  out.data = all.substr(5);
  return true;
}
// One characteristic, as a client learns it.
struct GattEntry {
  uint16_t handle = 0;
  uint32_t properties = 0;
  bool subscribable = false; // It has the descriptor that turns notifications on.
  std::string service, uuid;
};
inline std::string packTable(const std::vector<GattEntry> &table) {
  std::string out;
  for (const auto &item : table) {
    out += std::string(reinterpret_cast<const char *>(&item.handle), 2) + char(item.properties) + char(item.subscribable);
    packText(out, item.service);
    packText(out, item.uuid);
  }
  return out;
}
inline std::vector<GattEntry> unpackTable(const std::string &in) {
  std::vector<GattEntry> out;
  for (size_t at = 0; at + 4 <= in.size();) {
    GattEntry item;
    std::memcpy(&item.handle, in.data() + at, 2);
    item.properties = byte(in[at + 2]);
    item.subscribable = in[at + 3];
    at += 4;
    item.service = unpackText(in, at);
    item.uuid = unpackText(in, at);
    out.push_back(item);
  }
  return out;
}

struct Advert {
  uint64_t from = 0;
  int rssi = 0;
  bool serial = false; // Classic Bluetooth
  std::string name, maker;
  std::vector<std::string> services;
};
struct BluetoothRadio {
  bool started = false;
  int power = 3;
  AirStats stats;
  std::deque<Packet> inbox;
  Pipes links;
  bool advertising = false, visible = false; // Low Energy, and the classic serial port
  Advert own, serialOwn;
  uint32_t nextAdvert = 0;
  uint64_t airUntil = 0;
  std::function<void(const Advert &)> seen;
  std::function<void()> work; // The library's part, once per sample

  BluetoothRadio() {
    links.retry = 50000;
    links.patience = 4000000; // Phones and the ESP32 usually give up after 4 to 6 s.
    links.beat = 1000000;
    links.send = [this](uint64_t to, const std::string &bytes, bool data) {
      if (to == PHONE_MAC) {
        if (launched && data) {
          ++stats.packets;
          stats.bytes += uint32_t(bytes.size() - 16);
        }
        return phone.later([this, bytes] { phone.pipes.take(address(), bytes); });
      }
      AirFrame frame;
      frame.flags = uint8_t(data ? STREAM : STREAM | ACK);
      frame.to = to;
      send(frame, bytes);
    };
  }
  uint64_t address() const { return baseMac + 2; }
  void send(AirFrame frame, const std::string &data) {
    frame.family = BLE;
    frame.power = int8_t(power);
    frame.rate = 1000000;
    frame.from = address();
    const uint64_t start = max(airUntil, nowNs());
    // Packets of up to 251 bytes, each with its confirmation and two pauses.
    airUntil = start + (1 + data.size() / 244) * 700000 + data.size() * 8000;
    frame.startUs = flightUs(start);
    frame.endUs = flightUs(airUntil);
    frame.size = uint16_t(data.size());
    if (launched && !(frame.flags & (ACK | BEACON))) {
      ++stats.packets;
      stats.bytes += uint32_t(data.size() - 16);
    }
    airOut.push_back({frame, data});
  }
  static std::string pack(const Advert &from) {
    std::string out(1, char(from.serial));
    packText(out, from.name);
    packText(out, from.maker);
    for (const auto &uuid : from.services) packText(out, uuid);
    return out;
  }
  void take(const Packet &packet) {
    const AirFrame &in = packet.frame;
    if (in.flags & BEACON) {
      if (!seen || packet.data.empty()) return;
      Advert out;
      out.from = in.from;
      out.rssi = in.rssi;
      out.serial = packet.data[0];
      size_t at = 1;
      out.name = unpackText(packet.data, at);
      out.maker = unpackText(packet.data, at);
      while (at < packet.data.size()) out.services.push_back(unpackText(packet.data, at));
      return seen(out);
    }
    if (in.to != address()) return;
    if (launched && !(in.flags & ACK)) {
      ++stats.heard;
      stats.heardBytes += uint32_t(packet.data.size() - 16);
    }
    links.take(in.from, packet.data);
  }
  void tick() {
    if (!started) return inbox.clear();
    if ((advertising || visible) && int32_t(nowUs - nextAdvert) >= 0) {
      nextAdvert = nowUs + 100000;
      AirFrame frame;
      frame.flags = BEACON;
      if (advertising) send(frame, pack(own));
      if (visible) send(frame, pack(serialOwn));
    }
    while (!inbox.empty()) {
      const Packet packet = inbox.front();
      inbox.pop_front();
      take(packet);
    }
    links.tick();
    if (work) work();
    meetPhone();
  }

  // The phone's app connects, turns every notification on, writes its text once to the
  // first place that takes one, and reads values once a second if none are sent.
  PipePtr call;
  std::vector<GattEntry> table;
  uint32_t callAt = 0, askAt = 0;
  bool wrote = false, first = true;
  void tell(GattMessage::Op op, uint16_t handle, const std::string &data) {
    call->out += GattMessage{op, handle, data}.wire();
    phone.pipes.push(*call);
  }
  static std::string shown(const std::string &data) {
    bool text = !data.empty();
    for (char c : data) text = text && (byte(c) >= 32 || c == '\r' || c == '\n' || c == '\t');
    std::string out;
    char hex[4];
    for (char c : data.substr(0, 60)) {
      if (text) {
        out += c == '\r' || c == '\n' ? ' ' : c;
      } else {
        std::snprintf(hex, sizeof(hex), "%02X ", byte(c));
        out += hex;
      }
    }
    return out;
  }
  void got(const std::string &what, const std::string &data) {
    ++phone.stats.heard;
    phone.stats.heardBytes += uint32_t(data.size());
    if (first) phone.note("phone: first " + what + ": " + shown(data));
    first = false;
  }
  void meetPhone() {
    const bool serial = phone.kind == Phone::SPP_APP;
    if (!serial && phone.kind != Phone::BLE_APP) return;
    phone.pipes.beat = links.beat;
    phone.pipes.patience = links.patience;
    phone.pipes.retry = links.retry;
    phone.pipes.send = [this](uint64_t, const std::string &bytes, bool) {
      phone.later([this, bytes] { links.take(PHONE_MAC, bytes); });
    };
    phone.deliver();
    if (call && call->state == Pipe::CLOSED) {
      phone.note(phone.stats.baud ? "phone: Bluetooth disconnected" : "phone: Bluetooth refused");
      call = nullptr;
      callAt = nowUs;
    }
    if (!call) {
      if (!(serial ? visible : advertising) || !phone.near()) {
        callAt = nowUs;
      } else if (nowUs - callAt > 1000000) {
        call = phone.pipes.connect(address(), serial ? SPP_PORT : GATT_PORT);
        table.clear();
        wrote = false;
        first = true;
        askAt = nowUs;
      }
      return;
    }
    if (call->state != Pipe::OPEN) return;
    if (!phone.stats.baud) phone.note("phone: Bluetooth connected");
    phone.stats.baud = 1;
    if (serial) {
      if (!call->in.empty()) got("data", phone.pipes.read(*call, 4096));
      if (!wrote && !phone.text.empty() && nowUs - askAt > 500000) {
        call->out += phone.text + "\r\n";
        phone.pipes.push(*call);
        ++phone.stats.packets;
        wrote = true;
      }
      return;
    }
    GattMessage in;
    while (nextMessage(phone.pipes, *call, in)) {
      if (in.op == GattMessage::TABLE) {
        table = unpackTable(in.data);
        tell(GattMessage::MTU, 0, std::string("\x05\x02", 2)); // 517, as Android asks for
        for (const auto &item : table) {
          if (!(item.properties & (GATT_NOTIFY | GATT_INDICATE))) continue;
          if (item.subscribable) tell(GattMessage::SUBSCRIBE, item.handle, std::string(1, char(item.properties & GATT_NOTIFY ? 1 : 2)));
          else phone.note("phone: " + item.uuid + " has no BLE2902 descriptor, so it cannot subscribe");
        }
      } else if (in.op == GattMessage::NOTIFY || in.op == GattMessage::INDICATE) {
        got("notification", in.data);
      } else if (in.op == GattMessage::VALUE) {
        got("value", in.data);
      }
    }
    if (table.empty() || nowUs - askAt < 1000000) return;
    askAt = nowUs;
    bool live = false;
    for (const auto &item : table) live = live || (item.subscribable && item.properties & (GATT_NOTIFY | GATT_INDICATE));
    for (const auto &item : table) {
      if (!live && item.properties & GATT_READ) tell(GattMessage::READ, item.handle, "");
      if (wrote || phone.text.empty() || !(item.properties & (GATT_WRITE | GATT_WRITE_NR))) continue;
      tell(item.properties & GATT_WRITE ? GattMessage::WRITE : GattMessage::WRITE_NR, item.handle, phone.text);
      ++phone.stats.packets;
      wrote = true;
    }
  }
};
inline BluetoothRadio bluetooth;
} // namespace uarc
