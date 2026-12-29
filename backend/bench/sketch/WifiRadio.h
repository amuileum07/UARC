#pragma once
// The ESP32's own 2.4 GHz radio: access point, station, TCP, UDP and ESP-NOW.
// Nothing here reaches the PC's network. Only the other simulated board hears it, and
// the simulated phone.
#include "Phone.h"

namespace uarc {
enum WifiMode : int { WIFI_IDLE, WIFI_STATION, WIFI_ACCESS_POINT, WIFI_BOTH };
constexpr uint64_t WIFI_EVERYONE = 0xffffffffffff;

struct WifiRadio {
  int mode = WIFI_IDLE;
  uint32_t channel = 1, bitRate = 1000000;
  int power = 19;
  bool started = false, longRange = false;
  std::string apName, apSecret, stationName, stationSecret;
  uint32_t apIp = 0xc0a80401, apMask = 0xffffff00, stationIp = 0, fixedIp = 0, gateway = 0;
  std::string host, peerHost; // Names for mDNS
  uint32_t phoneIp = 0, phoneAt = 0;
  Pipes tcp;
  uint64_t stationMac = 0, apMac = 0, joined = 0; // Zero means the factory address.
  std::map<uint64_t, uint32_t> guests;            // When each station last answered.
  uint32_t heardAp = 0, nextBeacon = 0;
  int rssi = 0;
  AirStats stats;
  std::deque<Packet> inbox;
  std::function<void(const Packet &)> nowReceived, udpReceived;
  std::function<void(uint64_t, bool)> nowSent;
  struct Waiting {
    uint8_t id;
    uint64_t to;
    uint32_t until;
  };
  std::deque<Waiting> waiting;
  uint8_t nextId = 0;
  uint64_t airUntil = 0;

