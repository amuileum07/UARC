#pragma once
// The ESP32 core's Bluetooth Low Energy classes, and the same ones under NimBLE's
// names. Both libraries changed their callbacks between versions, so each kind is called.
#include "Arduino.h"
#include "EspSystem.h"
#include "BluetoothRadio.h"

using esp_bd_addr_t = uint8_t[6];
using esp_gatt_if_t = uint8_t;
enum esp_power_level_t { // In steps of 3 dBm
  ESP_PWR_LVL_N24 = -8, ESP_PWR_LVL_N21, ESP_PWR_LVL_N18, ESP_PWR_LVL_N15, ESP_PWR_LVL_N12, ESP_PWR_LVL_N9,
  ESP_PWR_LVL_N6, ESP_PWR_LVL_N3, ESP_PWR_LVL_N0, ESP_PWR_LVL_P3, ESP_PWR_LVL_P6, ESP_PWR_LVL_P9,
  ESP_PWR_LVL_P12, ESP_PWR_LVL_P15, ESP_PWR_LVL_P18, ESP_PWR_LVL_P21, ESP_PWR_LVL_P20 = ESP_PWR_LVL_P21
};
enum esp_ble_power_type_t { ESP_BLE_PWR_TYPE_DEFAULT = 11, ESP_BLE_PWR_TYPE_ADV = 9, ESP_BLE_PWR_TYPE_SCAN = 10, ESP_BLE_PWR_TYPE_CONN_HDL0 = 0 };
inline esp_err_t esp_ble_tx_power_set(esp_ble_power_type_t, esp_power_level_t level) {
  uarc::bluetooth.power = min(int(level) * 3, 20);
  return ESP_OK;
}
inline bool btStart() { return true; }
inline bool btStop() {
  uarc::bluetooth.started = false;
  return true;
}
inline bool btStarted() { return uarc::bluetooth.started; }
inline const uint8_t *esp_bt_dev_get_address() {
  static uint8_t mac[6];
  uarc::macBytes(uarc::bluetooth.address(), mac);
  return mac;
}

// A value that fits into both String and std::string.
class BLEValue : public String {
 public:
  BLEValue(const std::string &text = "") : String(text), all(text) {}
  operator std::string() const { return all; }
  size_t size() const { return all.size(); }
  unsigned length() const { return unsigned(all.size()); }
  bool empty() const { return all.empty(); }
  const char *data() const { return all.data(); }
  char operator[](size_t i) const { return i < all.size() ? all[i] : 0; }
  auto begin() const { return all.begin(); }
  auto end() const { return all.end(); }
  int compare(const char *text) const { return all.compare(text); }
  template <class T> T getValue() const {
    T out{};
    std::memcpy(&out, all.data(), min(sizeof(T), all.size()));
    return out;
  }

 private:
  std::string all;
};
using NimBLEAttValue = BLEValue;

class BLEUUID {
  std::string text; // Always the long form, in small letters

 public:
  BLEUUID() = default;
  BLEUUID(const char *from) {
    for (const char *c = from; *c; ++c) text += char(std::tolower(byte(*c)));
    if (text.rfind("0x", 0) == 0) text = text.substr(2);
    if (text.size() == 4) text = "0000" + text;
    if (text.size() == 8) text += "-0000-1000-8000-00805f9b34fb";
  }
  BLEUUID(const std::string &from) : BLEUUID(from.c_str()) {}
  BLEUUID(const String &from) : BLEUUID(from.c_str()) {}
  BLEUUID(uint16_t number) : BLEUUID(uint32_t(number)) {}
  BLEUUID(int number) : BLEUUID(uint32_t(number)) {}
  BLEUUID(uint32_t number) {
    char out[9];
    std::snprintf(out, sizeof(out), "%08x", unsigned(number));
    *this = BLEUUID(out);
  }
  BLEValue toString() const { return BLEValue(text); }
  bool equals(const BLEUUID &o) const { return text == o.text; }
  bool operator==(const BLEUUID &o) const { return text == o.text; }
  bool operator!=(const BLEUUID &o) const { return text != o.text; }
  bool operator<(const BLEUUID &o) const { return text < o.text; }
  const std::string &full() const { return text; }
};
class BLEAddress {
  uint64_t value = 0;
  mutable uint8_t bytes[6] = {};

 public:
  BLEAddress() = default;
  explicit BLEAddress(uint64_t mac) : value(mac) {}
  BLEAddress(const uint8_t *mac) : value(uarc::macNumber(mac)) {}
  BLEAddress(const char *text, uint8_t = 0) {
    unsigned b[6] = {};
    if (std::sscanf(text, "%x:%x:%x:%x:%x:%x", b, b + 1, b + 2, b + 3, b + 4, b + 5) == 6)
      for (unsigned one : b) value = value << 8 | (one & 255);
  }
  BLEAddress(const std::string &text, uint8_t = 0) : BLEAddress(text.c_str()) {}
  BLEAddress(const String &text, uint8_t = 0) : BLEAddress(text.c_str()) {}
  BLEValue toString() const {
    uint8_t b[6];
    uarc::macBytes(value, b);
    char out[18];
    std::snprintf(out, sizeof(out), "%02x:%02x:%02x:%02x:%02x:%02x", b[0], b[1], b[2], b[3], b[4], b[5]);
    return BLEValue(out);
  }
  uint8_t *getNative() const {
    uarc::macBytes(value, bytes);
    return bytes;
  }
  uint64_t number() const { return value; }
  bool equals(const BLEAddress &o) const { return value == o.value; }
  bool operator==(const BLEAddress &o) const { return value == o.value; }
  bool operator!=(const BLEAddress &o) const { return value != o.value; }
};

