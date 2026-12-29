#pragma once
// A phone beside the launch pad. It opens the board's web page, or connects to its
// Bluetooth, as the user chose. It loses the board beyond a range that is assumed.
#include "Pipes.h"
#include "RadioModules.h"

namespace uarc {
constexpr uint64_t PHONE_MAC = 0x0250484f4e45;
struct Phone {
  enum Kind { NONE, WEB, BLE_APP, SPP_APP } kind = NONE;
  std::string path = "/", text;
  double distance = 0;
  static constexpr double RANGE = 100; // m, to an antenna inside a rocket.
  AirStats stats; // From the start. Packets are requests, heard are good answers.
  std::string notes; // For the serial log
  Pipes pipes;
  std::function<void(const std::string &)> toBoard; // The board's end of the link

  bool near() const { return distance <= RANGE; }
  void note(const std::string &line) { notes += "\n[UARC] " + line + "\n"; }
  // Everything takes 10 ms, either way.
  struct Late {
    uint32_t at;
    std::function<void()> call;
  };
  std::deque<Late> late;
  void later(std::function<void()> call) { late.push_back({nowUs + 10000, std::move(call)}); }
  void deliver() {
    while (!late.empty() && int32_t(nowUs - late.front().at) >= 0) {
      const auto call = late.front().call;
      late.pop_front();
      if (near()) call();
    }
    pipes.tick();
  }

  // Web: asks for the page about once a second, like a page that reloads itself.
  PipePtr page;
  uint32_t nextAt = 0, startedAt = 0;
  std::string lastAnswer;
  void browse(uint64_t board, const std::string &host) {
    if (page) {
      const std::string &in = page->in;
      const size_t head = in.find("\r\n\r\n");
      size_t length = std::string::npos;
      std::string lower = in.substr(0, head);
      for (char &c : lower) c = char(std::tolower(byte(c)));
      if (const size_t at = lower.find("content-length:"); at != std::string::npos)
        length = std::strtoul(lower.c_str() + at + 15, nullptr, 10);
      const bool whole = head != std::string::npos &&
                         (page->ended || (length != std::string::npos && in.size() >= head + 4 + length));
      const bool stream = head != std::string::npos && lower.find("text/event-stream") != std::string::npos;
      const bool dead = page->state == Pipe::CLOSED || page->ended || nowUs - startedAt > 5000000;
      if (!whole && !stream && !dead) return;
      const bool answered = whole || stream;
      const int code = answered && in.size() > 12 ? std::atoi(in.c_str() + 9) : 0;
      stats.heardBytes += uint32_t(in.size());
      if (code >= 200 && code < 400) ++stats.heard;
      else if (code) ++stats.format;
      else ++stats.failed;
      std::string said = "phone: GET " + path + " -> ";
      said += code ? std::to_string(code) + ", " + std::to_string(in.size() - head - 4) + " bytes"
              : page->refused ? "refused"
                              : "no answer";
      if (std::to_string(code) != lastAnswer) note(said); // Only what changed
      lastAnswer = std::to_string(code);
      pipes.finish(*page);
      page = nullptr;
    }
    if (!near() || int32_t(nowUs - nextAt) < 0) return;
    nextAt = nowUs + 1000000;
    startedAt = nowUs;
    page = pipes.connect(board, 80);
    page->out = "GET " + path + " HTTP/1.1\r\nHost: " + host + "\r\nUser-Agent: UARC phone\r\nAccept: */*\r\nConnection: close\r\n\r\n";
    ++stats.packets;
    stats.bytes += uint32_t(page->out.size());
  }
};
inline Phone phone;
} // namespace uarc
