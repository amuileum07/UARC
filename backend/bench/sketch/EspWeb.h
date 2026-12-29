#pragma once
// The ESP32's web server and HTTP client on simulated TCP. File uploads in a form and
// HTTPS are not modelled.
#include "EspNetwork.h"

enum HTTPMethod { HTTP_ANY = 0, HTTP_GET = 1, HTTP_POST = 2, HTTP_DELETE = 4, HTTP_PUT = 8, HTTP_PATCH = 16, HTTP_HEAD = 32, HTTP_OPTIONS = 64 };
enum HTTPAuthMethod { BASIC_AUTH, DIGEST_AUTH };
enum HTTPUploadStatus { UPLOAD_FILE_START, UPLOAD_FILE_WRITE, UPLOAD_FILE_END, UPLOAD_FILE_ABORTED };
constexpr size_t CONTENT_LENGTH_UNKNOWN = size_t(-1), CONTENT_LENGTH_NOT_SET = size_t(-2);
enum t_http_codes {
  HTTP_CODE_OK = 200, HTTP_CODE_CREATED = 201, HTTP_CODE_ACCEPTED = 202, HTTP_CODE_NO_CONTENT = 204,
  HTTP_CODE_MOVED_PERMANENTLY = 301, HTTP_CODE_FOUND = 302, HTTP_CODE_SEE_OTHER = 303,
  HTTP_CODE_NOT_MODIFIED = 304, HTTP_CODE_BAD_REQUEST = 400, HTTP_CODE_UNAUTHORIZED = 401,
  HTTP_CODE_FORBIDDEN = 403, HTTP_CODE_NOT_FOUND = 404, HTTP_CODE_METHOD_NOT_ALLOWED = 405,
  HTTP_CODE_INTERNAL_SERVER_ERROR = 500, HTTP_CODE_SERVICE_UNAVAILABLE = 503
};
constexpr int HTTPC_ERROR_CONNECTION_REFUSED = -1, HTTPC_ERROR_SEND_HEADER_FAILED = -2,
              HTTPC_ERROR_SEND_PAYLOAD_FAILED = -3, HTTPC_ERROR_NOT_CONNECTED = -4,
              HTTPC_ERROR_CONNECTION_LOST = -5, HTTPC_ERROR_NO_STREAM = -6, HTTPC_ERROR_NO_HTTP_SERVER = -7,
              HTTPC_ERROR_TOO_LESS_RAM = -8, HTTPC_ERROR_ENCODING = -9, HTTPC_ERROR_STREAM_WRITE = -10,
              HTTPC_ERROR_READ_TIMEOUT = -11;

