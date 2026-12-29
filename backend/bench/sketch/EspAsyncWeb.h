#pragma once
// ESPAsyncWebServer on simulated TCP. Handlers run in a task of their own, as on the
// board. WebSocket and event-source pages have no visitors here.
#include "EspWeb.h"

class AsyncWebServerRequest;
using WebRequestMethodComposite = uint8_t;
using ArRequestHandlerFunction = std::function<void(AsyncWebServerRequest *)>;
using ArUploadHandlerFunction = std::function<void(AsyncWebServerRequest *, const String &, size_t, uint8_t *, size_t, bool)>;
using ArBodyHandlerFunction = std::function<void(AsyncWebServerRequest *, uint8_t *, size_t, size_t, size_t)>;
using AwsTemplateProcessor = std::function<String(const String &)>;
using AwsResponseFiller = std::function<size_t(uint8_t *, size_t, size_t)>;

class AsyncClient {
  WiFiClient link;

 public:
  explicit AsyncClient(WiFiClient c = {}) : link(c) {}
  IPAddress remoteIP() { return link.remoteIP(); }
  uint16_t remotePort() { return link.remotePort(); }
  bool connected() { return link.connected(); }
  void close(bool = false) { link.stop(); }
};
class AsyncWebParameter {
 public:
  String name_, value_;
  bool post = false;
  const String &name() const { return name_; }
  const String &value() const { return value_; }
  size_t size() const { return value_.length(); }
  bool isPost() const { return post; }
  bool isFile() const { return false; }
};
class AsyncWebServerResponse {
 public:
  int code = 200;
  String type;
  std::vector<uarc::Field> headers;
  std::string body;
  virtual ~AsyncWebServerResponse() = default;
  void setCode(int c) { code = c; }
  void setContentType(const String &t) { type = t; }
  void setContentLength(size_t) {}
  bool addHeader(const String &name, const String &value, bool = true) {
    headers.push_back({name, value});
    return true;
  }
};
class AsyncResponseStream : public AsyncWebServerResponse, public Print {
 public:
  using Print::write;
  size_t write(uint8_t b) override {
    body += char(b);
    return 1;
  }
  size_t write(const uint8_t *data, size_t n) override {
    body.append(reinterpret_cast<const char *>(data), n);
    return n;
  }
};
class AsyncWebServerRequest {
  WiFiClient link;
  AsyncClient shown;
  std::vector<AsyncWebParameter> list;
  bool answered = false;
  static std::string fill(const std::string &text, const AwsTemplateProcessor &call) {
    if (!call) return text;
    std::string out;
    for (size_t at = 0; at < text.size();) {
      const size_t open = text.find('%', at), close = open == std::string::npos ? open : text.find('%', open + 1);
      if (close == std::string::npos) return out + text.substr(at);
      const std::string name = text.substr(open + 1, close - open - 1);
      out += text.substr(at, open - at);
      if (name.empty()) out += '%';
      else if (name.size() < 33) out += call(String(name)).c_str();
      else {
        out += '%';
        at = open + 1;
        continue;
      }
      at = close + 1;
    }
    return out;
  }

