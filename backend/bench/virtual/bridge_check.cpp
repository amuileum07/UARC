// Run the actual bridge source with four independent PC-only radio endpoints.
#include "LoRaDevices.h"
#include <RadioLib.h>
#include <iostream>

#define UARC_CS 10
#define UARC_IRQ 4
#define UARC_RESET 5
#define UARC_AUX 6
#define IRAM_ATTR

template <class Chip> struct BenchHal : RadioLibHal {
  Chip chip;
  SPIClass bus;
  uarc::PacketRadio::Packet sent;
  void (*action)() = nullptr;
  bool hold = false;
  BenchHal() : RadioLibHal(INPUT, OUTPUT, LOW, HIGH, 1, 2) { bus.attach(UARC_CS, chip); }
  void pinMode(uint32_t, uint32_t) override {}
  void digitalWrite(uint32_t pin, uint32_t value) override {
    if (pin == UARC_RESET && !value) chip.reset();
    if (pin == UARC_CS) bus.select(pin, value != 0);
  }
  uint32_t digitalRead(uint32_t pin) override { return pin == UARC_IRQ && chip.irq(); }
  void attachInterrupt(uint32_t pin, void (*cb)(), uint32_t) override {
    if (pin == UARC_IRQ) action = cb;
  }
  void detachInterrupt(uint32_t pin) override {
    if (pin == UARC_IRQ) action = nullptr;
  }
  void delay(RadioLibTime_t ms) override { ::delay(ms); }
  void delayMicroseconds(RadioLibTime_t us) override { ::delayMicroseconds(us); }
  RadioLibTime_t millis() override { return ::millis(); }
  RadioLibTime_t micros() override { return ::micros(); }
  long pulseIn(uint32_t, uint32_t, RadioLibTime_t) override { return 0; }
  void spiBegin() override { bus.begin(); }
  void spiBeginTransaction() override { bus.beginTransaction(SPISettings()); }
  void spiTransfer(uint8_t *out, size_t n, uint8_t *in) override {
    for (size_t i = 0; i < n; ++i) {
      byte b = bus.transfer(out ? out[i] : 0);
      if (in) in[i] = b;
    }
  }
  void spiEndTransaction() override { bus.endTransaction(); }
  void spiEnd() override { bus.end(); }
  void yield() override {
    delay(1);
    if (!hold) {
      auto packet = chip.complete();
      if (!packet.empty()) sent = std::move(packet);
    }
  }
  void deliver(const uarc::PacketRadio::Packet &p, bool badCrc) {
    if (!chip.inject(p, badCrc) || !chip.irq() || !action)
      throw std::runtime_error("RX or interrupt not armed");
    action();
  }
};

// Keep Arduino globals, the bridge's line parser and IRQ callback private
// to each endpoint. RadioLib itself is compiled once in native HAL mode.
template <auto &controller> struct BenchModule : ::Module {
  BenchModule(int cs, int irq, int rst, int aux) : ::Module(&controller, cs, irq, rst, aux) {}
};

#define UARC_SX1262
namespace tx1262 {
BenchHal<uarc::Sx1262> device;
using Module = BenchModule<device>;
HardwareSerial Serial;
#include "../lora_bridge/src/main.cpp"
} // namespace tx1262
namespace rx1262 {
BenchHal<uarc::Sx1262> device;
using Module = BenchModule<device>;
HardwareSerial Serial;
#include "../lora_bridge/src/main.cpp"
} // namespace rx1262
#undef UARC_SX1262
#define UARC_SX1276
namespace tx1276 {
BenchHal<uarc::Sx1276> device;
using Module = BenchModule<device>;
HardwareSerial Serial;
#include "../lora_bridge/src/main.cpp"
} // namespace tx1276
namespace rx1276 {
BenchHal<uarc::Sx1276> device;
using Module = BenchModule<device>;
HardwareSerial Serial;
#include "../lora_bridge/src/main.cpp"
} // namespace rx1276

struct Endpoint {
  HardwareSerial &serial;
  void (*setup)();
  void (*loop)();
  std::string run(const std::string &line = "") {
    if (!serial.injectFrame(reinterpret_cast<const byte *>(line.data()), line.size()))
      throw std::runtime_error("Bridge UART overflow");
    loop();
    byte data[4096];
    auto n = serial.drain(data, sizeof(data));
    return std::string(reinterpret_cast<const char *>(data), n);
  }
  void open(const std::string &parameters) {
    setup();
    auto response = run("OPEN " + parameters + "\n");
    if (response.find("+READY\r\n") == std::string::npos)
      throw std::runtime_error("Bridge initialization failed: " + response);
  }
};

template <class Chip>
void test(Endpoint tx, Endpoint rx, BenchHal<Chip> &sender, BenchHal<Chip> &receiver,
          const std::string &parameters) {
  tx.open("TX " + parameters);
  rx.open("RX " + parameters);
  if (tx.run("TX " + std::string(64, '0') + "\n") != "+ERR=PACKET\r\n" || !sender.sent.empty())
    throw std::runtime_error("Bridge accepted invalid telemetry");
  bool first = true;
  std::string line;
  while (std::getline(std::cin, line)) {
    if (first) {
      sender.hold = true;
      if (tx.run(line + "\n").find("+ERR=") != 0 || !sender.sent.empty())
        throw std::runtime_error("TX timeout missing");
      sender.hold = false;
    }
    if (!tx.run(line.substr(0, 7)).empty()) throw std::runtime_error("Premature TX");
    auto status = tx.run(line.substr(7) + "\n");
    if (status != "+OK\r\n" || sender.sent.size() != 32 || sender.chip.irq())
      throw std::runtime_error("TX completion failed: " + status);
    if (first) {
      receiver.deliver(sender.sent, true);
      if (!rx.run().empty() || receiver.chip.irq()) throw std::runtime_error("Bad CRC accepted");
      first = false;
    }
    receiver.deliver(sender.sent, false);
    sender.sent.clear();
    auto response = rx.run();
    if (response.find("RX ") != 0 || receiver.chip.irq())
      throw std::runtime_error("RX failed: " + response);
    std::cout << status.substr(0, status.size() - 2) << '\n' << response;
  }
}

int main(int argc, char **argv) try {
  if (argc != 3) return 2;
  if (std::string(argv[1]) == "lora-sx1262")
    test({tx1262::Serial, tx1262::setup, tx1262::loop},
         {rx1262::Serial, rx1262::setup, rx1262::loop}, tx1262::device, rx1262::device, argv[2]);
  else if (std::string(argv[1]) == "lora-sx1276")
    test({tx1276::Serial, tx1276::setup, tx1276::loop},
         {rx1276::Serial, rx1276::setup, rx1276::loop}, tx1276::device, rx1276::device, argv[2]);
  else
    return 2;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