namespace uarc {
struct Field {
  String name, value;
};
inline const Field *findField(const std::vector<Field> &list, const String &name, bool anyCase = false) {
  String wanted = name;
  if (anyCase) wanted.toLowerCase();
  for (const auto &item : list) {
    String own = item.name;
    if (anyCase) own.toLowerCase();
    if (own == wanted) return &item;
  }
  return nullptr;
}
inline String urlDecode(const std::string &text) {
  std::string out;
  for (size_t i = 0; i < text.size(); ++i) {
    if (text[i] == '%' && i + 2 < text.size()) {
      out += char(std::strtol(text.substr(i + 1, 2).c_str(), nullptr, 16));
      i += 2;
    } else {
      out += text[i] == '+' ? ' ' : text[i];
    }
  }
  return String(out);
}
inline void readFields(const std::string &text, std::vector<Field> &out) {
  for (size_t at = 0; at < text.size();) {
    const size_t end = min(text.find('&', at), text.size()), split = text.find('=', at);
    const bool named = split < end;
    if (end > at)
      out.push_back({urlDecode(text.substr(at, (named ? split : end) - at)),
                     named ? urlDecode(text.substr(split + 1, end - split - 1)) : String("")});
    at = end + 1;
  }
}
inline std::string base64(const std::string &in) {
  static const char *letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  std::string out;
  for (size_t i = 0; i < in.size(); i += 3) {
    const uint32_t v = byte(in[i]) << 16 | (i + 1 < in.size() ? byte(in[i + 1]) << 8 : 0) | (i + 2 < in.size() ? byte(in[i + 2]) : 0);
    for (int k = 0; k < 4; ++k) out += i + size_t(k) > in.size() ? '=' : letters[v >> (18 - 6 * k) & 63];
  }
  return out;
}
inline const char *reason(int code) {
  switch (code) {
  case 200: return "OK";
  case 201: return "Created";
  case 204: return "No Content";
  case 302: return "Found";
  case 303: return "See Other";
  case 304: return "Not Modified";
  case 400: return "Bad Request";
  case 401: return "Unauthorized";
  case 403: return "Forbidden";
  case 404: return "Not Found";
  case 500: return "Internal Server Error";
  case 503: return "Service Unavailable";
  default: return "";
  }
}
inline String mimeType(const String &path) {
  constexpr const char *kinds[][2] = {{".html", "text/html"}, {".htm", "text/html"}, {".css", "text/css"},
                                      {".js", "application/javascript"}, {".json", "application/json"},
                                      {".csv", "text/csv"}, {".txt", "text/plain"}, {".png", "image/png"},
                                      {".jpg", "image/jpeg"}, {".svg", "image/svg+xml"}, {".ico", "image/x-icon"},
                                      {".gz", "application/x-gzip"}};
  for (const auto &kind : kinds)
    if (path.endsWith(kind[0])) return kind[1];
  return "application/octet-stream";
}
struct Request {
  HTTPMethod method = HTTP_GET;
  String uri, host;
  std::vector<Field> query, form, headers;
  std::string body;
  bool authorized(const char *user, const char *secret) const {
    const Field *given = findField(headers, "Authorization", true);
    return given && given->value == String("Basic " + base64(std::string(user) + ":" + secret));
  }
};
// Reads one request. False means that the caller sent nothing useful in time.
inline bool readRequest(WiFiClient &from, Request &out) {
  from.setTimeout(5000);
  String line = from.readStringUntil('\n');
  line.trim();
  const int first = line.indexOf(' '), last = line.lastIndexOf(' ');
  if (first <= 0 || last <= first) return false;
  const String word = line.substring(0, first);
  constexpr std::pair<const char *, HTTPMethod> words[] = {{"GET", HTTP_GET}, {"POST", HTTP_POST}, {"PUT", HTTP_PUT}, {"DELETE", HTTP_DELETE}, {"PATCH", HTTP_PATCH}, {"HEAD", HTTP_HEAD}, {"OPTIONS", HTTP_OPTIONS}};
  for (const auto &[name, method] : words)
    if (word == name) out.method = method;
  const std::string target = line.substring(first + 1, last).c_str();
  const size_t mark = target.find('?');
  out.uri = urlDecode(target.substr(0, mark));
  if (mark != std::string::npos) readFields(target.substr(mark + 1), out.query);
  for (;;) {
    line = from.readStringUntil('\n');
    line.trim();
    const int split = line.indexOf(':');
    if (split <= 0) break;
    String value = line.substring(split + 1);
    value.trim();
    out.headers.push_back({line.substring(0, split), value});
  }
  if (const Field *host = findField(out.headers, "Host", true)) out.host = host->value;
  if (const Field *length = findField(out.headers, "Content-Length", true)) {
    out.body.resize(size_t(max(length->value.toInt(), 0L)));
    out.body.resize(from.readBytes(&out.body[0], out.body.size()));
  }
  const Field *type = findField(out.headers, "Content-Type", true);
  if (type && type->value.startsWith("application/x-www-form-urlencoded")) readFields(out.body, out.form);
  return true;
}
inline std::string head(int code, const std::string &type, const std::vector<Field> &extra, size_t length) {
  std::string out = "HTTP/1.1 " + std::to_string(code) + " " + reason(code) + "\r\n";
  if (!type.empty()) out += "Content-Type: " + type + "\r\n";
  if (length == CONTENT_LENGTH_UNKNOWN) out += "Accept-Ranges: none\r\nTransfer-Encoding: chunked\r\n";
  else out += "Content-Length: " + std::to_string(length) + "\r\n";
  for (const auto &item : extra) out += std::string(item.name.c_str()) + ": " + item.value.c_str() + "\r\n";
  return out + "Connection: close\r\n\r\n";
}
} // namespace uarc

struct HTTPUpload {
  HTTPUploadStatus status = UPLOAD_FILE_END;
  String filename, name, type;
  size_t totalSize = 0, currentSize = 0;
  uint8_t buf[1436] = {};
};
class WebServer {
 public:
  using THandlerFunction = std::function<void()>;

