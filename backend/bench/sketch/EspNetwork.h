#pragma once
// WiFi, TCP, UDP and ESP-NOW between the two simulated boards and the phone. There is
// no internet.
#include "Arduino.h"
#include "EspSystem.h"

class IPAddress {
  uint32_t value = 0; // First number highest

 public:
  IPAddress() = default;
  IPAddress(uint8_t a, uint8_t b, uint8_t c, uint8_t d) : value(uint32_t(a) << 24 | b << 16 | c << 8 | d) {}
  static IPAddress of(uint32_t value) {
    IPAddress out;
    out.value = value;
    return out;
  }
  uint32_t number() const { return value; }
  uint8_t operator[](int i) const { return uint8_t(value >> (24 - 8 * i)); }
  bool operator==(const IPAddress &o) const { return value == o.value; }
  bool operator!=(const IPAddress &o) const { return value != o.value; }
  String toString() const {
    char out[16];
    std::snprintf(out, sizeof(out), "%u.%u.%u.%u", (*this)[0], (*this)[1], (*this)[2], (*this)[3]);
    return out;
  }
  bool fromString(const char *text) {
    unsigned a, b, c, d;
    if (std::sscanf(text, "%u.%u.%u.%u", &a, &b, &c, &d) != 4) return false;
    *this = IPAddress(uint8_t(a), uint8_t(b), uint8_t(c), uint8_t(d));
    return true;
  }
  friend std::ostream &operator<<(std::ostream &out, const IPAddress &v) { return out << v.toString(); }
};
const IPAddress INADDR_NONE;

enum wifi_mode_t { WIFI_MODE_NULL, WIFI_MODE_STA, WIFI_MODE_AP, WIFI_MODE_APSTA };
constexpr wifi_mode_t WIFI_OFF = WIFI_MODE_NULL, WIFI_STA = WIFI_MODE_STA, WIFI_AP = WIFI_MODE_AP,
                      WIFI_AP_STA = WIFI_MODE_APSTA;
enum wl_status_t { WL_IDLE_STATUS, WL_NO_SSID_AVAIL, WL_SCAN_COMPLETED, WL_CONNECTED, WL_CONNECT_FAILED,
                   WL_CONNECTION_LOST, WL_DISCONNECTED, WL_NO_SHIELD = 255 };
enum wifi_power_t {
  WIFI_POWER_19_5dBm = 78, WIFI_POWER_19dBm = 76, WIFI_POWER_18_5dBm = 74, WIFI_POWER_17dBm = 68,
  WIFI_POWER_15dBm = 60, WIFI_POWER_13dBm = 52, WIFI_POWER_11dBm = 44, WIFI_POWER_8_5dBm = 34,
  WIFI_POWER_7dBm = 28, WIFI_POWER_5dBm = 20, WIFI_POWER_2dBm = 8, WIFI_POWER_MINUS_1dBm = -4
};
enum wifi_interface_t { WIFI_IF_STA, WIFI_IF_AP };
constexpr wifi_interface_t ESP_IF_WIFI_STA = WIFI_IF_STA, ESP_IF_WIFI_AP = WIFI_IF_AP;
enum wifi_second_chan_t { WIFI_SECOND_CHAN_NONE, WIFI_SECOND_CHAN_ABOVE, WIFI_SECOND_CHAN_BELOW };
enum wifi_ps_type_t { WIFI_PS_NONE, WIFI_PS_MIN_MODEM, WIFI_PS_MAX_MODEM };
enum wifi_storage_t { WIFI_STORAGE_FLASH, WIFI_STORAGE_RAM };
constexpr uint8_t WIFI_PROTOCOL_11B = 1, WIFI_PROTOCOL_11G = 2, WIFI_PROTOCOL_11N = 4, WIFI_PROTOCOL_LR = 8;
constexpr esp_err_t ESP_ERR_WIFI_NOT_INIT = 0x3001, ESP_ERR_WIFI_NOT_STARTED = 0x3002;
struct wifi_init_config_t {};
#define WIFI_INIT_CONFIG_DEFAULT() \
  {}

