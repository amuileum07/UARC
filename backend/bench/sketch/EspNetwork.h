#pragma once
// WiFi, UDP and ESP-NOW between the two simulated boards. There is no internet, no
// browser and no TCP: a web server starts, but no request ever reaches it.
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
  uint8_t softAPgetStationNum() { return uint8_t(uarc::wifi.guests.size()); }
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
  bool config(IPAddress, IPAddress, IPAddress, IPAddress = {}, IPAddress = {}) { return true; }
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
  template <class... Args> int onEvent(Args...) { return 0; }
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
  static uint32_t own() {
    return uarc::wifi.isAccessPoint() ? uarc::wifi.apIp : uarc::wifi.joined ? uarc::wifi.stationIp : 0;
  }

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
      if (head[1] != own() && (head[1] & 0xff) != 0xff) return;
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
    return ip.fromString(text) ? beginPacket(ip, remote) : 0;
  }
  size_t write(uint8_t b) override {
    out += char(b);
    return 1;
  }
  int endPacket() {
    auto &w = uarc::wifi;
    if (!own() || out.size() > 1460) return 0;
    uarc::spend(50);
    const uint32_t head[3] = {own(), to, uint32_t(port) << 16 | toPort};
    const std::string data = std::string(reinterpret_cast<const char *>(head), 12) + out;
    uarc::AirFrame frame;
    frame.flags = uarc::UDP;
    frame.from = w.isAccessPoint() ? w.accessPoint() : w.station();
    frame.to = w.isAccessPoint() ? (w.guests.empty() || (to & 0xff) == 0xff ? uarc::WIFI_EVERYONE : w.guests.begin()->first)
                                 : w.joined;
    w.send(frame, data);
    return 1;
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

// TCP never connects, so that code around it still builds and runs.
class WiFiClient : public Stream {
 public:
  using Print::write;
  size_t write(uint8_t) override { return 0; }
  int available() override { return 0; }
  int read() override { return -1; }
  int peek() override { return -1; }
  template <class Host> int connect(Host, uint16_t, int = 0) {
    delay(1);
    return 0;
  }
  uint8_t connected() { return 0; }
  void stop() {}
  explicit operator bool() const { return false; }
};
class WiFiServer {
 public:
  explicit WiFiServer(uint16_t = 80, uint8_t = 4) {}
  void begin(uint16_t = 0) {}
  WiFiClient available() { return {}; }
  WiFiClient accept() { return {}; }
  bool hasClient() { return false; }
  void setNoDelay(bool) {}
  void stop() {}
};

enum HTTPMethod { HTTP_ANY, HTTP_GET, HTTP_POST, HTTP_PUT, HTTP_DELETE, HTTP_OPTIONS, HTTP_HEAD, HTTP_PATCH };
enum HTTPUploadStatus { UPLOAD_FILE_START, UPLOAD_FILE_WRITE, UPLOAD_FILE_END, UPLOAD_FILE_ABORTED };
constexpr size_t CONTENT_LENGTH_UNKNOWN = size_t(-1);
struct HTTPUpload {
  HTTPUploadStatus status = UPLOAD_FILE_END;
  String filename, name, type;
  size_t totalSize = 0, currentSize = 0;
  uint8_t buf[1436] = {};
};
class WebServer {
  HTTPUpload none;

 public:
  using THandlerFunction = std::function<void()>;
  explicit WebServer(int = 80) {}
  void on(const String &, THandlerFunction) {}
  void on(const String &, HTTPMethod, THandlerFunction, THandlerFunction = {}) {}
  void onNotFound(THandlerFunction) {}
  template <class... Args> void serveStatic(Args &&...) {}
  void begin(uint16_t = 0) {}
  void stop() {}
  void close() {}
  void handleClient() { uarc::spend(20); }
  void enableCORS(bool = true) {}
  String uri() { return ""; }
  HTTPMethod method() { return HTTP_GET; }
  template <class T> String arg(T) { return ""; }
  String argName(int) { return ""; }
  int args() { return 0; }
  bool hasArg(const String &) { return false; }
  String header(const String &) { return ""; }
  bool hasHeader(const String &) { return false; }
  String hostHeader() { return ""; }
  template <class... Args> void collectHeaders(Args &&...) {}
  bool authenticate(const char *, const char *) { return false; }
  void requestAuthentication() {}
  template <class... Args> void send(Args &&...) {}
  template <class... Args> void send_P(Args &&...) {}
  template <class... Args> void sendHeader(Args &&...) {}
  template <class... Args> void sendContent(Args &&...) {}
  template <class... Args> void sendContent_P(Args &&...) {}
  void setContentLength(size_t) {}
  template <class... Args> size_t streamFile(Args &&...) { return 0; }
  HTTPUpload &upload() { return none; }
  WiFiClient client() { return {}; }
};
class DNSServer {
 public:
  template <class... Args> bool start(Args &&...) { return true; }
  void stop() {}
  void processNextRequest() {}
};
struct MDNSResponder {
  bool begin(const char *) { return true; }
  template <class... Args> bool addService(Args &&...) { return true; }
};
inline MDNSResponder MDNS;
class HTTPClient {
 public:
  template <class... Args> bool begin(Args &&...) { return true; }
  template <class... Args> void addHeader(Args &&...) {}
  int GET() { return -1; }
  template <class... Args> int POST(Args &&...) { return -1; }
  String getString() { return ""; }
  void setTimeout(int) {}
  void end() {}
};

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