 private:
  struct Route {
    String uri;
    HTTPMethod method;
    THandlerFunction call;
    bool folder;
  };
  WiFiServer server;
  WiFiClient now;
  uint32_t since = 0;
  uarc::Request request;
  std::vector<Route> routes;
  THandlerFunction missing;
  std::vector<uarc::Field> args_, sending;
  std::vector<String> collected;
  size_t length = CONTENT_LENGTH_NOT_SET;
  bool chunked = false, cors = false;
  HTTPUpload none;

  void put(const std::string &text) { now.write(reinterpret_cast<const uint8_t *>(text.data()), text.size()); }
  void begin_(int code, const String &type, size_t size) {
    if (cors) sendHeader("Access-Control-Allow-Origin", "*");
    if (length != CONTENT_LENGTH_NOT_SET) size = length;
    chunked = size == CONTENT_LENGTH_UNKNOWN;
    put(uarc::head(code, type.isEmpty() ? "text/html" : type.c_str(), sending, size));
    sending.clear();
    length = CONTENT_LENGTH_NOT_SET;
  }
  void dispatch() {
    args_ = request.query;
    args_.insert(args_.end(), request.form.begin(), request.form.end());
    if (!request.body.empty() && request.form.empty()) args_.push_back({"plain", String(request.body)});
    sending.clear();
    length = CONTENT_LENGTH_NOT_SET;
    chunked = false;
    for (const auto &route : routes) {
      const bool fits = route.folder ? request.uri.startsWith(route.uri) : request.uri == route.uri;
      if (!fits || (route.method != HTTP_ANY && route.method != request.method)) continue;
      const auto call = route.call;
      call();
      if (chunked) sendContent("");
      return;
    }
    if (missing) missing();
    else send(404, "text/plain", "Not found: " + request.uri);
    if (chunked) sendContent("");
  }