class BLEServer;
class BLEService;
class BLECharacteristic;
class BLEClient;
class BLEAdvertisedDevice;
class BLEScanResults;
struct esp_ble_gatts_cb_param_t {
  struct {
    uint16_t conn_id = 0;
    uint8_t remote_bda[6] = {};
    int reason = 0;
  } connect, disconnect;
  struct {
    uint16_t conn_id = 0, handle = 0, len = 0;
    uint8_t *value = nullptr;
    uint8_t bda[6] = {};
  } write, read;
  struct {
    uint16_t conn_id = 0, mtu = 23;
  } mtu;
};
struct ble_gap_conn_desc {
  uint16_t conn_handle = 0;
};
class NimBLEConnInfo {
 public:
  uint64_t peer = 0;
  uint16_t id = 0, mtu = 23;
  BLEAddress getAddress() const { return BLEAddress(peer); }
  BLEAddress getIdAddress() const { return BLEAddress(peer); }
  uint16_t getConnHandle() const { return id; }
  uint16_t getMTU() const { return mtu; }
  uint16_t getConnInterval() const { return 24; }
  bool isEncrypted() const { return false; }
  bool isBonded() const { return false; }
  bool isAuthenticated() const { return false; }
};
struct BLEServerCallbacks {
  virtual ~BLEServerCallbacks() = default;
  virtual void onConnect(BLEServer *) {}
  virtual void onConnect(BLEServer *, esp_ble_gatts_cb_param_t *) {}
  virtual void onConnect(BLEServer *, ble_gap_conn_desc *) {}
  virtual void onConnect(BLEServer *, NimBLEConnInfo &) {}
  virtual void onDisconnect(BLEServer *) {}
  virtual void onDisconnect(BLEServer *, esp_ble_gatts_cb_param_t *) {}
  virtual void onDisconnect(BLEServer *, ble_gap_conn_desc *) {}
  virtual void onDisconnect(BLEServer *, NimBLEConnInfo &, int) {}
  virtual void onMtuChanged(BLEServer *, esp_ble_gatts_cb_param_t *) {}
  virtual void onMTUChange(uint16_t, NimBLEConnInfo &) {}
  virtual void onMTUChange(uint16_t, ble_gap_conn_desc *) {}
};
struct BLECharacteristicCallbacks {
  enum Status { SUCCESS_INDICATE, SUCCESS_NOTIFY, ERROR_INDICATE_DISABLED, ERROR_NOTIFY_DISABLED, ERROR_GATT, ERROR_NO_CLIENT, ERROR_NO_SUBSCRIBER, ERROR_INDICATE_TIMEOUT, ERROR_INDICATE_FAILURE };
  virtual ~BLECharacteristicCallbacks() = default;
  virtual void onRead(BLECharacteristic *) {}
  virtual void onRead(BLECharacteristic *, esp_ble_gatts_cb_param_t *) {}
  virtual void onRead(BLECharacteristic *, NimBLEConnInfo &) {}
  virtual void onWrite(BLECharacteristic *) {}
  virtual void onWrite(BLECharacteristic *, esp_ble_gatts_cb_param_t *) {}
  virtual void onWrite(BLECharacteristic *, NimBLEConnInfo &) {}
  virtual void onNotify(BLECharacteristic *) {}
  virtual void onStatus(BLECharacteristic *, Status, uint32_t) {}
  virtual void onStatus(BLECharacteristic *, int) {}
  virtual void onStatus(BLECharacteristic *, NimBLEConnInfo &, int) {}
  virtual void onSubscribe(BLECharacteristic *, NimBLEConnInfo &, uint16_t) {}
  virtual void onSubscribe(BLECharacteristic *, ble_gap_conn_desc *, uint16_t) {}
};
struct BLEClientCallbacks {
  virtual ~BLEClientCallbacks() = default;
  virtual void onConnect(BLEClient *) {}
  virtual void onConnectFail(BLEClient *, int) {}
  virtual void onDisconnect(BLEClient *) {}
  virtual void onDisconnect(BLEClient *, int) {}
};
struct BLEAdvertisedDeviceCallbacks {
  virtual ~BLEAdvertisedDeviceCallbacks() = default;
  virtual void onResult(BLEAdvertisedDevice);
  virtual void onResult(BLEAdvertisedDevice *) {}
  virtual void onResult(const BLEAdvertisedDevice *) {}
  virtual void onDiscovered(const BLEAdvertisedDevice *) {}
  virtual void onScanEnd(const BLEScanResults &, int) {}
};

class BLEDescriptor {
 protected:
  BLEUUID id;
  std::string value;

 public:
  virtual ~BLEDescriptor() = default;
  BLEDescriptor(BLEUUID uuid, uint16_t = 100) : id(uuid) {}
  BLEUUID getUUID() const { return id; }
  void setValue(const String &text) { value = text.c_str(); }
  void setValue(uint8_t *data, size_t n) { value.assign(reinterpret_cast<char *>(data), n); }
  BLEValue getValue() const { return BLEValue(value); }
  template <class T> void setAccessPermissions(T) {}
  template <class T> void setCallbacks(T *) {}
};
// The switch for notifications. Without it, a phone cannot turn them on.
class BLE2902 : public BLEDescriptor {
 public:
  uint8_t bits = 0;
  BLE2902() : BLEDescriptor(uint16_t(0x2902)) {}
  bool getNotifications() const { return bits & 1; }
  bool getIndications() const { return bits & 2; }
  void setNotifications(bool on) { bits = uint8_t(on ? bits | 1 : bits & ~1); }
  void setIndications(bool on) { bits = uint8_t(on ? bits | 2 : bits & ~2); }
};
class BLE2901 : public BLEDescriptor {
 public:
  BLE2901() : BLEDescriptor(uint16_t(0x2901)) {}
  void setDescription(const String &text) { setValue(text); }
};
class BLE2904 : public BLEDescriptor {
 public:
  static constexpr uint8_t FORMAT_UTF8 = 25, FORMAT_UINT8 = 4, FORMAT_FLOAT32 = 20;
  BLE2904() : BLEDescriptor(uint16_t(0x2904)) {}
  void setFormat(uint8_t) {}
  void setExponent(int8_t) {}
  void setUnit(uint16_t) {}
  void setNamespace(uint8_t) {}
  void setDescription(uint16_t) {}
};