inline esp_err_t esp_netif_init() { return ESP_OK; }
inline esp_err_t esp_event_loop_create_default() { return ESP_OK; }
inline esp_err_t esp_wifi_init(const wifi_init_config_t *) { return ESP_OK; }
inline esp_err_t esp_wifi_set_storage(wifi_storage_t) { return ESP_OK; }
inline esp_err_t esp_wifi_set_mode(wifi_mode_t mode) {
  uarc::wifi.mode = mode;
  return ESP_OK;
}
inline esp_err_t esp_wifi_start() {
  uarc::wifi.started = true;
  return ESP_OK;
}
inline esp_err_t esp_wifi_stop() {
  uarc::wifi.started = false;
  return ESP_OK;
}
inline esp_err_t esp_wifi_set_ps(wifi_ps_type_t) { return ESP_OK; }
inline esp_err_t esp_wifi_set_promiscuous(bool) { return ESP_OK; }
inline esp_err_t esp_wifi_set_channel(uint8_t channel, wifi_second_chan_t) {
  if (!uarc::wifi.mode) return ESP_ERR_WIFI_NOT_STARTED;
  if (channel < 1 || channel > 14) return ESP_ERR_INVALID_ARG;
  uarc::wifi.channel = channel;
  return ESP_OK;
}
inline esp_err_t esp_wifi_get_channel(uint8_t *channel, wifi_second_chan_t *second) {
  *channel = uint8_t(uarc::wifi.channel);
  if (second) *second = WIFI_SECOND_CHAN_NONE;
  return ESP_OK;
}
inline esp_err_t esp_wifi_set_max_tx_power(int8_t quarters) {
  uarc::wifi.power = quarters / 4;
  return ESP_OK;
}
inline esp_err_t esp_wifi_set_protocol(wifi_interface_t, uint8_t which) {
  uarc::wifi.longRange = which == WIFI_PROTOCOL_LR;
  return ESP_OK;
}
inline esp_err_t esp_wifi_set_mac(wifi_interface_t which, const uint8_t *mac) {
  if (!mac || mac[0] & 1) return ESP_ERR_INVALID_ARG; // A group address is no station.
  (which == WIFI_IF_AP ? uarc::wifi.apMac : uarc::wifi.stationMac) = uarc::macNumber(mac);
  return ESP_OK;
}
inline esp_err_t esp_wifi_get_mac(wifi_interface_t which, uint8_t *mac) {
  uarc::macBytes(which == WIFI_IF_AP ? uarc::wifi.accessPoint() : uarc::wifi.station(), mac);
  return ESP_OK;
}

enum arduino_event_id_t {
  ARDUINO_EVENT_WIFI_READY, ARDUINO_EVENT_WIFI_SCAN_DONE, ARDUINO_EVENT_WIFI_STA_START, ARDUINO_EVENT_WIFI_STA_STOP,
  ARDUINO_EVENT_WIFI_STA_CONNECTED, ARDUINO_EVENT_WIFI_STA_DISCONNECTED, ARDUINO_EVENT_WIFI_STA_AUTHMODE_CHANGE,
  ARDUINO_EVENT_WIFI_STA_GOT_IP, ARDUINO_EVENT_WIFI_STA_GOT_IP6, ARDUINO_EVENT_WIFI_STA_LOST_IP,
  ARDUINO_EVENT_WIFI_AP_START, ARDUINO_EVENT_WIFI_AP_STOP, ARDUINO_EVENT_WIFI_AP_STACONNECTED,
  ARDUINO_EVENT_WIFI_AP_STADISCONNECTED, ARDUINO_EVENT_WIFI_AP_STAIPASSIGNED, ARDUINO_EVENT_MAX = 64
};
struct arduino_event_info_t {
  struct {
    uint8_t reason = 0;
  } wifi_sta_disconnected;
};
using WiFiEvent_t = arduino_event_id_t;
using WiFiEventInfo_t = arduino_event_info_t;
class WiFiClass {
  static String text(uint64_t mac) {
    uint8_t b[6];
    uarc::macBytes(mac, b);
    char out[18];
    std::snprintf(out, sizeof(out), "%02X:%02X:%02X:%02X:%02X:%02X", b[0], b[1], b[2], b[3], b[4], b[5]);
    return out;
  }