 public:
  explicit WebServer(int port = 80) : server(uint16_t(port)) {}
  WebServer(IPAddress, int port = 80) : server(uint16_t(port)) {}
  void on(const String &uri, THandlerFunction call) { on(uri, HTTP_ANY, call); }
  void on(const String &uri, HTTPMethod method, THandlerFunction call, THandlerFunction = {}) {
    routes.push_back({uri, method, call, false});
  }
  void onNotFound(THandlerFunction call) { missing = call; }
  void onFileUpload(THandlerFunction) {}
  template <class Files> void serveStatic(const char *uri, Files &files, const char *path, const char *cache = nullptr) {
    const String from = uri, root = path;
    routes.push_back({from, HTTP_GET, [this, &files, from, root] {
      String name = root + request.uri.substring(from.length());
      name.replace("//", "/");
      if (name.endsWith("/")) name += "index.htm";
      auto file = files.open(name, "r");
      if (!file) return send(404, "text/plain", "Not found: " + request.uri);
      streamFile(file, uarc::mimeType(name));
    }, true});
  }
  void begin(uint16_t port = 0) { server.begin(port); }
  void stop() { server.stop(); }
  void close() { server.stop(); }
  void enableDelay(bool) {}
  void enableCORS(bool on = true) { cors = on; }
  void enableCrossOrigin(bool on = true) { cors = on; }
  void handleClient() {
    if (!now.connected()) {
      now = server.accept();
      since = millis();
      if (!now.connected()) return delay(1); // As the library does.
    }
    if (!now.available()) {
      if (millis() - since > 5000) now.stop();
      return;
    }
    request = {};
    if (uarc::readRequest(now, request)) dispatch();
    now = {};
  }
  String uri() { return request.uri; }
  HTTPMethod method() { return request.method; }
  WiFiClient client() { return now; }
  String hostHeader() { return request.host; }
  String arg(const String &name) {
    const auto *found = uarc::findField(args_, name);
    return found ? found->value : String("");
  }
  String arg(int i) { return i >= 0 && size_t(i) < args_.size() ? args_[size_t(i)].value : String(""); }
  String argName(int i) { return i >= 0 && size_t(i) < args_.size() ? args_[size_t(i)].name : String(""); }
  int args() { return int(args_.size()); }
  bool hasArg(const String &name) { return uarc::findField(args_, name) != nullptr; }
  // Only the headers that the sketch asked for, as in the library.
  void collectHeaders(const char *names[], size_t n) { collected.assign(names, names + n); }
  template <class... Names> void collectHeaders(const char *name, Names... names) { collected = {String(name), String(names)...}; }
  bool hasHeader(const String &name) {
    bool kept = false;
    for (const auto &item : collected) kept = kept || !strcasecmp(item.c_str(), name.c_str());
    return kept && uarc::findField(request.headers, name, true);
  }
  String header(const String &name) { return hasHeader(name) ? uarc::findField(request.headers, name, true)->value : String(""); }
  bool authenticate(const char *user, const char *secret) { return request.authorized(user, secret); }
  void requestAuthentication(HTTPAuthMethod = BASIC_AUTH, const char *realm = nullptr, const String &text = "") {
    sendHeader("WWW-Authenticate", String("Basic realm=\"") + (realm ? realm : "Login Required") + "\"");
    send(401, "text/html", text);
  }
  void sendHeader(const String &name, const String &value, bool first = false) {
    sending.insert(first ? sending.begin() : sending.end(), {name, value});
  }
  void setContentLength(size_t n) { length = n; }
  void send(int code, const char *type = nullptr, const String &content = "") {
    begin_(code, type ? type : "", content.length());
    if (content.length()) sendContent(content);
  }
  void send(int code, const String &type, const String &content) { send(code, type.c_str(), content); }
  void send(int code, const char *type, const char *content) { send(code, type, String(content)); }
  void send(int code, const char *type, const char *content, size_t n) { send_P(code, type, content, n); }
  void send_P(int code, const char *type, const char *content) { send(code, type, String(content)); }
  void send_P(int code, const char *type, const char *content, size_t n) {
    begin_(code, type, n);
    sendContent(content, n);
  }
  void sendContent(const String &content) { sendContent(content.c_str(), content.length()); }
  void sendContent(const char *content, size_t n) {
    if (chunked) {
      char size[12];
      std::snprintf(size, sizeof(size), "%zx\r\n", n);
      put(size);
    }
    put(std::string(content, n));
    if (chunked) put("\r\n");
    if (!n) chunked = false;
  }
  void sendContent_P(const char *content) { sendContent(String(content)); }
  void sendContent_P(const char *content, size_t n) { sendContent(content, n); }
  template <class Source> size_t streamFile(Source &file, const String &type, int code = 200) {
    begin_(code, type, file.size());
    std::string part(1024, 0);
    size_t all = 0;
    while (const size_t n = file.readBytes(&part[0], part.size())) all += now.write(reinterpret_cast<const uint8_t *>(part.data()), n);
    return all;
  }
  HTTPUpload &upload() { return none; }
  static String urlDecode(const String &text) { return uarc::urlDecode(text.c_str()); }
};

class HTTPClient {
  WiFiClient own;
  WiFiClient *link = &own;
  String host, path;
  uint16_t port = 80;
  bool plain = true;
  std::vector<uarc::Field> out, in;
  std::vector<String> wanted;
  int size = -1, timeout = 5000, connecting = 5000;