class BLECharacteristic {
  friend class BLEServer;
  friend class BLEService;
  BLEUUID id;
  uint32_t properties;
  std::string value;
  std::vector<BLEDescriptor *> descriptors;
  BLECharacteristicCallbacks *calls = nullptr;
  BLEService *service = nullptr;
  uint16_t handle = 0;
  bool offered = false;
  std::map<uarc::Pipe *, uint8_t> wanted; // What each client turned on
  static inline uint16_t handles = 40;

  void push(uarc::GattMessage::Op op, uint8_t bit, const std::string &data);

 public:
  static constexpr uint32_t PROPERTY_READ = 1, PROPERTY_WRITE = 2, PROPERTY_NOTIFY = 4, PROPERTY_BROADCAST = 8,
                            PROPERTY_INDICATE = 16, PROPERTY_WRITE_NR = 32;
  BLECharacteristic(BLEUUID uuid, uint32_t flags = 0) : id(uuid), properties(flags), handle(++handles) {}
  virtual ~BLECharacteristic() = default;
  BLEUUID getUUID() const { return id; }
  uint16_t getHandle() const { return handle; }
  uint32_t getProperties() const { return properties; }
  BLEService *getService() const { return service; }
  void setCallbacks(BLECharacteristicCallbacks *c) { calls = c; }
  void setCallbacks(BLECharacteristicCallbacks &c) { calls = &c; }
  void addDescriptor(BLEDescriptor *d) { descriptors.push_back(d); }
  BLEDescriptor *createDescriptor(const BLEUUID &uuid, uint32_t = 0, uint16_t = 100) {
    descriptors.push_back(new BLEDescriptor(uuid));
    return descriptors.back();
  }
  BLEDescriptor *getDescriptorByUUID(const BLEUUID &uuid) const {
    for (auto *d : descriptors)
      if (d->getUUID() == uuid) return d;
    return nullptr;
  }
  BLE2902 *switches() const { return dynamic_cast<BLE2902 *>(getDescriptorByUUID(uint16_t(0x2902))); }
  void setReadProperty(bool on) { set(1, on); }
  void setWriteProperty(bool on) { set(2, on); }
  void setNotifyProperty(bool on) { set(4, on); }
  void setIndicateProperty(bool on) { set(16, on); }
  void setWriteNoResponseProperty(bool on) { set(32, on); }
  void set(uint32_t bit, bool on) { properties = on ? properties | bit : properties & ~bit; }
  template <class T> void setAccessPermissions(T) {}
  void setValue(const uint8_t *data, size_t n) { value.assign(reinterpret_cast<const char *>(data), n); }
  void setValue(uint8_t *data, size_t n) { setValue(static_cast<const uint8_t *>(data), n); }
  void setValue(const String &text) { value.assign(text.c_str(), text.length()); }
  void setValue(const std::string &text) { value = text; }
  void setValue(const char *text) { value = text; }
  template <class T, class = std::enable_if_t<std::is_trivially_copyable_v<T> && !std::is_pointer_v<T> && !std::is_array_v<T>>>
  void setValue(const T &number) {
    value.assign(reinterpret_cast<const char *>(&number), sizeof(T));
  }
  BLEValue getValue() const { return BLEValue(value); }
  uint8_t *getData() { return reinterpret_cast<uint8_t *>(&value[0]); }
  size_t getLength() const { return value.size(); }
  size_t getDataLength() const { return value.size(); }
  size_t getSubscribedCount() const { return wanted.size(); }
  void notify(bool = true, uint16_t = 0) { push(uarc::GattMessage::NOTIFY, 1, value); }
  void notify(const uint8_t *data, size_t n, bool = true) {
    push(uarc::GattMessage::NOTIFY, 1, std::string(reinterpret_cast<const char *>(data), n));
  }
  void notify(const std::string &data, bool = true) { push(uarc::GattMessage::NOTIFY, 1, data); }
  void indicate() { push(uarc::GattMessage::INDICATE, 2, value); }
};
namespace NIMBLE_PROPERTY {
enum : uint32_t { READ = 1, WRITE = 2, NOTIFY = 4, BROADCAST = 8, INDICATE = 16, WRITE_NR = 32, READ_ENC = 0, WRITE_ENC = 0, READ_AUTHEN = 0, WRITE_AUTHEN = 0 };
}

class BLEService {
  friend class BLEServer;
  friend class BLECharacteristic;
  BLEUUID id;
  uint32_t room;
  BLEServer *server;
  bool started = false;
  std::vector<BLECharacteristic *> list;

 public:
  BLEService(BLEUUID uuid, uint32_t handles, BLEServer *owner) : id(uuid), room(handles), server(owner) {}
  BLECharacteristic *createCharacteristic(BLEUUID uuid, uint32_t properties = BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_WRITE, uint16_t = 512) {
    auto *made = new BLECharacteristic(uuid, properties);
    addCharacteristic(made);
    return made;
  }
  void addCharacteristic(BLECharacteristic *item) {
    item->service = this;
    list.push_back(item);
  }
  BLECharacteristic *getCharacteristic(BLEUUID uuid) {
    for (auto *item : list)
      if (item->id == uuid) return item;
    return nullptr;
  }
  std::vector<BLECharacteristic *> getCharacteristics() { return list; }
  BLEUUID getUUID() const { return id; }
  BLEServer *getServer() { return server; }
  bool start() {
    started = true;
    uint32_t used = 1;
    for (auto *item : list) { // The ESP32's stack leaves out what its handles cannot hold.
      used += 2 + uint32_t(item->descriptors.size());
      item->offered = used <= room;
    }
    return true;
  }
  void stop() { started = false; }
  void executeDelete() {}
};

namespace uarc {
struct BleSetup {
  bool nimble = false, warned = false;
  uint16_t mtu = 23;
};
inline BleSetup ble;
struct GattLink {
  PipePtr pipe;
  NimBLEConnInfo info;
  bool told = false;
};
} // namespace uarc