 public:
  uarc::Request from;
  void *_tempObject = nullptr;
  AsyncWebServerRequest(WiFiClient c, uarc::Request r) : link(c), shown(c), from(std::move(r)) {
    for (const auto &item : from.query) list.push_back({item.name, item.value, false});
    for (const auto &item : from.form) list.push_back({item.name, item.value, true});
    if (!from.body.empty() && from.form.empty()) list.push_back({"body", String(from.body), true});
  }
  AsyncClient *client() { return &shown; }
  const String &url() const { return from.uri; }
  const String &host() const { return from.host; }
  WebRequestMethodComposite method() const { return uint8_t(from.method); }
  size_t contentLength() const { return from.body.size(); }
  size_t params() const { return list.size(); }
  const AsyncWebParameter *getParam(size_t i) const { return i < list.size() ? &list[i] : nullptr; }
  const AsyncWebParameter *getParam(const String &name, bool post = false, bool = false) const {
    for (const auto &item : list)
      if (item.name_ == name && item.post == post) return &item;
    return nullptr;
  }
  bool hasParam(const String &name, bool post = false, bool = false) const { return getParam(name, post) != nullptr; }
  size_t args() const { return list.size(); }
  bool hasArg(const char *name) const { return hasParam(name) || hasParam(name, true); }
  String arg(const String &name) const {
    const auto *found = getParam(name) ? getParam(name) : getParam(name, true);
    return found ? found->value_ : String("");
  }
  bool hasHeader(const String &name) const { return uarc::findField(from.headers, name, true) != nullptr; }
  String header(const char *name) const {
    const auto *found = uarc::findField(from.headers, name, true);
    return found ? found->value : String("");
  }
  bool authenticate(const char *user, const char *secret, const char * = nullptr, bool = false) const { return from.authorized(user, secret); }
  void requestAuthentication(const char *realm = nullptr, bool = true) {
    auto *out = beginResponse(401);
    out->addHeader("WWW-Authenticate", String("Basic realm=\"") + (realm ? realm : "Login Required") + "\"");
    send(out);
  }
  AsyncWebServerResponse *beginResponse(int code, const String &type = "", const String &content = "", AwsTemplateProcessor call = nullptr) {
    auto *out = new AsyncWebServerResponse;
    out->code = code;
    out->type = type;
    out->body = fill(content.c_str(), call);
    return out;
  }
  AsyncWebServerResponse *beginResponse(int code, const String &type, const uint8_t *data, size_t n, AwsTemplateProcessor = nullptr) {
    auto *out = beginResponse(code, type);
    out->body.assign(reinterpret_cast<const char *>(data), n);
    return out;
  }
  AsyncWebServerResponse *beginResponse_P(int code, const String &type, const uint8_t *data, size_t n) { return beginResponse(code, type, data, n); }
  AsyncWebServerResponse *beginResponse_P(int code, const String &type, const char *text, AwsTemplateProcessor call = nullptr) { return beginResponse(code, type, text, call); }
  AsyncWebServerResponse *beginChunkedResponse(const String &type, AwsResponseFiller call) {
    auto *out = beginResponse(200, type);
    uint8_t part[1024];
    while (const size_t n = call(part, sizeof(part), out->body.size())) out->body.append(reinterpret_cast<const char *>(part), n);
    return out;
  }
  AsyncResponseStream *beginResponseStream(const String &type, size_t = 1460) {
    auto *out = new AsyncResponseStream;
    out->type = type;
    return out;
  }
  void send(AsyncWebServerResponse *out) {
    if (!answered) {
      answered = true;
      link.print(uarc::head(out->code, out->type.c_str(), out->headers, out->body.size()));
      if (from.method != HTTP_HEAD) link.write(reinterpret_cast<const uint8_t *>(out->body.data()), out->body.size());
    }
    delete out;
  }
  void send(int code, const String &type = "", const String &content = "", AwsTemplateProcessor call = nullptr) { send(beginResponse(code, type, content, call)); }
  void send(int code, const String &type, const uint8_t *data, size_t n) { send(beginResponse(code, type, data, n)); }
  void send_P(int code, const String &type, const char *text, AwsTemplateProcessor call = nullptr) { send(code, type, text, call); }
  void send_P(int code, const String &type, const uint8_t *data, size_t n) { send(code, type, data, n); }
  template <class Files, class = decltype(std::declval<Files &>().open("", "r"))>
  void send(Files &files, const String &path, const String &type = "", bool download = false, AwsTemplateProcessor call = nullptr) {
    auto file = files.open(path, "r");
    if (!file) return send(404);
    std::string text(file.size(), 0);
    file.readBytes(&text[0], text.size());
    auto *out = beginResponse(200, type.isEmpty() ? uarc::mimeType(path) : type);
    out->body = fill(text, call);
    if (download) out->addHeader("Content-Disposition", "attachment");
    send(out);
  }
  void sendChunked(const String &type, AwsResponseFiller call) { send(beginChunkedResponse(type, call)); }
  void redirect(const String &to, int code = 302) {
    auto *out = beginResponse(code);
    out->addHeader("Location", to);
    send(out);
  }
  void onDisconnect(std::function<void()>) {}
};

