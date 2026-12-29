  // Members of HardwareSerial. Port 0 is the USB console. A numbered port moves
  // bytes only when a module is wired to it, and otherwise discards them.
  const int port;
  explicit HardwareSerial(int number = -1) : port(number) {}
  uarc::Uart *module() const {
    return port > 0 && port < int(uarc::wired.size()) ? uarc::wired[port] : nullptr;
  }
  void begin(uint32_t rate, int = 0, int = -1, int = -1) {
    if (auto m = module()) {
      m->deliver(rx, baud); // A closed port has missed everything so far.
      m->hostBaud = rate;
    }
    baud = rate;
  }
  void end() {
    baud = 0;
    rx.clear();
    tx.clear();
  }
  explicit operator bool() const { return baud != 0; }
  int available() override {
    if (rx.empty()) uarc::spend(1);
    if (auto m = module()) m->deliver(rx, baud);
    return static_cast<int>(rx.size());
  }
  int availableForWrite() const {
    if (auto m = module()) return int(m->room(baud));
    return static_cast<int>(capacity - tx.size());
  }
  int peek() override {
    if (auto m = module()) m->deliver(rx, baud);
    return rx.empty() ? -1 : rx.front();
  }
  int read() override {
    const int b = peek();
    if (b < 0) return b;
    rx.pop_front();
    if (auto m = module()) m->taken(byte(b));
    return b;
  }
  int timedRead() override {
    if (module() && baud)
      for (uint32_t ms = 0; ms < waitMs && !available(); ++ms) uarc::spend(1000);
    return available() ? read() : -1;
  }
  size_t write(byte b) override {
    if (!baud) return 0;
    if (auto m = module()) m->send(b, baud);
    if (port) return 1;
    if (tx.size() == capacity) return 0;
    tx.push_back(b);
    return 1;
  }
  void flush() override {
    if (auto m = module()) m->drainTo(0, baud);
  }
  // Pins and buffer sizes that the board cores let a sketch change.
  template <class... Pins> bool setPins(Pins...) { return true; }
  bool setRX(int) { return true; }
  bool setTX(int) { return true; }
  void addMemoryForRead(void *, size_t n) {
    if (auto m = module()) m->rxSize += n;
  }
  void addMemoryForWrite(void *, size_t n) {
    if (auto m = module()) m->txSize += n;
  }
  size_t setRxBufferSize(size_t n) {
    if (auto m = module()) m->rxSize = n;
    return n;
  }
  size_t setTxBufferSize(size_t n) {
    if (auto m = module()) m->txSize = max(n, size_t(1));
    return n;
  }
  bool setFIFOSize(size_t n) {
    setRxBufferSize(n);
    return true;
  }