class BLEAdvertisementData {
 public:
  uarc::Advert out;
  bool setName(const String &name, bool = true) {
    out.name = name.c_str();
    return true;
  }
  void setShortName(const String &name) { setName(name); }
  void setFlags(uint8_t) {}
  void setAppearance(uint16_t) {}
  void setManufacturerData(const String &data) { out.maker = std::string(data.c_str(), data.length()); }
  void setManufacturerData(const std::string &data) { out.maker = data; }
  void setManufacturerData(const char *data) { out.maker = data; }
  void setCompleteServices(const BLEUUID &uuid) { out.services.push_back(uuid.full()); }
  void setPartialServices(const BLEUUID &uuid) { setCompleteServices(uuid); }
  void addServiceUUID(const BLEUUID &uuid) { setCompleteServices(uuid); }
  template <class T> void setServiceData(const BLEUUID &uuid, const T &) { setCompleteServices(uuid); }
};
class BLEAdvertising {
  uarc::Advert &own() { return uarc::bluetooth.own; }

 public:
  void addServiceUUID(const BLEUUID &uuid) { own().services.push_back(uuid.full()); }
  bool removeServiceUUID(const BLEUUID &uuid) {
    auto &list = own().services;
    list.erase(std::remove(list.begin(), list.end(), uuid.full()), list.end());
    return true;
  }
  void setName(const String &name) { own().name = name.c_str(); }
  void setManufacturerData(const std::string &data) { own().maker = data; }
  void setAdvertisementData(BLEAdvertisementData &data) { mix(data); }
  void setScanResponseData(BLEAdvertisementData &data) { mix(data); }
  void mix(const BLEAdvertisementData &data) {
    if (!data.out.name.empty()) own().name = data.out.name;
    if (!data.out.maker.empty()) own().maker = data.out.maker;
    own().services.insert(own().services.end(), data.out.services.begin(), data.out.services.end());
  }
  void setScanResponse(bool) {}
  void enableScanResponse(bool) {}
  void setAppearance(uint16_t) {}
  void setMinPreferred(uint16_t) {}
  void setMaxPreferred(uint16_t) {}
  void setPreferredParams(uint16_t, uint16_t) {}
  void setMinInterval(uint16_t) {}
  void setMaxInterval(uint16_t) {}
  template <class T> void setAdvertisementType(T) {}
  template <class T> void setConnectableMode(T) {}
  void setScanFilter(bool, bool) {}
  bool start(uint32_t = 0) {
    uarc::spend(100);
    uarc::bluetooth.advertising = uarc::bluetooth.started;
    return uarc::bluetooth.started;
  }
  bool stop() {
    uarc::bluetooth.advertising = false;
    return true;
  }
  bool isAdvertising() { return uarc::bluetooth.advertising; }
  bool reset() {
    own() = {};
    return true;
  }
};

class BLEServer {
  friend class BLECharacteristic;
  std::vector<BLEService *> services;
  std::vector<uarc::GattLink> links;
  BLEServerCallbacks *calls = nullptr;
  bool again = uarc::ble.nimble; // NimBLE advertises again after a client has left.
  uint16_t nextId = 0;

  BLECharacteristic *find(uint16_t handle) {
    for (auto *service : services)
      for (auto *item : service->list)
        if (item->handle == handle && service->started && item->offered) return item;
    return nullptr;
  }
  void tell(uarc::GattLink &link, uarc::GattMessage::Op op, uint16_t handle, const std::string &data) {
    link.pipe->out += uarc::GattMessage{op, handle, data}.wire();
    uarc::bluetooth.links.push(*link.pipe);
  }
  static esp_ble_gatts_cb_param_t describe(const uarc::GattLink &link) {
    esp_ble_gatts_cb_param_t out;
    out.connect.conn_id = out.disconnect.conn_id = out.write.conn_id = out.read.conn_id = out.mtu.conn_id = link.info.id;
    uarc::macBytes(link.info.peer, out.connect.remote_bda);
    uarc::macBytes(link.info.peer, out.disconnect.remote_bda);
    uarc::macBytes(link.info.peer, out.write.bda);
    out.mtu.mtu = link.info.mtu;
    return out;
  }
  void answer(uarc::GattLink &link, const uarc::GattMessage &in) {
    using M = uarc::GattMessage;
    esp_ble_gatts_cb_param_t param = describe(link);
    ble_gap_conn_desc desc{link.info.id};
    if (in.op == M::MTU) {
      uint16_t asked = 23;
      std::memcpy(&asked, in.data.data(), min(in.data.size(), size_t(2)));
      link.info.mtu = max(uint16_t(23), min(asked, uarc::ble.mtu));
      param.mtu.mtu = link.info.mtu;
      tell(link, M::MTU, 0, std::string(reinterpret_cast<const char *>(&link.info.mtu), 2));
      if (calls) uarc::interrupt([&] {
        calls->onMtuChanged(this, &param);
        calls->onMTUChange(link.info.mtu, link.info);
        calls->onMTUChange(link.info.mtu, &desc);
      });
      return;
    }
    BLECharacteristic *item = find(in.handle);
    if (!item) return;
    auto *hooks = item->calls;
    if (in.op == M::SUBSCRIBE) {
      const uint8_t bits = in.data.empty() ? 0 : byte(in.data[0]);
      if (bits) item->wanted[link.pipe.get()] = bits;
      else item->wanted.erase(link.pipe.get());
      if (auto *d = item->switches()) d->bits = bits;
      if (hooks) uarc::interrupt([&] {
        hooks->onSubscribe(item, link.info, bits);
        hooks->onSubscribe(item, &desc, bits);
      });
    } else if (in.op == M::READ) {
      if (hooks) uarc::interrupt([&] {
        hooks->onRead(item);
        hooks->onRead(item, &param);
        hooks->onRead(item, link.info);
      });
      tell(link, M::VALUE, in.handle, item->properties & uarc::GATT_READ ? item->value : "");
    } else if (in.op == M::WRITE || in.op == M::WRITE_NR) {
      const bool allowed = item->properties & (in.op == M::WRITE ? uarc::GATT_WRITE : uarc::GATT_WRITE_NR);
      if (allowed) {
        item->value = in.data;
        if (uarc::launched) uarc::bluetooth.stats.taken += uint32_t(in.data.size());
        param.write.handle = in.handle;
        param.write.len = uint16_t(in.data.size());
        param.write.value = reinterpret_cast<uint8_t *>(&item->value[0]);
        if (hooks) uarc::interrupt([&] {
          hooks->onWrite(item);
          hooks->onWrite(item, &param);
          hooks->onWrite(item, link.info);
        });
      }
      if (in.op == M::WRITE) tell(link, M::DONE, in.handle, std::string(1, char(allowed)));
    }
  }

