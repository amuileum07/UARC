  // Members of Stream. Only a port with a module can receive more within a call.
  uint32_t waitMs = 1000;
  void setTimeout(uint32_t ms) { waitMs = ms; }
  virtual int timedRead() { return available() ? read() : -1; }
  size_t readBytes(uint8_t *dest, size_t count) {
    size_t i = 0;
    for (int c; i < count && (c = timedRead()) >= 0;) dest[i++] = uint8_t(c);
    return i;
  }
  size_t readBytes(char *dest, size_t count) {
    return readBytes(reinterpret_cast<uint8_t *>(dest), count);
  }
  size_t readBytesUntil(char end, char *dest, size_t count) {
    size_t i = 0;
    for (int c; i < count && (c = timedRead()) >= 0 && c != end;) dest[i++] = char(c);
    return i;
  }
  String readString() {
    std::string text;
    for (int c; (c = timedRead()) >= 0;) text += char(c);
    return String(text);
  }
  String readStringUntil(char end) {
    std::string text;
    for (int c; (c = timedRead()) >= 0 && c != end;) text += char(c);
    return String(text);
  }
  double parseFloat() {
    while (available() && !std::strchr("-.0123456789", peek())) read();
    std::string text;
    while (available() && std::strchr("-.0123456789", peek())) text += char(read());
    return std::strtod(text.c_str(), nullptr);
  }
  long parseInt() { return long(parseFloat()); }