  uint64_t station() const { return stationMac ? stationMac : baseMac; }
  uint64_t accessPoint() const { return apMac ? apMac : baseMac + 1; }
  WifiRadio() {
    tcp.send = [this](uint64_t to, const std::string &bytes, bool data) {
      sendIp(uint32_t(to), 0, bytes, uint8_t(data ? STREAM : STREAM | ACK));
    };
    phone.pipes.send = [this](uint64_t, const std::string &bytes, bool) {
      phone.later([this, bytes] {
        if (phoneIp) tcp.take(phoneIp, bytes);
      });
    };
  }
  bool isStation() const { return mode & WIFI_STATION; }
  bool isAccessPoint() const { return (mode & WIFI_ACCESS_POINT) && !apName.empty(); }
  uint32_t rate() const { return longRange ? 250000 : 1000000; }
  // Streams use the faster rates that both sides agree on, slower for a weak signal.
  uint32_t speed(uint8_t flags) const {
    if (!(flags & STREAM) || longRange || !rssi || rssi < -85) return rate();
    return rssi < -70 ? 6000000 : 24000000;
  }
  size_t guestCount() const { return guests.size() + (isAccessPoint() && phoneIp); }
  uint32_t ownIp(uint32_t to) const {
    if (isAccessPoint() && (!joined || (to & apMask) == (apIp & apMask))) return apIp;
    return joined ? stationIp : 0;
  }
  uint32_t resolve(std::string name) const {
    if (name.size() < 7 || name.substr(name.size() - 6) != ".local") return 0; // No internet.
    name.resize(name.size() - 6);
    if (name != peerHost) return 0;
    return joined && joined != PHONE_MAC ? gateway : guests.empty() ? 0 : (apIp & apMask) | 2;
  }
  // The source, the target and both ports, as in the headers of a real packet.
  bool sendIp(uint32_t to, uint32_t ports, const std::string &body, uint8_t flags) {
    const uint32_t head[3] = {ownIp(to), to, ports};
    if (!head[0]) return false;
    if (phoneIp && to == phoneIp) {
      if (launched && !(flags & ACK)) {
        ++stats.packets;
        stats.bytes += uint32_t(body.size());
      }
      if (flags & STREAM) phone.later([body, own = head[0]] { phone.pipes.take(own, body); });
      return true;
    }
    const bool everyone = (to & ~apMask) == ~apMask || (to & 0xff) == 0xff;
    AirFrame frame;
    frame.flags = flags;
    if (head[0] == apIp && isAccessPoint()) {
      if (flags & STREAM && guests.empty()) return false;
      frame.from = accessPoint();
      frame.to = guests.empty() || everyone ? WIFI_EVERYONE : guests.begin()->first;
    } else {
      if (joined == PHONE_MAC) return true;
      frame.from = station();
      frame.to = joined;
    }
    send(frame, std::string(reinterpret_cast<const char *>(head), 12) + body);
    return true;
  }
  // The phone joins the board's access point, or offers one to a station that has
  // found no other. A network of another name or password would still fit.
  void meetPhone() {
    if (phone.kind != Phone::WEB) return;
    const bool wants = isAccessPoint() || (isStation() && !stationName.empty() && (!joined || joined == PHONE_MAC));
    if (!wants || !phone.near()) {
      if (phoneIp && nowUs - phoneAt < 6000000 && wants) return phone.deliver();
      if (joined == PHONE_MAC) joined = 0;
      phoneIp = 0;
      phone.late.clear();
      if (!wants) phoneAt = nowUs;
      return;
    }
    if (!phoneIp && nowUs - phoneAt < 3000000) return;
    phoneAt = nowUs;
    if (isAccessPoint()) {
      phoneIp = (apIp & apMask) | ((apIp & 0xff) == 3 ? 4 : 3);
    } else {
      phoneIp = gateway = 0xc0a82b01;
      stationIp = fixedIp ? fixedIp : 0xc0a82b02;
      joined = PHONE_MAC;
      heardAp = nowUs;
      rssi = -60;
    }
    const uint32_t board = ownIp(phoneIp);
    char name[16];
    std::snprintf(name, sizeof(name), "%u.%u.%u.%u", board >> 24, board >> 16 & 255, board >> 8 & 255, board & 255);
    phone.stats.baud = 1;
    phone.browse(board, name);
    phone.deliver();
  }
  uint8_t send(AirFrame frame, const std::string &data) {
    frame.family = WIFI;
    frame.power = int8_t(power);
    frame.channel = channel;
    frame.rate = rate();
    frame.id = ++nextId;
    frame.size = uint16_t(data.size());
    // About 60 bytes of headers, the preamble and the wait for a free channel.
    const uint64_t start = max(airUntil, nowNs());
    airUntil = start + 500000 + (data.size() + 60) * 8000000000ull / speed(frame.flags);
    frame.startUs = flightUs(start);
    frame.endUs = flightUs(airUntil);
    if (launched && !(frame.flags & (ACK | BEACON | JOIN))) {
      ++stats.packets;
      stats.bytes += uint32_t(data.size());
    }
    airOut.push_back({frame, data});
    return frame.id;
  }
  void join() {
    if (!isStation() || !joined) return;
    AirFrame frame;
    frame.flags = JOIN;
    frame.from = station();
    frame.to = joined;
    send(frame, host);
  }
  // Called by the sketch's side once per sample, so callbacks may use every API.
  void tick() {
    if (isAccessPoint() && int32_t(nowUs - nextBeacon) >= 0) {
      nextBeacon = nowUs + 100000;
      AirFrame frame;
      frame.flags = BEACON;
      frame.from = accessPoint();
      frame.to = WIFI_EVERYONE;
      frame.key = apSecret.empty() ? 0 : hash16(apSecret.data(), apSecret.size());
      std::string data(4, 0);
      std::memcpy(&data[0], &apIp, 4);
      send(frame, data + apName + char(0) + host);
    }
    for (auto it = guests.begin(); it != guests.end();)
      it = nowUs - it->second > 6000000 ? guests.erase(it) : std::next(it);
    if (joined && joined != PHONE_MAC && nowUs - heardAp > 6000000) joined = 0;
    meetPhone();
    while (!waiting.empty() && int32_t(nowUs - waiting.front().until) >= 0) {
      const Waiting lost = waiting.front();
      waiting.pop_front();
      if (launched) ++stats.failed;
      if (nowSent) interrupt([&] { nowSent(lost.to, false); });
    }
    while (!inbox.empty() && !inInterrupt) {
      const Packet packet = inbox.front();
      inbox.pop_front();
      take(packet);
    }
    tcp.tick();
    if (!watchers.empty() && !inInterrupt) report();
  }
  // Events for WiFi.onEvent(), numbered as in the ESP32 core.
  std::vector<std::function<void(int)>> watchers;
  bool wasStation = false, wasAccessPoint = false;
  size_t knownGuests = 0;
  uint64_t knownPeer = 0;
  void report() {
    std::vector<int> events;
    if (isStation() && !wasStation) events.push_back(2);
    if (isAccessPoint() && !wasAccessPoint) events.push_back(10);
    if (joined && !knownPeer) events.insert(events.end(), {4, 7});
    if (!joined && knownPeer) events.push_back(5);
    if (guestCount() > knownGuests) events.insert(events.end(), {12, 14});
    if (guestCount() < knownGuests) events.push_back(13);
    wasStation = isStation();
    wasAccessPoint = isAccessPoint();
    knownPeer = joined;
    knownGuests = guestCount();
    const auto list = watchers;
    for (int id : events)
      for (const auto &call : list) interrupt([&] { call(id); });
  }
  void take(const Packet &packet) {
    const AirFrame &in = packet.frame;
    if (!started && mode == WIFI_IDLE) return;
    if (in.flags & BEACON) {
      const std::string names = packet.data.substr(4), name = names.substr(0, names.find(char(0)));
      if (!isStation() || name != stationName) return;
      if (joined && joined != in.from) return;
      const uint16_t key = stationSecret.empty() ? 0 : hash16(stationSecret.data(), stationSecret.size());
      if (key != in.key) return void(stats.key += launched);
      if (!isAccessPoint()) channel = in.channel; // The scan covers every channel.
      if (in.channel != channel) return void(stats.channel += launched);
      heardAp = nowUs;
      rssi = in.rssi;
      joined = in.from;
      peerHost = names.substr(min(names.size(), name.size() + 1));
      std::memcpy(&gateway, packet.data.data(), 4);
      stationIp = fixedIp ? fixedIp : (gateway & 0xffffff00) | 2;
      return join();
    }
    const bool everyone = in.to == WIFI_EVERYONE;
    const bool mine = (isStation() && in.to == station()) ||
                      ((mode & WIFI_ACCESS_POINT) && in.to == accessPoint());
    if (in.channel != channel) {
      if (!(in.flags & (ACK | JOIN))) stats.channel += launched;
      return;
    }
    if (in.rate != rate()) return void(stats.rate += launched);
    if (!mine && !everyone) {
      if (!(in.flags & (ACK | JOIN))) stats.address += launched;
      return;
    }
    if (in.flags & JOIN) {
      guests[in.from] = nowUs;
      peerHost = packet.data;
      rssi = in.rssi;
      return;
    }
    if (in.flags & STREAM) {
      uint32_t head[3];
      if (packet.data.size() < 12) return;
      std::memcpy(head, packet.data.data(), 12);
      rssi = in.rssi;
      if (launched && !(in.flags & ACK)) {
        ++stats.heard;
        stats.heardBytes += uint32_t(packet.data.size() - 12);
      }
      if (head[1] == ownIp(head[0])) tcp.take(head[0], packet.data.substr(12));
      return;
    }
    if (in.flags & ACK) {
      for (auto it = waiting.begin(); it != waiting.end(); ++it)
        if (it->id == in.id) {
          const uint64_t to = it->to;
          waiting.erase(it);
          stats.acked += launched;
          if (nowSent) interrupt([&] { nowSent(to, true); });
          break;
        }
      return;
    }
    if (mine) {
      AirFrame out;
      out.flags = ACK;
      out.from = in.to;
      out.to = in.from;
      const uint8_t used = send(out, "");
      airOut.back().frame.id = in.id;
      (void)used;
    }
    rssi = in.rssi;
    const auto &handler = in.flags & UDP ? udpReceived : nowReceived;
    if (!handler) return void(stats.deaf += launched);
    if (launched) {
      ++stats.heard;
      stats.heardBytes += uint32_t(packet.data.size());
      stats.taken += uint32_t(packet.data.size());
    }
    interrupt([&] { handler(packet); });
  }
};
inline WifiRadio wifi;
} // namespace uarc