 public:
  // Runs once per sample beside the sketch, like the stack's own task.
  void work() {
    auto &radio = uarc::bluetooth;
    if (const auto pipe = radio.links.accept(uarc::GATT_PORT)) {
      uarc::GattLink link;
      link.pipe = pipe;
      link.info.peer = pipe->peer;
      link.info.id = nextId++;
      links.push_back(link);
      radio.advertising = false; // It stops with each connection.
      std::vector<uarc::GattEntry> table;
      for (auto *service : services)
        for (auto *item : service->list)
          if (service->started && item->offered)
            table.push_back({item->handle, item->properties, uarc::ble.nimble || item->switches(), service->id.full(), item->id.full()});
      tell(links.back(), uarc::GattMessage::TABLE, 0, uarc::packTable(table));
      esp_ble_gatts_cb_param_t param = describe(link);
      ble_gap_conn_desc desc{link.info.id};
      if (calls) uarc::interrupt([&] {
        calls->onConnect(this);
        calls->onConnect(this, &param);
        calls->onConnect(this, &desc);
        calls->onConnect(this, links.back().info);
      });
    }
    for (size_t i = 0; i < links.size();) {
      uarc::GattMessage in;
      while (links[i].pipe->state != uarc::Pipe::CLOSED && uarc::nextMessage(radio.links, *links[i].pipe, in)) answer(links[i], in);
      if (links[i].pipe->state == uarc::Pipe::OPEN && !links[i].pipe->ended) {
        ++i;
        continue;
      }
      uarc::GattLink gone = links[i];
      links.erase(links.begin() + long(i));
      radio.links.finish(*gone.pipe);
      for (auto *service : services)
        for (auto *item : service->list) {
          item->wanted.erase(gone.pipe.get());
          if (auto *d = item->switches(); d && item->wanted.empty()) d->bits = 0;
        }
      if (again) radio.advertising = true;
      esp_ble_gatts_cb_param_t param = describe(gone);
      ble_gap_conn_desc desc{gone.info.id};
      if (calls) uarc::interrupt([&] {
        calls->onDisconnect(this);
        calls->onDisconnect(this, &param);
        calls->onDisconnect(this, &desc);
        calls->onDisconnect(this, gone.info, 520); // The link was lost.
      });
    }
  }
  void setCallbacks(BLEServerCallbacks *c, bool = true) { calls = c; }
  BLEService *createService(BLEUUID uuid, uint32_t handles = 15, uint8_t = 0) {
    services.push_back(new BLEService(uuid, uarc::ble.nimble ? 1000 : handles, this));
    return services.back();
  }
  BLEService *getServiceByUUID(BLEUUID uuid) {
    for (auto *item : services)
      if (item->id == uuid) return item;
    return nullptr;
  }
  void start() {
    for (auto *item : services) item->start();
  }
  uint32_t getConnectedCount() { return uint32_t(links.size()); }
  uint16_t getConnId() { return links.empty() ? 0 : links.back().info.id; }
  uint16_t getPeerMTU(uint16_t id) {
    for (const auto &link : links)
      if (link.info.id == id) return link.info.mtu;
    return 0;
  }
  void advertiseOnDisconnect(bool on) { again = on; }
  BLEAdvertising *getAdvertising();
  void startAdvertising() { getAdvertising()->start(); }
  void stopAdvertising() { getAdvertising()->stop(); }
  void disconnect(uint16_t id, uint8_t = 0) {
    for (auto &link : links)
      if (link.info.id == id) uarc::bluetooth.links.finish(*link.pipe);
  }
  template <class... Args> void updateConnParams(Args &&...) {}
};
inline void BLECharacteristic::push(uarc::GattMessage::Op op, uint8_t bit, const std::string &data) {
  uarc::spend(100);
  if (!service || !service->started || !offered) return;
  if (calls) calls->onNotify(this);
  bool sent = false;
  for (auto &link : service->server->links) {
    const auto on = wanted.find(link.pipe.get());
    if (on == wanted.end() || !(on->second & bit)) continue;
    if (link.pipe->out.size() > 4000) { // The radio cannot keep up.
      if (uarc::launched) uarc::bluetooth.stats.lost += uint32_t(data.size());
      continue;
    }
    const size_t room = link.info.mtu - 3u; // The rest is cut off.
    if (data.size() > room && !uarc::ble.warned) {
      uarc::ble.warned = true;
      uarc::phone.note("BLE: a notification of " + std::to_string(data.size()) + " bytes was cut to " + std::to_string(room) + ". BLEDevice::setMTU() raises this limit.");
    }
    service->server->tell(link, op, handle, data.substr(0, room));
    sent = true;
  }
  if (!calls) return;
  const bool connected = !service->server->links.empty();
  calls->onStatus(this, sent ? BLECharacteristicCallbacks::SUCCESS_NOTIFY : connected ? BLECharacteristicCallbacks::ERROR_NOTIFY_DISABLED : BLECharacteristicCallbacks::ERROR_NO_CLIENT, 0);
  calls->onStatus(this, sent ? 0 : 1);
}

class BLEAdvertisedDevice {
  uarc::Advert from;