 public:
  bool mode(wifi_mode_t mode) {
    uarc::wifi.mode = mode;
    uarc::wifi.started = mode != WIFI_OFF;
    if (!(mode & WIFI_STA)) uarc::wifi.joined = 0;
    return true;
  }
  wifi_mode_t getMode() { return wifi_mode_t(uarc::wifi.mode); }
  void persistent(bool) {}
  bool setSleep(bool) { return true; }
  bool setSleep(wifi_ps_type_t) { return true; }
  bool setAutoReconnect(bool) { return true; }
  bool setHostname(const char *) { return true; }
  const char *getHostname() { return "esp32"; }
  bool softAPsetHostname(const char *) { return true; }
  bool setTxPower(wifi_power_t power) {
    uarc::wifi.power = int(power) / 4;
    return true;
  }
  wifi_power_t getTxPower() { return wifi_power_t(uarc::wifi.power * 4); }
  int32_t channel() { return int32_t(uarc::wifi.channel); }
  bool setChannel(uint8_t channel) { return esp_wifi_set_channel(channel, WIFI_SECOND_CHAN_NONE) == ESP_OK; }

  bool softAP(const char *name, const char *secret = nullptr, int channel = 1, int = 0, int = 4) {
    const std::string word = secret ? secret : "";
    if (!name || !*name || (!word.empty() && word.size() < 8)) return false; // As WPA2 demands.
    auto &w = uarc::wifi;
    w.mode |= WIFI_AP;
    w.started = true;
    w.apName = name;
    w.apSecret = word;
    if (!w.joined) w.channel = uint32_t(channel);
    return true;
  }
  bool softAP(const String &name, const String &secret = "", int channel = 1, int hidden = 0, int most = 4) {
    return softAP(name.c_str(), secret.c_str(), channel, hidden, most);
  }
  bool softAPConfig(IPAddress ip, IPAddress, IPAddress mask) {
    uarc::wifi.apIp = ip.number();
    uarc::wifi.apMask = mask.number();
    return true;
  }
  IPAddress softAPIP() { return IPAddress::of(uarc::wifi.apIp); }
  bool softAPdisconnect(bool off = false) {
    uarc::wifi.apName.clear();
    uarc::wifi.guests.clear();
    if (off) uarc::wifi.mode &= ~int(WIFI_AP);
    return true;
  }
  uint8_t softAPgetStationNum() { return uint8_t(uarc::wifi.guestCount()); }
  String softAPSSID() { return String(uarc::wifi.apName); }
  String softAPmacAddress() { return text(uarc::wifi.accessPoint()); }
  uint8_t *softAPmacAddress(uint8_t *mac) {
    uarc::macBytes(uarc::wifi.accessPoint(), mac);
    return mac;
  }