 public:
  bool begin(const String &url) {
    std::string text = url.c_str();
    plain = text.rfind("http://", 0) == 0;
    if (!plain && text.rfind("https://", 0) != 0) return false;
    text = text.substr(plain ? 7 : 8);
    const size_t slash = min(text.find('/'), text.size());
    const std::string place = text.substr(0, slash);
    const size_t colon = place.find(':');
    host = String(place.substr(0, colon));
    port = colon == std::string::npos ? (plain ? 80 : 443) : uint16_t(std::atoi(place.c_str() + colon + 1));
    path = slash < text.size() ? String(text.substr(slash)) : String("/");
    out.clear();
    return true;
  }
  bool begin(const char *url) { return begin(String(url)); }
  bool begin(const String &url, const char *) { return begin(url); }
  bool begin(WiFiClient &client, const String &url) {
    link = &client;
    return begin(url);
  }
  bool begin(const String &to, uint16_t at, const String &uri = "/") {
    begin("http://" + to + uri);
    port = at;
    return true;
  }
  bool begin(WiFiClient &client, const String &to, uint16_t at, const String &uri = "/", bool = false) {
    link = &client;
    return begin(to, at, uri);
  }
  void end() {
    link->stop();
    size = -1;
  }
  bool connected() { return link->connected(); }
  void setReuse(bool) {}
  void setUserAgent(const String &) {}
  void setTimeout(uint16_t ms) { timeout = ms; }
  void setConnectTimeout(int32_t ms) { connecting = ms; }
  template <class T> void setFollowRedirects(T) {}
  void setAuthorization(const char *user, const char *secret) {
    addHeader("Authorization", String("Basic " + uarc::base64(std::string(user) + ":" + secret)));
  }
  void addHeader(const String &name, const String &value, bool = false, bool = true) { out.push_back({name, value}); }
  void collectHeaders(const char *names[], size_t n) { wanted.assign(names, names + n); }
  int GET() { return sendRequest("GET"); }
  int POST(const String &body) { return sendRequest("POST", body); }
  int POST(uint8_t *body, size_t n) { return sendRequest("POST", body, n); }
  int PUT(const String &body) { return sendRequest("PUT", body); }
  int PUT(uint8_t *body, size_t n) { return sendRequest("PUT", body, n); }
  int PATCH(const String &body) { return sendRequest("PATCH", body); }
  int sendRequest(const char *method, const String &body) {
    return sendRequest(method, reinterpret_cast<const uint8_t *>(body.c_str()), body.length());
  }
  int sendRequest(const char *method, const uint8_t *body = nullptr, size_t n = 0) {
    in.clear();
    size = -1;
    if (!plain || !link->connect(host, port, connecting)) return HTTPC_ERROR_CONNECTION_REFUSED;
    std::string text = std::string(method) + " " + path.c_str() + " HTTP/1.1\r\nHost: " + host.c_str() +
                       "\r\nUser-Agent: ESP32HTTPClient\r\nConnection: close\r\n";
    for (const auto &item : out) text += std::string(item.name.c_str()) + ": " + item.value.c_str() + "\r\n";
    if (n) text += "Content-Length: " + std::to_string(n) + "\r\n";
    text += "\r\n";
    if (link->print(text) != text.size()) return HTTPC_ERROR_SEND_HEADER_FAILED;
    if (n && link->write(body, n) != n) return HTTPC_ERROR_SEND_PAYLOAD_FAILED;
    link->Stream::setTimeout(uint32_t(timeout));
    String line = link->readStringUntil('\n');
    if (line.isEmpty()) return link->connected() ? HTTPC_ERROR_READ_TIMEOUT : HTTPC_ERROR_CONNECTION_LOST;
    if (!line.startsWith("HTTP/1.")) return HTTPC_ERROR_NO_HTTP_SERVER;
    const int code = int(line.substring(9).toInt());
    for (;;) {
      line = link->readStringUntil('\n');
      line.trim();
      const int split = line.indexOf(':');
      if (split <= 0) break;
      String value = line.substring(split + 1);
      value.trim();
      in.push_back({line.substring(0, split), value});
    }
    if (const auto *length = uarc::findField(in, "Content-Length", true)) size = int(length->value.toInt());
    return code;
  }
  int getSize() { return size; }
  String getString() {
    std::string text;
    const auto *coding = uarc::findField(in, "Transfer-Encoding", true);
    if (coding && coding->value == "chunked") {
      while (const long n = std::strtol(link->readStringUntil('\n').c_str(), nullptr, 16)) {
        std::string part(size_t(n), 0);
        part.resize(link->readBytes(&part[0], part.size()));
        text += part;
        link->readStringUntil('\n');
        if (long(part.size()) < n) break;
      }
      return String(text);
    }
    if (size < 0) return link->readString();
    text.resize(size_t(size));
    text.resize(link->readBytes(&text[0], text.size()));
    return String(text);
  }
  WiFiClient &getStream() { return *link; }
  WiFiClient *getStreamPtr() { return link; }
  int writeToStream(Stream *to) {
    const String text = getString();
    return int(to->print(text));
  }
  String header(const char *name) {
    for (const auto &item : wanted)
      if (!strcasecmp(item.c_str(), name))
        if (const auto *found = uarc::findField(in, name, true)) return found->value;
    return "";
  }
  bool hasHeader(const char *name) { return !header(name).isEmpty(); }
  static String errorToString(int code) {
    switch (code) {
    case HTTPC_ERROR_CONNECTION_REFUSED: return "connection refused";
    case HTTPC_ERROR_SEND_HEADER_FAILED: return "send header failed";
    case HTTPC_ERROR_SEND_PAYLOAD_FAILED: return "send payload failed";
    case HTTPC_ERROR_NOT_CONNECTED: return "not connected";
    case HTTPC_ERROR_CONNECTION_LOST: return "connection lost";
    case HTTPC_ERROR_NO_HTTP_SERVER: return "no HTTP server";
    case HTTPC_ERROR_READ_TIMEOUT: return "read Timeout";
    default: return "";
    }
  }
};