 public:
  BLEAdvertisedDevice() = default;
  explicit BLEAdvertisedDevice(uarc::Advert a) : from(std::move(a)) {}
  BLEAddress getAddress() const { return BLEAddress(from.from); }
  int getRSSI() const { return from.rssi; }
  bool haveRSSI() const { return true; }
  bool haveName() const { return !from.name.empty(); }
  BLEValue getName() const { return BLEValue(from.name); }
  bool haveManufacturerData() const { return !from.maker.empty(); }
  BLEValue getManufacturerData() const { return BLEValue(from.maker); }
  bool haveServiceUUID() const { return !from.services.empty(); }
  int getServiceUUIDCount() const { return int(from.services.size()); }
  BLEUUID getServiceUUID(int i = 0) const { return size_t(i) < from.services.size() ? BLEUUID(from.services[size_t(i)]) : BLEUUID(); }
  bool isAdvertisingService(const BLEUUID &uuid) const {
    return std::find(from.services.begin(), from.services.end(), uuid.full()) != from.services.end();
  }
  bool haveServiceData() const { return false; }
  bool haveTXPower() const { return false; }
  bool haveAppearance() const { return false; }
  bool isConnectable() const { return true; }
  uint8_t getAddressType() const { return 0; }
  BLEValue toString() const {
    return BLEValue("Name: " + from.name + ", Address: " + std::string(getAddress().toString()) + ", rssi: " + std::to_string(from.rssi));
  }
};
inline void BLEAdvertisedDeviceCallbacks::onResult(BLEAdvertisedDevice) {}
class BLEScanResults {
 public:
  std::vector<BLEAdvertisedDevice> list;
  int getCount() const { return int(list.size()); }
  BLEAdvertisedDevice getDevice(uint32_t i) const { return list.at(i); }
  auto begin() const { return list.begin(); }
  auto end() const { return list.end(); }
  void dump() const {}
};
// Some versions return the results, some a pointer to them, and some only success.
class BLEScanReturn : public BLEScanResults {
  BLEScanResults *all;

 public:
  explicit BLEScanReturn(BLEScanResults *from) : BLEScanResults(*from), all(from) {}
  operator BLEScanResults *() const { return all; }
  BLEScanResults *operator->() const { return all; }
};
class BLEScan {
  BLEScanResults found;
  BLEAdvertisedDeviceCallbacks *calls = nullptr;
  std::function<void(BLEScanResults)> finished;
  bool repeats = false, scanning = false;
  uint32_t until = 0;

  void hear(const uarc::Advert &from) {
    if (!scanning || from.serial) return;
    BLEAdvertisedDevice device(from);
    bool known = false;
    for (auto &item : found.list)
      if (item.getAddress() == device.getAddress()) {
        item = device;
        known = true;
      }
    if (!known) found.list.push_back(device);
    if (known && !repeats) return;
    if (calls) uarc::interrupt([&] {
      calls->onDiscovered(&device);
      calls->onResult(device);
      calls->onResult(&device);
      calls->onResult(const_cast<const BLEAdvertisedDevice *>(&device));
    });
  }
  void open(uint32_t ms) {
    uarc::bluetooth.seen = [this](const uarc::Advert &from) { hear(from); };
    scanning = true;
    until = ms ? uarc::nowUs + ms * 1000 : 0;
  }

 public:
  void work() {
    if (!scanning || !until || int32_t(uarc::nowUs - until) < 0) return;
    scanning = false;
    if (finished) uarc::interrupt([&] { finished(found); });
    if (calls) uarc::interrupt([&] { calls->onScanEnd(found, 0); });
  }
  void setAdvertisedDeviceCallbacks(BLEAdvertisedDeviceCallbacks *c, bool again = false, bool = true) {
    calls = c;
    repeats = again;
  }
  void setScanCallbacks(BLEAdvertisedDeviceCallbacks *c, bool again = false) { setAdvertisedDeviceCallbacks(c, again); }
  void setDuplicateFilter(bool on) { repeats = !on; }
  void setActiveScan(bool) {}
  void setInterval(uint16_t) {}
  void setWindow(uint16_t) {}
  void setMaxResults(uint8_t) {}
  void setFilterPolicy(uint8_t) {}
  // Seconds, and it waits. NimBLE 2 counts milliseconds and returns at once.
  BLEScanReturn start(uint32_t time, bool more = false, bool = true) {
    if (!more) found.list.clear();
    if (uarc::ble.nimble && (time > 60 || !time)) {
      open(time);
      return BLEScanReturn(&found);
    }
    open(time * 1000);
    while (scanning) delay(5);
    return BLEScanReturn(&found);
  }
  bool start(uint32_t seconds, void (*call)(BLEScanResults), bool more = false) {
    if (!more) found.list.clear();
    finished = call;
    open(seconds * 1000);
    return true;
  }
  BLEScanReturn getResults() { return BLEScanReturn(&found); }
  BLEScanReturn getResults(uint32_t ms, bool more = false) {
    if (!more) found.list.clear();
    open(ms);
    while (scanning) delay(5);
    return BLEScanReturn(&found);
  }
  bool stop() {
    scanning = false;
    return true;
  }
  bool isScanning() const { return scanning; }
  void clearResults() { found.list.clear(); }
  void erase(const BLEAddress &) {}
};

using notify_callback = std::function<void(class BLERemoteCharacteristic *, uint8_t *, size_t, bool)>;
class BLERemoteCharacteristic {
  friend class BLEClient;
  BLEClient *client;
  uarc::GattEntry entry;
  notify_callback call;
  std::string value;
  bool answered = false, accepted = false;

  bool ask(uarc::GattMessage::Op op, const std::string &data);