  wl_status_t begin(const char *name, const char *secret = nullptr, int = 0, const uint8_t * = nullptr, bool = true) {
    auto &w = uarc::wifi;
    w.mode |= WIFI_STA;
    w.started = true;
    w.stationName = name ? name : "";
    w.stationSecret = secret ? secret : "";
    w.joined = 0;
    return status();
  }
  wl_status_t begin(const String &name, const String &secret = "") { return begin(name.c_str(), secret.c_str()); }
  bool config(IPAddress ip, IPAddress, IPAddress, IPAddress = {}, IPAddress = {}) {
    uarc::wifi.fixedIp = ip.number();
    return true;
  }
  wl_status_t status() {
    uarc::spend(1);
    return uarc::wifi.joined ? WL_CONNECTED : uarc::wifi.stationName.empty() ? WL_DISCONNECTED : WL_NO_SSID_AVAIL;
  }
  bool isConnected() { return status() == WL_CONNECTED; }
  uint8_t waitForConnectResult(unsigned long ms = 60000) {
    for (unsigned long t = 0; t < ms && !isConnected(); t += 10) delay(10);
    return status();
  }
  bool disconnect(bool off = false, bool = false) {
    uarc::wifi.stationName.clear();
    uarc::wifi.joined = 0;
    if (off) uarc::wifi.mode &= ~int(WIFI_STA);
    return true;
  }
  bool reconnect() { return true; }
  int8_t RSSI() { return uarc::wifi.joined ? int8_t(uarc::wifi.rssi) : 0; }
  String SSID() { return String(uarc::wifi.joined ? uarc::wifi.stationName : ""); }
  IPAddress localIP() { return IPAddress::of(uarc::wifi.joined ? uarc::wifi.stationIp : 0); }
  IPAddress gatewayIP() { return IPAddress::of(uarc::wifi.gateway); }
  String macAddress() { return text(uarc::wifi.station()); }
  uint8_t *macAddress(uint8_t *mac) {
    uarc::macBytes(uarc::wifi.station(), mac);
    return mac;
  }
  int16_t scanNetworks() { return 0; }
  // The callback runs with the next sample. It may take the event alone or its details.
  template <class F> int onEvent(F call, arduino_event_id_t only = ARDUINO_EVENT_MAX) {
    uarc::wifi.watchers.push_back([call, only](int id) {
      if (only != ARDUINO_EVENT_MAX && id != only) return;
      if constexpr (std::is_invocable_v<F, arduino_event_id_t>)
        call(arduino_event_id_t(id));
      else
        call(arduino_event_id_t(id), arduino_event_info_t{});
    });
    return int(uarc::wifi.watchers.size());
  }
  int hostByName(const char *name, IPAddress &out) {
    if (out.fromString(name)) return 1;
    out = IPAddress::of(uarc::wifi.resolve(name));
    return out != IPAddress();
  }
};
inline WiFiClass WiFi;

// Datagrams between the access point and its station.
class WiFiUDP : public Stream {
  struct Datagram {
    uint32_t from;
    uint16_t port;
    std::string data;
  };
  static inline std::map<uint16_t, WiFiUDP *> open;
  std::deque<Datagram> waiting;
  Datagram now{};
  size_t at = 0;
  uint16_t port = 0;
  std::string out;
  uint32_t to = 0;
  uint16_t toPort = 0;

 public:
  using Print::write;
  ~WiFiUDP() { stop(); }
  uint8_t begin(uint16_t local) {
    port = local;
    open[local] = this;
    uarc::wifi.udpReceived = [](const uarc::Packet &packet) {
      uint32_t head[3];
      if (packet.data.size() < 12) return;
      std::memcpy(head, packet.data.data(), 12);
      if (head[1] != uarc::wifi.ownIp(head[0]) && (head[1] & 0xff) != 0xff) return;
      const auto found = open.find(uint16_t(head[2]));
      if (found == open.end()) return;
      auto &list = found->second->waiting;
      if (list.size() < 16) list.push_back({head[0], uint16_t(head[2] >> 16), packet.data.substr(12)});
    };
    return 1;
  }
  uint8_t begin(IPAddress, uint16_t local) { return begin(local); }
  void stop() {
    if (open.count(port) && open[port] == this) open.erase(port);
  }
  int beginPacket(IPAddress ip, uint16_t remote) {
    to = ip.number();
    toPort = remote;
    out.clear();
    return 1;
  }
  int beginPacket(const char *text, uint16_t remote) {
    IPAddress ip;
    if (!ip.fromString(text)) ip = IPAddress::of(uarc::wifi.resolve(text));
    return ip != IPAddress() && beginPacket(ip, remote);
  }
  size_t write(uint8_t b) override {
    out += char(b);
    return 1;
  }
  int endPacket() {
    if (out.size() > 1460) return 0;
    uarc::spend(50);
    return uarc::wifi.sendIp(to, uint32_t(port) << 16 | toPort, out, uarc::UDP);
  }
  int parsePacket() {
    uarc::spend(5);
    at = 0;
    now = {};
    if (waiting.empty()) return 0;
    now = waiting.front();
    waiting.pop_front();
    return int(now.data.size());
  }
  int available() override { return int(now.data.size() - at); }
  int peek() override { return available() ? byte(now.data[at]) : -1; }
  int read() override { return available() ? byte(now.data[at++]) : -1; }
  int read(uint8_t *out, size_t n) {
    const size_t count = min(n, size_t(available()));
    std::memcpy(out, now.data.data() + at, count);
    at += count;
    return int(count);
  }
  int read(char *out, size_t n) { return read(reinterpret_cast<uint8_t *>(out), n); }
  IPAddress remoteIP() { return IPAddress::of(now.from); }
  uint16_t remotePort() { return now.port; }
};