// TLS has no partner here, so a secure connection always fails.
class WiFiClientSecure : public WiFiClient {
 public:
  void setInsecure() {}
  void setCACert(const char *) {}
  void setCertificate(const char *) {}
  void setPrivateKey(const char *) {}
  void setHandshakeTimeout(unsigned long) {}
  template <class Host> int connect(Host, uint16_t, int32_t = 0) {
    delay(100);
    return 0;
  }
};
class DNSServer {
 public:
  template <class... Args> bool start(Args &&...) { return true; }
  template <class T> void setErrorReplyCode(T) {}
  void setTTL(uint32_t) {}
  void stop() {}
  void processNextRequest() { uarc::spend(5); }
};
enum class DNSReplyCode { NoError, FormError, ServerFailure, NonExistentDomain };
struct MDNSResponder {
  bool begin(const char *name) {
    uarc::wifi.host = name;
    return true;
  }
  bool begin(const String &name) { return begin(name.c_str()); }
  void end() { uarc::wifi.host.clear(); }
  template <class... Args> bool addService(Args &&...) { return true; }
  template <class... Args> bool addServiceTxt(Args &&...) { return true; }
  IPAddress queryHost(const String &name, uint32_t = 2000) {
    return IPAddress::of(uarc::wifi.resolve(std::string(name.c_str()) + ".local"));
  }
};
inline MDNSResponder MDNS;
class WiFiMulti {
  std::vector<uarc::Field> list;
  size_t at = 0;

 public:
  bool addAP(const char *name, const char *secret = nullptr) {
    list.push_back({name, secret ? secret : ""});
    return true;
  }
  uint8_t run(uint32_t timeout = 5000, bool = false) {
    if (WiFi.isConnected() || list.empty()) return WiFi.status();
    const auto &item = list[at++ % list.size()];
    WiFi.begin(item.name, item.value);
    for (uint32_t t = 0; t < timeout && !WiFi.isConnected(); t += 10) delay(10);
    return WiFi.status();
  }
};
enum ota_error_t { OTA_AUTH_ERROR, OTA_BEGIN_ERROR, OTA_CONNECT_ERROR, OTA_RECEIVE_ERROR, OTA_END_ERROR };
constexpr int U_FLASH = 0, U_SPIFFS = 100;
// Nobody uploads anything during a flight.
class ArduinoOTAClass {
  template <class F> ArduinoOTAClass &skip(const F &) { return *this; }

 public:
  ArduinoOTAClass &setHostname(const char *name) { return skip(name); }
  ArduinoOTAClass &setPassword(const char *word) { return skip(word); }
  ArduinoOTAClass &setPasswordHash(const char *word) { return skip(word); }
  ArduinoOTAClass &setPort(uint16_t port) { return skip(port); }
  ArduinoOTAClass &onStart(std::function<void()> f) { return skip(f); }
  ArduinoOTAClass &onEnd(std::function<void()> f) { return skip(f); }
  ArduinoOTAClass &onProgress(std::function<void(unsigned, unsigned)> f) { return skip(f); }
  ArduinoOTAClass &onError(std::function<void(ota_error_t)> f) { return skip(f); }
  int getCommand() { return U_FLASH; }
  void begin() {}
  void handle() { uarc::spend(5); }
};
inline ArduinoOTAClass ArduinoOTA;
// The clock stays unset without the internet.
inline void configTime(long, int, const char *, const char * = nullptr, const char * = nullptr) {}
inline void configTzTime(const char *, const char *, const char * = nullptr, const char * = nullptr) {}
inline bool getLocalTime(struct tm *, uint32_t ms = 5000) {
  delay(ms);
  return false;
}