 public:
  BLERemoteCharacteristic(BLEClient *owner, uarc::GattEntry item) : client(owner), entry(std::move(item)) {}
  BLEUUID getUUID() const { return entry.uuid; }
  uint16_t getHandle() const { return entry.handle; }
  bool canRead() const { return entry.properties & 1; }
  bool canWrite() const { return entry.properties & 2; }
  bool canNotify() const { return entry.properties & 4; }
  bool canIndicate() const { return entry.properties & 16; }
  bool canWriteNoResponse() const { return entry.properties & 32; }
  BLEValue readValue() {
    value.clear();
    ask(uarc::GattMessage::READ, "");
    if (uarc::launched) uarc::bluetooth.stats.taken += uint32_t(value.size());
    return BLEValue(value);
  }
  template <class T> T readValue() { return readValue().template getValue<T>(); }
  uint8_t readUInt8() { return readValue<uint8_t>(); }
  uint16_t readUInt16() { return readValue<uint16_t>(); }
  uint32_t readUInt32() { return readValue<uint32_t>(); }
  float readFloat() { return readValue<float>(); }
  BLEValue getValue() const { return BLEValue(value); }
  bool writeValue(const uint8_t *data, size_t n, bool response = false) {
    const std::string bytes(reinterpret_cast<const char *>(data), n);
    return ask(response || !canWriteNoResponse() ? uarc::GattMessage::WRITE : uarc::GattMessage::WRITE_NR, bytes);
  }
  bool writeValue(uint8_t *data, size_t n, bool response = false) { return writeValue(static_cast<const uint8_t *>(data), n, response); }
  bool writeValue(const String &text, bool response = false) { return writeValue(reinterpret_cast<const uint8_t *>(text.c_str()), text.length(), response); }
  bool writeValue(const std::string &text, bool response = false) { return writeValue(reinterpret_cast<const uint8_t *>(text.data()), text.size(), response); }
  bool writeValue(const char *text, bool response = false) { return writeValue(String(text), response); }
  bool writeValue(uint8_t one, bool response = false) { return writeValue(&one, 1, response); }
  bool subscribe(bool notifications = true, notify_callback f = nullptr, bool = true) {
    if (!entry.subscribable) return false;
    call = f;
    return ask(uarc::GattMessage::SUBSCRIBE, std::string(1, char(notifications ? 1 : 2)));
  }
  bool unsubscribe(bool = true) {
    call = nullptr;
    return ask(uarc::GattMessage::SUBSCRIBE, std::string(1, char(0)));
  }
  void registerForNotify(notify_callback f, bool notifications = true, bool = true) {
    if (f) subscribe(notifications, f);
    else unsubscribe();
  }
  void registerForNotify(std::nullptr_t) { unsubscribe(); }
};
class BLERemoteService {
  friend class BLEClient;
  BLEUUID id;
  std::vector<BLERemoteCharacteristic *> list;
  std::map<std::string, BLERemoteCharacteristic *> names;

 public:
  explicit BLERemoteService(BLEUUID uuid) : id(uuid) {}
  BLEUUID getUUID() const { return id; }
  BLERemoteCharacteristic *getCharacteristic(BLEUUID uuid) {
    for (auto *item : list)
      if (item->getUUID() == uuid) return item;
    return nullptr;
  }
  std::map<std::string, BLERemoteCharacteristic *> *getCharacteristics(bool = false) { return &names; }
};
class BLEClient {
  friend class BLERemoteCharacteristic;
  uarc::PipePtr pipe;
  BLEClientCallbacks *calls = nullptr;
  std::vector<BLERemoteService *> services;
  std::map<std::string, BLERemoteService *> names;
  std::map<uint16_t, BLERemoteCharacteristic *> items;
  uint64_t peer = 0;
  uint32_t patience = 30000;
  uint16_t mtu = 23;
  bool ready = false;

  void tell(uarc::GattMessage::Op op, uint16_t handle, const std::string &data) {
    pipe->out += uarc::GattMessage{op, handle, data}.wire();
    uarc::bluetooth.links.push(*pipe);
  }

 public:
  void work() {
    if (!pipe) return;
    uarc::GattMessage in;
    using M = uarc::GattMessage;
    while (uarc::nextMessage(uarc::bluetooth.links, *pipe, in)) {
      if (in.op == M::TABLE) {
        // Old objects stay valid, since sketches keep pointers to them.
        services.clear();
        names.clear();
        items.clear();
        for (const auto &entry : uarc::unpackTable(in.data)) {
          BLERemoteService *&service = names[entry.service];
          if (!service) services.push_back(service = new BLERemoteService(entry.service));
          auto *item = new BLERemoteCharacteristic(this, entry);
          service->list.push_back(item);
          service->names[entry.uuid] = items[entry.handle] = item;
        }
        ready = true;
        continue;
      }
      if (in.op == M::MTU) {
        std::memcpy(&mtu, in.data.data(), min(in.data.size(), size_t(2)));
        continue;
      }
      const auto found = items.find(in.handle);
      if (found == items.end()) continue;
      BLERemoteCharacteristic *item = found->second;
      if (in.op == M::NOTIFY || in.op == M::INDICATE) {
        item->value = in.data;
        if (!item->call) continue;
        if (uarc::launched) uarc::bluetooth.stats.taken += uint32_t(in.data.size());
        const auto call = item->call;
        uarc::interrupt([&] { call(item, reinterpret_cast<uint8_t *>(&in.data[0]), in.data.size(), in.op == M::NOTIFY); });
      } else {
        if (in.op == M::VALUE) item->value = in.data;
        item->accepted = in.op != M::DONE || (!in.data.empty() && in.data[0]);
        item->answered = true;
      }
    }
    if (pipe->state == uarc::Pipe::OPENING || (pipe->state == uarc::Pipe::OPEN && !pipe->ended)) return;
    uarc::bluetooth.links.finish(*pipe);
    const bool was = ready;
    pipe = nullptr;
    ready = false;
    if (calls && was) uarc::interrupt([&] {
      calls->onDisconnect(this);
      calls->onDisconnect(this, 520);
    });
  }
  bool connect(const BLEAddress &to, bool = true) {
    peer = to.number();
    ready = false;
    pipe = uarc::bluetooth.links.connect(peer, uarc::GATT_PORT);
    const auto one = pipe;
    for (uint32_t ms = 0; ms < patience && pipe == one && !ready; ms += 5) delay(5);
    if (!ready) {
      if (pipe) uarc::bluetooth.links.finish(*pipe);
      pipe = nullptr;
      if (calls) calls->onConnectFail(this, 13);
      return false;
    }
    if (uarc::ble.mtu > 23) setMTU(uarc::ble.mtu);
    if (calls) calls->onConnect(this);
    return true;
  }
  bool connect(BLEAddress to, uint8_t, uint32_t = 0) { return connect(to); }
  bool connect(const BLEAdvertisedDevice *to, bool = true) { return to && connect(to->getAddress()); }
  bool connect(BLEAdvertisedDevice &to, bool = true) { return connect(to.getAddress()); }
  bool connect(bool) { return peer && connect(BLEAddress(peer)); }
  bool connect() { return peer && connect(BLEAddress(peer)); }
  bool connectTimeout(BLEAdvertisedDevice *to, uint32_t ms = 30000) {
    patience = ms;
    return connect(to);
  }
  void setConnectTimeout(uint32_t time) { patience = time < 1000 ? time * 1000 : time; }
  bool disconnect(uint8_t = 0) {
    if (pipe) uarc::bluetooth.links.finish(*pipe);
    return true;
  }
  bool isConnected() const { return pipe && ready && pipe->state == uarc::Pipe::OPEN && !pipe->ended; }
  void setClientCallbacks(BLEClientCallbacks *c, bool = true) { calls = c; }
  BLERemoteService *getService(BLEUUID uuid) {
    for (auto *item : services)
      if (item->getUUID() == uuid) return item;
    return nullptr;
  }
  std::map<std::string, BLERemoteService *> *getServices(bool = false) { return &names; }
  bool discoverAttributes() { return ready; }
  bool setMTU(uint16_t size) {
    if (pipe) tell(uarc::GattMessage::MTU, 0, std::string(reinterpret_cast<const char *>(&size), 2));
    return pipe != nullptr;
  }
  uint16_t getMTU() const { return mtu; }
  int getRssi() const { return -60; }
  BLEAddress getPeerAddress() const { return BLEAddress(peer); }
  BLEValue getValue(BLEUUID service, BLEUUID item) {
    auto *found = getService(service);
    auto *one = found ? found->getCharacteristic(item) : nullptr;
    return one ? one->readValue() : BLEValue();
  }
  template <class... Args> void setConnectionParams(Args &&...) {}
};
inline bool BLERemoteCharacteristic::ask(uarc::GattMessage::Op op, const std::string &data) {
  uarc::spend(100);
  if (!client->isConnected()) return false;
  answered = accepted = false;
  client->tell(op, entry.handle, data);
  if (op == uarc::GattMessage::WRITE_NR || op == uarc::GattMessage::SUBSCRIBE || uarc::inInterrupt) return true;
  for (int ms = 0; ms < 5000 && !answered && client->isConnected(); ms += 5) delay(5);
  return accepted;
}