// One end of a TCP stream. Copies share it, and the last one closes it.
class WiFiClient : public Stream {
  std::shared_ptr<uarc::Socket> socket;
  static uarc::Pipes &tcp() { return uarc::wifi.tcp; }
  uarc::Pipe *pipe() const { return socket ? socket->pipe.get() : nullptr; }

 public:
  WiFiClient() = default;
  explicit WiFiClient(uarc::PipePtr p) {
    if (p) socket = std::make_shared<uarc::Socket>(tcp(), p);
  }
  int connect(IPAddress ip, uint16_t port, int32_t timeout = 3000) {
    socket = nullptr;
    uarc::spend(200);
    if (!uarc::wifi.ownIp(ip.number())) return 0;
    auto p = tcp().connect(ip.number(), port);
    uarc::waitFor(p.get(), uint32_t(timeout), [&] { return p->state != uarc::Pipe::OPENING; });
    if (p->state != uarc::Pipe::OPEN) {
      p->state = uarc::Pipe::CLOSED;
      return 0;
    }
    socket = std::make_shared<uarc::Socket>(tcp(), p);
    return 1;
  }
  int connect(const char *host, uint16_t port, int32_t timeout = 3000) {
    IPAddress ip;
    if (ip.fromString(host)) return connect(ip, port, timeout);
    if (const uint32_t found = uarc::wifi.resolve(host)) return connect(IPAddress::of(found), port, timeout);
    delay(100); // The name is unknown, since there is no internet.
    return 0;
  }
  int connect(const String &host, uint16_t port, int32_t timeout = 3000) { return connect(host.c_str(), port, timeout); }
  using Print::write;
  size_t write(uint8_t b) override { return write(&b, 1); }
  // Blocks while the send buffer is full, as the ESP32 does.
  size_t write(const uint8_t *data, size_t n) override {
    uarc::spend(20);
    size_t done = 0;
    while (done < n) {
      auto *p = pipe();
      if (!p || p->state != uarc::Pipe::OPEN || p->ending) break;
      const size_t room = uarc::Pipes::WINDOW - min(uarc::Pipes::WINDOW, p->out.size());
      const size_t part = min(room, n - done);
      p->out.append(reinterpret_cast<const char *>(data) + done, part);
      done += part;
      tcp().push(*p);
      if (done < n && !part &&
          !uarc::waitFor(p, 10000, [&] { return p->state != uarc::Pipe::OPEN || p->out.size() < uarc::Pipes::WINDOW; })) {
        stop(); // Nobody took anything for 10 s.
        break;
      }
    }
    return done;
  }
  size_t write_P(const char *data, size_t n) { return write(reinterpret_cast<const uint8_t *>(data), n); }
  template <class Source> size_t write(Source &from, std::enable_if_t<std::is_base_of_v<Stream, Source>> * = nullptr) {
    size_t n = 0;
    for (int c; (c = from.read()) >= 0;) n += write(uint8_t(c));
    return n;
  }
  int available() override {
    uarc::spend(2);
    return pipe() ? int(pipe()->in.size()) : 0;
  }
  int peek() override { return pipe() && !pipe()->in.empty() ? byte(pipe()->in[0]) : -1; }
  int read(uint8_t *out, size_t n) {
    uarc::spend(2);
    if (!pipe() || pipe()->in.empty()) return pipe() ? 0 : -1;
    const std::string data = tcp().read(*pipe(), n);
    std::memcpy(out, data.data(), data.size());
    if (uarc::launched) uarc::wifi.stats.taken += uint32_t(data.size());
    return int(data.size());
  }
  int read(char *out, size_t n) { return read(reinterpret_cast<uint8_t *>(out), n); }
  int read() override {
    uint8_t b;
    return read(&b, 1) == 1 ? b : -1;
  }
  int timedRead() override {
    if (auto *p = pipe())
      uarc::waitFor(p, waitMs, [&] { return !p->in.empty() || p->ended || p->state != uarc::Pipe::OPEN; });
    return read();
  }
  void clear() {
    if (pipe()) tcp().read(*pipe(), pipe()->in.size());
  }
  // Still true while unread bytes wait, even after the other side has closed.
  uint8_t connected() {
    uarc::spend(5);
    const auto *p = pipe();
    return p && (!p->in.empty() || (p->state == uarc::Pipe::OPEN && !p->ended && !p->ending));
  }
  explicit operator bool() { return connected(); }
  void stop() {
    if (pipe()) tcp().finish(*pipe());
    socket = nullptr;
  }
  int setNoDelay(bool) { return 0; }
  int setSocketOption(int, char *, size_t) { return 0; }
  int fd() const { return pipe() ? pipe()->port : -1; }
  IPAddress remoteIP() const { return IPAddress::of(pipe() ? uint32_t(pipe()->peer) : 0); }
  uint16_t remotePort() const { return pipe() ? pipe()->remote : 0; }
  IPAddress localIP() const { return IPAddress::of(pipe() ? uarc::wifi.ownIp(uint32_t(pipe()->peer)) : 0); }
  uint16_t localPort() const { return pipe() ? pipe()->port : 0; }
  bool operator==(const WiFiClient &o) const { return socket == o.socket; }
  bool operator!=(const WiFiClient &o) const { return socket != o.socket; }
};
using NetworkClient = WiFiClient;
class WiFiServer {
  uint16_t port;

