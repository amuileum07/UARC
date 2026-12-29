  // Members of Stream. Nothing arrives later within one call, so no read waits.
  void setTimeout(uint32_t) {}
  size_t readBytes(char *dest, size_t count) {
    return readBytes(reinterpret_cast<uint8_t *>(dest), count);
  }
  size_t readBytesUntil(char end, char *dest, size_t count) {
    size_t i = 0;
    while (i < count && available()) {
      const int c = read();
      if (c == end) break;
      dest[i++] = char(c);
    }
    return i;
  }
  String readString() {
    std::string text;
    while (available()) text += char(read());
    return String(text);
  }
  String readStringUntil(char end) {
    std::string text;
    while (available()) {
      const int c = read();
      if (c == end) break;
      text += char(c);
    }
    return String(text);
  }
  double parseFloat() {
    while (available() && !std::strchr("-.0123456789", peek())) read();
    std::string text;
    while (available() && std::strchr("-.0123456789", peek())) text += char(read());
    return std::strtod(text.c_str(), nullptr);
  }
  long parseInt() { return long(parseFloat()); }