class BLEDevice {
  static inline BLEServer *server = nullptr;
  static inline BLEScan scan;
  static inline BLEAdvertising advertising;
  static inline std::vector<BLEClient *> clients;

 public:
  static bool init(const String &name) {
    auto &radio = uarc::bluetooth;
    if (!radio.started) delay(200); // About what the controller takes to start.
    radio.started = true;
    radio.own.name = name.c_str();
    radio.work = [] {
      if (server) server->work();
      for (auto *client : clients) client->work();
      scan.work();
    };
    return true;
  }
  static bool deinit(bool = false) {
    uarc::bluetooth.started = uarc::bluetooth.advertising = false;
    for (const auto &p : uarc::bluetooth.links.all) uarc::bluetooth.links.finish(*p);
    return true;
  }
  static bool getInitialized() { return uarc::bluetooth.started; }
  static bool isInitialized() { return uarc::bluetooth.started; }
  static BLEServer *createServer() {
    if (!server) server = new BLEServer;
    uarc::bluetooth.links.doors[uarc::GATT_PORT];
    return server;
  }
  static BLEServer *getServer() { return server; }
  static BLEClient *createClient() {
    clients.push_back(new BLEClient);
    return clients.back();
  }
  static BLEClient *createClient(const BLEAddress &) { return createClient(); }
  static bool deleteClient(BLEClient *) { return true; }
  static BLEScan *getScan() { return &scan; }
  static BLEAdvertising *getAdvertising() { return &advertising; }
  static bool startAdvertising() { return advertising.start(); }
  static bool stopAdvertising() { return advertising.stop(); }
  static esp_err_t setMTU(uint16_t size) {
    uarc::ble.mtu = size;
    return ESP_OK;
  }
  static uint16_t getMTU() { return uarc::ble.mtu; }
  static void setPower(esp_power_level_t level, esp_ble_power_type_t = ESP_BLE_PWR_TYPE_DEFAULT) { esp_ble_tx_power_set(ESP_BLE_PWR_TYPE_DEFAULT, level); }
  static bool setPower(int dbm) {
    uarc::bluetooth.power = min(dbm, 20);
    return true;
  }
  static int getPower() { return uarc::bluetooth.power; }
  static BLEAddress getAddress() { return BLEAddress(uarc::bluetooth.address()); }
  static BLEValue toString() { return getAddress().toString(); }
  static bool setDeviceName(const String &name) {
    uarc::bluetooth.own.name = name.c_str();
    return true;
  }
  template <class... Args> static void setSecurityAuth(Args &&...) {}
  template <class... Args> static void setSecurityPasskey(Args &&...) {}
  template <class... Args> static void setSecurityIOCap(Args &&...) {}
  template <class... Args> static void setEncryptionLevel(Args &&...) {}
  template <class... Args> static void setSecurityCallbacks(Args &&...) {}
};
inline BLEAdvertising *BLEServer::getAdvertising() { return BLEDevice::getAdvertising(); }
struct BLESecurity { // Not modelled: the phone connects without pairing.
  template <class... Args> void setAuthenticationMode(Args &&...) {}
  template <class... Args> void setCapability(Args &&...) {}
  template <class... Args> void setInitEncryptionKey(Args &&...) {}
  template <class... Args> void setRespEncryptionKey(Args &&...) {}
  template <class... Args> void setKeySize(Args &&...) {}
  template <class... Args> static void setStaticPIN(Args &&...) {}
};