 public:
  explicit WiFiServer(uint16_t at = 80, uint8_t = 4) : port(at) {}
  WiFiServer(const IPAddress &, uint16_t at = 80, uint8_t = 4) : port(at) {}
  void begin(uint16_t at = 0) {
    if (at) port = at;
    uarc::wifi.tcp.doors[port];
  }
  WiFiClient accept() {
    uarc::spend(10);
    return WiFiClient(uarc::wifi.tcp.accept(port));
  }
  WiFiClient available() { return accept(); }
  bool hasClient() {
    uarc::spend(5);
    const auto door = uarc::wifi.tcp.doors.find(port);
    return door != uarc::wifi.tcp.doors.end() && !door->second.empty();
  }
  void setNoDelay(bool) {}
  void setTimeout(uint32_t) {}
  void end() { uarc::wifi.tcp.doors.erase(port); }
  void stop() { end(); }
  void close() { end(); }
  explicit operator bool() const { return uarc::wifi.tcp.doors.count(port) != 0; }
};
using NetworkServer = WiFiServer;

// ESP-NOW
constexpr int ESP_NOW_ETH_ALEN = 6, ESP_NOW_KEY_LEN = 16, ESP_NOW_MAX_DATA_LEN = 250,
              ESP_NOW_MAX_TOTAL_PEER_NUM = 20;
constexpr esp_err_t ESP_ERR_ESPNOW_BASE = 0x3064, ESP_ERR_ESPNOW_NOT_INIT = 0x3065,
                    ESP_ERR_ESPNOW_ARG = 0x3066, ESP_ERR_ESPNOW_NO_MEM = 0x3067,
                    ESP_ERR_ESPNOW_FULL = 0x3068, ESP_ERR_ESPNOW_NOT_FOUND = 0x3069,
                    ESP_ERR_ESPNOW_INTERNAL = 0x306a, ESP_ERR_ESPNOW_EXIST = 0x306b,
                    ESP_ERR_ESPNOW_IF = 0x306c, ESP_ERR_ESPNOW_CHAN = 0x306d;
