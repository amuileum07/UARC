#include "Modems.h"
#include <iostream>
#include <memory>
#include <set>

using namespace uarc;
using Bytes = SerialModem::Bytes;
#define CHECK(expr)                                                                                \
  do {                                                                                             \
    if (!(expr)) throw std::runtime_error(#expr);                                                  \
  } while (0)

static Bytes readAll(HardwareSerial &port) {
  Bytes data(port.available());
  CHECK(port.readBytes(data.data(), data.size()) == data.size());
  return data;
}
static std::string line(HardwareSerial &port) {
  auto s = readAll(port);
  return std::string(s.begin(), s.end());
}
static void exercise() {
  HardwareSerial host, peer;
  host.begin(10000);
  peer.begin(10000);
  SerialModem passthrough(host, peer);
  const Bytes binary{0, 0x7e, 0xff, 13, 10};
  host.write(binary.data(), binary.size());
  passthrough.advance(999);
  CHECK(!peer.available());
  passthrough.advance(1);
  CHECK(peer.read() == 0 && !peer.available());
  passthrough.advance(4000);
  CHECK(readAll(peer) == Bytes(binary.begin() + 1, binary.end()));
  Rylr998 at(host, peer);
  host.write("AT+ADDRESS=7\r\nAT+ADDRESS?\r\nAT+SEND=2,3,ab\r\nAT+SEND=2,3,a,b\r\n");
  at.advance(100000);
  CHECK(line(host) == "+OK\r\n+ADDRESS=7\r\n+ERR=5\r\n+OK\r\n");
  CHECK(line(peer) == "+RCV=7,3,a,b,0,0\r\n");
  host.write("AT+SEND=3,1,x\r\n");
  at.advance(20000);
  CHECK(line(host) == "+OK\r\n" && !peer.available() && at.lost == 1);
  Bytes full(4095);
  peer.inject(full.data(), full.size());
  host.write("AT+SEND=2,1,x\r\n");
  at.advance(20000);
  CHECK(at.overflow == 1 && readAll(peer) == full && line(host) == "+OK\r\n");

  for (int api : {1, 2}) {
    XBee3 x(host, peer, true, api);
    // Use a fixed external AP query so the test cannot pass solely by
    // round-tripping the same encoder and parser.
    const Bytes query{0x7e, 0, 4, 8, 1, 'A', 'P', 0x65};
    host.write(query.data(), query.size() - 1);
    x.advance(50000);
    CHECK(!host.available() && !peer.available());
    host.write(0x65);
    x.advance(1000);
    CHECK(readAll(host) == Bytes({0x7e, 0, 6, 0x88, 1, 'A', 'P', 0, byte(api), byte(0xe5 - api)}));
    const Bytes bad{0x7e, 0, 0, 0x7e, 0, 1, 1, 0};
    host.write(bad.data(), bad.size());
    x.advance(20000);
    CHECK(x.malformed == 2 && !peer.available() && !host.available());
    auto inject = [&](const Bytes &body) {
      x.send(host, body);
      const auto raw = readAll(host);
      for (byte b : raw) {
        host.write(b);
        x.advance(1000);
      }
    };
    inject({1, 0, 0, 2, 0, 0x7e, 0x7d, 0x11, 0x13});
    CHECK(!host.available() && peer.available() && x.malformed == 2);
    readAll(peer);
    inject({1, 3, 0, 7, 0, 5});
    CHECK(!peer.available() && x.lost == 1);
    CHECK(readAll(host) == Bytes({0x7e, 0, 3, 0x89, 3, 1, 0x72}));
    x.link = false;
    inject({1, 3, 0, 2, 0, 5});
    CHECK(!peer.available() && x.lost == 2 && host.available());
    readAll(host);
    XBee3 zigbee(host, peer, false, api);
    for (byte b : Bytes{0x7e, 0, 6, 1, 3, 0, 2, 0, 5, 0xf4}) zigbee.accept(b);
    CHECK(zigbee.malformed == 1 && !peer.available() && !host.available());
  }
}

static std::string hex(const Bytes &data) {
  if (data.empty()) return "-";
  std::ostringstream out;
  for (byte b : data) out << std::hex << std::setfill('0') << std::setw(2) << int(b);
  return out.str();
}

int main(int argc, char **argv) try {
  if (argc == 1) {
    exercise();
    return 0;
  }
  if (argc != 4) return 2;
  const std::string kind = argv[1];
  const int api = std::stoi(argv[2]), baud = std::stoi(argv[3]);
  CHECK(baud > 0);
  HardwareSerial host, peer;
  host.begin(baud);
  peer.begin(baud);
  std::unique_ptr<SerialModem> modem;
  static const std::set<std::string> transparent{"lora-uart", "lora-e220", "lora-e22",
                                                 "lora-e32",  "hc12",      "sik"};
  if (transparent.count(kind))
    modem = std::make_unique<SerialModem>(host, peer);
  else if (kind == "lora-rylr998")
    modem = std::make_unique<Rylr998>(host, peer);
  else if (kind == "xbee3-802154" || kind == "xbee3-zigbee")
    modem = std::make_unique<XBee3>(host, peer, kind == "xbee3-802154", api);
  else
    return 2;
  std::string raw;
  while (std::getline(std::cin, raw)) {
    CHECK(!raw.empty() && raw.size() % 2 == 0 && raw.size() <= 4096);
    for (size_t i = 0; i < raw.size(); i += 2)
      CHECK(host.write(byte(std::stoul(raw.substr(i, 2), nullptr, 16))) == 1);
    // Deliberately split UART frames into varying multi-character chunks.
    while (host.pendingWrite()) modem->advance(370);
    CHECK(!modem->malformed && !modem->overflow && !modem->lost);
    std::cout << hex(readAll(host)) << ' ' << hex(readAll(peer)) << '\n';
  }
} catch (const std::exception &e) {
  std::cerr << "UART check failed: " << e.what() << '\n';
  return 1;
}