class AsyncWebHandler {
 public:
  virtual ~AsyncWebHandler() = default;
  virtual bool canHandle(AsyncWebServerRequest *) { return false; }
  virtual void handleRequest(AsyncWebServerRequest *) {}
  AsyncWebHandler &setFilter(std::function<bool(AsyncWebServerRequest *)>) { return *this; }
  AsyncWebHandler &setAuthentication(const char *, const char *) { return *this; }
};
class AsyncStaticWebHandler : public AsyncWebHandler {
 public:
  String uri, first = "index.htm";
  AwsTemplateProcessor call;
  std::function<bool(AsyncWebServerRequest *, const String &, const AwsTemplateProcessor &)> open;
  String root;
  AsyncStaticWebHandler &setDefaultFile(const char *name) {
    first = name;
    return *this;
  }
  AsyncStaticWebHandler &setCacheControl(const char *) { return *this; }
  AsyncStaticWebHandler &setTemplateProcessor(AwsTemplateProcessor f) {
    call = f;
    return *this;
  }
};
struct AsyncWebSocketClient {
  uint32_t id() { return 0; }
  IPAddress remoteIP() { return {}; }
  template <class... Args> void text(Args &&...) {}
  template <class... Args> void binary(Args &&...) {}
  template <class... Args> void printf(Args &&...) {}
  void ping() {}
  void close() {}
};
enum AwsEventType { WS_EVT_CONNECT, WS_EVT_DISCONNECT, WS_EVT_PONG, WS_EVT_ERROR, WS_EVT_DATA };
enum AwsFrameType { WS_CONTINUATION, WS_TEXT, WS_BINARY, WS_DISCONNECT = 8, WS_PING, WS_PONG };
struct AwsFrameInfo {
  uint8_t message_opcode, opcode;
  uint32_t num;
  uint8_t final, masked;
  uint64_t len, index;
};
class AsyncWebSocket : public AsyncWebHandler {
 public:
  explicit AsyncWebSocket(const String &) {}
  void onEvent(std::function<void(AsyncWebSocket *, AsyncWebSocketClient *, AwsEventType, void *, uint8_t *, size_t)>) {}
  template <class... Args> void textAll(Args &&...) { uarc::spend(5); }
  template <class... Args> void binaryAll(Args &&...) { uarc::spend(5); }
  template <class... Args> void printfAll(Args &&...) { uarc::spend(5); }
  template <class... Args> void text(Args &&...) {}
  size_t count() const { return 0; }
  bool availableForWriteAll() { return true; }
  void cleanupClients(uint16_t = 8) {}
  void closeAll() {}
  void enable(bool) {}
};
struct AsyncEventSourceClient {
  uint32_t lastId() { return 0; }
  template <class... Args> void send(Args &&...) {}
};
class AsyncEventSource : public AsyncWebHandler {
 public:
  explicit AsyncEventSource(const String &) {}
  void onConnect(std::function<void(AsyncEventSourceClient *)>) {}
  template <class... Args> void send(Args &&...) { uarc::spend(5); }
  size_t count() const { return 0; }
  void close() {}
};
struct DefaultHeaders {
  std::vector<uarc::Field> list;
  static DefaultHeaders &Instance() {
    static DefaultHeaders one;
    return one;
  }
  void addHeader(const String &name, const String &value) { list.push_back({name, value}); }
};
class AsyncWebServer {
  struct Route {
    String uri;
    WebRequestMethodComposite method;
    ArRequestHandlerFunction call;
    ArBodyHandlerFunction body;
  };
  WiFiServer server;
  uint16_t port;
  std::vector<Route> routes;
  std::vector<std::unique_ptr<AsyncStaticWebHandler>> folders;
  std::vector<AsyncWebHandler *> handlers;
  ArRequestHandlerFunction missing;
  bool started = false;

  void answer(AsyncWebServerRequest &request) {
    for (const auto &route : routes) {
      // A route also takes everything below its address, as in the library.
      if (request.url() != route.uri && !request.url().startsWith(route.uri + "/")) continue;
      if (route.method != HTTP_ANY && !(route.method & request.method())) continue;
      if (route.body && !request.from.body.empty())
        route.body(&request, reinterpret_cast<uint8_t *>(&request.from.body[0]), request.from.body.size(), 0, request.from.body.size());
      if (route.call) route.call(&request);
      return;
    }
    for (auto *item : handlers)
      if (item->canHandle(&request)) return item->handleRequest(&request);
    for (const auto &item : folders) {
      if (!request.url().startsWith(item->uri)) continue;
      String name = item->root + request.url().substring(item->uri.length());
      name.replace("//", "/");
      if (name.endsWith("/")) name += item->first;
      if (item->open(&request, name, item->call)) return;
    }
    if (missing) missing(&request);
    else request.send(404);
  }
  void serve() {
    for (;;) {
      WiFiClient client = server.accept();
      uarc::Request request;
      if (!client.connected()) {
        delay(2);
      } else if (uarc::readRequest(client, request)) {
        AsyncWebServerRequest one(client, request);
        answer(one);
      }
    }
  }

 public:
  explicit AsyncWebServer(uint16_t at) : server(at), port(at) {}
  void begin() {
    server.begin();
    if (!started) uarc::startTask("async_tcp", 3, [this] { serve(); })->hidden = true;
    started = true;
  }
  void end() { server.stop(); }
  void reset() { routes.clear(); }
  AsyncWebHandler &on(const char *uri, ArRequestHandlerFunction call) { return on(uri, HTTP_ANY, call); }
  AsyncWebHandler &on(const char *uri, WebRequestMethodComposite method, ArRequestHandlerFunction call, ArUploadHandlerFunction = nullptr, ArBodyHandlerFunction body = nullptr) {
    static AsyncWebHandler none;
    routes.push_back({uri, method, call, body});
    return none;
  }
  void onNotFound(ArRequestHandlerFunction call) { missing = call; }
  AsyncWebHandler &addHandler(AsyncWebHandler *item) {
    handlers.push_back(item);
    return *item;
  }
  bool removeHandler(AsyncWebHandler *) { return true; }
  template <class Files> AsyncStaticWebHandler &serveStatic(const char *uri, Files &files, const char *path, const char * = nullptr) {
    auto item = std::make_unique<AsyncStaticWebHandler>();
    item->uri = uri;
    item->root = path;
    item->open = [&files](AsyncWebServerRequest *request, const String &name, const AwsTemplateProcessor &call) {
      if (!files.exists(name)) return false;
      request->send(files, name, String(""), false, call);
      return true;
    };
    folders.push_back(std::move(item));
    return *folders.back();
  }
};