enum esp_now_send_status_t { ESP_NOW_SEND_SUCCESS, ESP_NOW_SEND_FAIL };
struct esp_now_peer_info_t {
  uint8_t peer_addr[6];
  uint8_t lmk[16];
  uint8_t channel;
  wifi_interface_t ifidx;
  bool encrypt;
  void *priv;
};
using esp_now_peer_info = esp_now_peer_info_t;
struct esp_now_peer_num_t {
  int total_num, encrypt_num;
};
struct wifi_pkt_rx_ctrl_t {
  int rssi;
  unsigned channel;
};
struct esp_now_recv_info_t {
  uint8_t *src_addr, *des_addr;
  wifi_pkt_rx_ctrl_t *rx_ctrl;
};
using esp_now_recv_info = esp_now_recv_info_t;
struct esp_now_send_info_t {
  uint8_t *des_addr;
};
using wifi_tx_info_t = esp_now_send_info_t;
// Callbacks changed their first argument between the 2.x and 3.x cores. Take both.
struct esp_now_recv_cb_t {
  std::function<void(const esp_now_recv_info_t *, const uint8_t *, int)> call;
  esp_now_recv_cb_t(std::nullptr_t = nullptr) {}
  template <class F, class = std::enable_if_t<!std::is_same_v<std::decay_t<F>, esp_now_recv_cb_t>>>
  esp_now_recv_cb_t(F f) {
    if constexpr (std::is_invocable_v<F, const esp_now_recv_info_t *, const uint8_t *, int>)
      call = f;
    else
      call = [f](const esp_now_recv_info_t *info, const uint8_t *data, int n) { f(info->src_addr, data, n); };
  }
};
struct esp_now_send_cb_t {
  std::function<void(uint8_t *, esp_now_send_status_t)> call;
  esp_now_send_cb_t(std::nullptr_t = nullptr) {}
  template <class F, class = std::enable_if_t<!std::is_same_v<std::decay_t<F>, esp_now_send_cb_t>>>
  esp_now_send_cb_t(F f) {
    if constexpr (std::is_invocable_v<F, const uint8_t *, esp_now_send_status_t>)
      call = f;
    else
      call = [f](uint8_t *mac, esp_now_send_status_t status) {
        esp_now_send_info_t info{mac};
        f(&info, status);
      };
  }
};
namespace uarc {
struct EspNow {
  bool ready = false;
  std::map<uint64_t, esp_now_peer_info_t> peers;
  uint16_t master = 0;
  uint16_t key(const esp_now_peer_info_t &peer) const {
    return peer.encrypt ? uint16_t(hash16(peer.lmk, 16) ^ master) | 1 : 0;
  }
};
inline EspNow espNow;
} // namespace uarc
inline esp_err_t esp_now_init() {
  if (!uarc::wifi.mode) return ESP_ERR_WIFI_NOT_INIT; // WiFi.mode() must come first.
  uarc::espNow.ready = true;
  return ESP_OK;
}
inline esp_err_t esp_now_deinit() {
  uarc::espNow = {};
  uarc::wifi.nowReceived = nullptr;
  uarc::wifi.nowSent = nullptr;
  return ESP_OK;
}
inline esp_err_t esp_now_set_pmk(const uint8_t *key) {
  uarc::espNow.master = uarc::hash16(key, 16);
  return ESP_OK;
}
inline esp_err_t esp_now_add_peer(const esp_now_peer_info_t *peer) {
  auto &now = uarc::espNow;
  if (!now.ready) return ESP_ERR_ESPNOW_NOT_INIT;
  if (!peer) return ESP_ERR_ESPNOW_ARG;
  const uint64_t mac = uarc::macNumber(peer->peer_addr);
  if (now.peers.count(mac)) return ESP_ERR_ESPNOW_EXIST;
  if (now.peers.size() >= 20) return ESP_ERR_ESPNOW_FULL;
  now.peers[mac] = *peer;
  return ESP_OK;
}
inline esp_err_t esp_now_mod_peer(const esp_now_peer_info_t *peer) {
  const uint64_t mac = uarc::macNumber(peer->peer_addr);
  if (!uarc::espNow.peers.count(mac)) return ESP_ERR_ESPNOW_NOT_FOUND;
  uarc::espNow.peers[mac] = *peer;
  return ESP_OK;
}
inline esp_err_t esp_now_del_peer(const uint8_t *mac) {
  return uarc::espNow.peers.erase(uarc::macNumber(mac)) ? ESP_OK : ESP_ERR_ESPNOW_NOT_FOUND;
}
inline bool esp_now_is_peer_exist(const uint8_t *mac) { return uarc::espNow.peers.count(uarc::macNumber(mac)); }
inline esp_err_t esp_now_get_peer_num(esp_now_peer_num_t *out) {
  *out = {int(uarc::espNow.peers.size()), 0};
  return ESP_OK;
}
inline esp_err_t esp_now_register_recv_cb(esp_now_recv_cb_t handler) {
  if (!uarc::espNow.ready) return ESP_ERR_ESPNOW_NOT_INIT;
  uarc::wifi.nowReceived = [call = handler.call](const uarc::Packet &packet) {
    const uint64_t from = packet.frame.from;
    const auto peer = uarc::espNow.peers.find(from);
    const uint16_t key = peer == uarc::espNow.peers.end() ? 0 : uarc::espNow.key(peer->second);
    if (packet.frame.key != key) {
      uarc::wifi.stats.key += uarc::launched;
      return;
    }
    uint8_t source[6], target[6];
    uarc::macBytes(from, source);
    uarc::macBytes(packet.frame.to, target);
    wifi_pkt_rx_ctrl_t radio{packet.frame.rssi, packet.frame.channel};
    const esp_now_recv_info_t info{source, target, &radio};
    call(&info, reinterpret_cast<const uint8_t *>(packet.data.data()), int(packet.data.size()));
  };
  return ESP_OK;
}
inline esp_err_t esp_now_register_send_cb(esp_now_send_cb_t handler) {
  if (!uarc::espNow.ready) return ESP_ERR_ESPNOW_NOT_INIT;
  uarc::wifi.nowSent = [call = handler.call](uint64_t to, bool good) {
    uint8_t mac[6];
    uarc::macBytes(to, mac);
    call(mac, good ? ESP_NOW_SEND_SUCCESS : ESP_NOW_SEND_FAIL);
  };
  return ESP_OK;
}
inline esp_err_t esp_now_unregister_recv_cb() {
  uarc::wifi.nowReceived = nullptr;
  return ESP_OK;
}
inline esp_err_t esp_now_unregister_send_cb() {
  uarc::wifi.nowSent = nullptr;
  return ESP_OK;
}
inline esp_err_t esp_now_send(const uint8_t *mac, const uint8_t *data, size_t n) {
  auto &now = uarc::espNow;
  auto &w = uarc::wifi;
  if (!now.ready) return ESP_ERR_ESPNOW_NOT_INIT;
  if (!data || !n || n > 250) return ESP_ERR_ESPNOW_ARG;
  if (!mac) { // Every peer in turn
    esp_err_t worst = now.peers.empty() ? ESP_ERR_ESPNOW_NOT_FOUND : ESP_OK;
    for (const auto &[to, peer] : now.peers)
      if (const esp_err_t code = esp_now_send(peer.peer_addr, data, n)) worst = code;
    return worst;
  }
  const uint64_t to = uarc::macNumber(mac);
  const auto peer = now.peers.find(to);
  if (peer == now.peers.end()) return ESP_ERR_ESPNOW_NOT_FOUND;
  if (peer->second.channel && peer->second.channel != w.channel) return ESP_ERR_ESPNOW_CHAN;
  const bool viaAp = peer->second.ifidx == WIFI_IF_AP;
  if (!(w.mode & (viaAp ? WIFI_AP : WIFI_STA))) return ESP_ERR_ESPNOW_IF;
  if (w.waiting.size() >= 16) return ESP_ERR_ESPNOW_NO_MEM;
  uarc::AirFrame frame;
  frame.from = viaAp ? w.accessPoint() : w.station();
  frame.to = to;
  frame.key = now.key(peer->second);
  const uint8_t id = w.send(frame, std::string(reinterpret_cast<const char *>(data), n));
  if (to == uarc::WIFI_EVERYONE) { // Nobody confirms a broadcast.
    if (w.nowSent) w.nowSent(to, true);
  } else {
    w.waiting.push_back({id, to, uint32_t(w.airUntil / 1000) + 30000});
  }
  uarc::spend(50);
  return ESP_OK;
}
