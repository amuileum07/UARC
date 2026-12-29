#pragma once
// The ESP32's own 2.4 GHz radio: access point, station, UDP and ESP-NOW packets.
// Nothing here reaches the PC's network. Only the other simulated board hears it.
#include "RadioModules.h"
#include <map>

namespace uarc {
enum WifiMode : int { WIFI_IDLE, WIFI_STATION, WIFI_ACCESS_POINT, WIFI_BOTH };
constexpr uint64_t WIFI_EVERYONE = 0xffffffffffff;

struct WifiRadio {
  int mode = WIFI_IDLE;
  uint32_t channel = 1, bitRate = 1000000;
  int power = 19;
  bool started = false, longRange = false;
  std::string apName, apSecret, stationName, stationSecret;
  uint32_t apIp = 0xc0a80401, apMask = 0xffffff00, stationIp = 0, gateway = 0;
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
  bool isStation() const { return mode & WIFI_STATION; }
  bool isAccessPoint() const { return (mode & WIFI_ACCESS_POINT) && !apName.empty(); }
  uint32_t rate() const { return longRange ? 250000 : 1000000; }
  uint8_t send(AirFrame frame, const std::string &data) {
    frame.family = WIFI;
    frame.power = int8_t(power);
    frame.channel = channel;
    frame.rate = rate();
    frame.id = ++nextId;
    frame.size = uint16_t(data.size());
    // About 60 bytes of headers, the preamble and the wait for a free channel.
    const uint64_t start = max(airUntil, nowNs());
    airUntil = start + 500000 + (data.size() + 60) * 8000000000ull / rate();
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
    send(frame, "");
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
      send(frame, data + apName);
    }
    for (auto it = guests.begin(); it != guests.end();)
      it = nowUs - it->second > 6000000 ? guests.erase(it) : std::next(it);
    if (joined && nowUs - heardAp > 6000000) joined = 0;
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
  }
  void take(const Packet &packet) {
    const AirFrame &in = packet.frame;
    if (!started && mode == WIFI_IDLE) return;
    if (in.flags & BEACON) {
      const std::string name = packet.data.substr(4);
      if (!isStation() || name != stationName) return;
      if (joined && joined != in.from) return;
      const uint16_t key = stationSecret.empty() ? 0 : hash16(stationSecret.data(), stationSecret.size());
      if (key != in.key) return void(stats.key += launched);
      if (!isAccessPoint()) channel = in.channel; // The scan covers every channel.
      if (in.channel != channel) return void(stats.channel += launched);
      heardAp = nowUs;
      rssi = in.rssi;
      joined = in.from;
      std::memcpy(&gateway, packet.data.data(), 4);
      stationIp = (gateway & 0xffffff00) | 2;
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
      stats.taken = stats.heardBytes;
    }
    interrupt([&] { handler(packet); });
  }
};
inline WifiRadio wifi;
} // namespace uarc
