#pragma once
// Reliable byte streams over the simulated radios: TCP on WiFi and the links of
// Bluetooth. Lost pieces go out again, and a peer that stays silent ends the stream.
#include "SketchCore.h"
#include <map>

namespace uarc {
struct Pipe {
  enum State { OPENING, OPEN, CLOSED } state = OPENING;
  uint64_t peer = 0;
  uint16_t port = 0, remote = 0;
  std::string in, out;         // Unread bytes, and bytes that the peer has not confirmed.
  uint32_t acked = 0, got = 0; // Where out starts, and where the next piece must start.
  size_t sent = 0, window = 0; // How much of out is on its way, and how much may be.
  bool caller = false, owing = false, refused = false;
  bool ending = false, finSent = false, finished = false; // This side stops sending.
  bool ended = false;                                     // The other side has stopped.
  uint32_t heardAt = 0, resendAt = 0, progressAt = 0, beatAt = 0;
};
using PipePtr = std::shared_ptr<Pipe>;

class Pipes {
  enum Flag : uint8_t { SYN = 1, FIN = 2, RST = 4, KEEP = 8 };
  struct Head {
    uint16_t from = 0, to = 0;
    uint32_t seq = 0, ack = 0;
    uint16_t window = 0;
    uint8_t flags = 0, spare = 0;
  };
  static_assert(sizeof(Head) == 16);

  void emit(Pipe &p, uint8_t flags, size_t at = 0, size_t n = 0) {
    const Head head{p.port, p.remote, uint32_t(p.acked + at), p.got,
                    uint16_t(WINDOW - min(WINDOW, p.in.size())), flags, 0};
    std::string wire(reinterpret_cast<const char *>(&head), sizeof(head));
    p.owing = false;
    p.beatAt = nowUs;
    send(p.peer, wire + p.out.substr(at, n), n > 0);
  }

 public:
  static constexpr size_t SEGMENT = 1436, WINDOW = 5744; // The ESP32's own values.
  std::function<void(uint64_t, const std::string &, bool)> send;
  uint32_t retry = 200000, patience = 12000000;
  uint32_t beat = 0; // A Bluetooth link sends something even when idle.
  std::vector<PipePtr> all;
  std::map<uint16_t, std::deque<PipePtr>> doors; // Ports that accept callers.
  uint16_t nextPort = 49152;

  PipePtr connect(uint64_t peer, uint16_t port) {
    auto p = std::make_shared<Pipe>();
    p->peer = peer;
    p->port = nextPort++;
    p->remote = port;
    p->caller = true;
    p->heardAt = p->progressAt = nowUs;
    p->resendAt = nowUs + 1000000;
    all.push_back(p);
    emit(*p, SYN);
    return p;
  }
  PipePtr accept(uint16_t port) {
    const auto door = doors.find(port);
    if (door == doors.end() || door->second.empty()) return nullptr;
    const PipePtr p = door->second.front();
    door->second.pop_front();
    return p;
  }
  void finish(Pipe &p) {
    p.ending = true;
    if (p.state == Pipe::OPENING) p.state = Pipe::CLOSED;
    push(p);
  }
  void cut(Pipe &p) {
    if (p.state == Pipe::CLOSED) return;
    emit(p, RST);
    p.state = Pipe::CLOSED;
  }
  std::string read(Pipe &p, size_t n) {
    const std::string data = p.in.substr(0, n);
    const bool full = p.in.size() + SEGMENT > WINDOW;
    p.in.erase(0, data.size());
    if (full && p.in.size() + SEGMENT <= WINDOW && p.state == Pipe::OPEN) emit(p, 0);
    return data;
  }
  void push(Pipe &p) {
    if (p.state != Pipe::OPEN) return;
    const bool idle = !p.sent && !p.finSent;
    while (p.sent < min(p.out.size(), p.window)) {
      const size_t n = min(SEGMENT, min(p.out.size(), p.window) - p.sent);
      if (n < SEGMENT && p.sent && !p.ending) break; // Wait, so that more fits in.
      emit(p, 0, p.sent, n);
      p.sent += n;
    }
    if (p.ending && !p.finSent && p.sent == p.out.size()) {
      emit(p, FIN, p.sent);
      p.finSent = true;
    }
    if (idle && (p.sent || p.finSent)) {
      p.resendAt = nowUs + retry;
      p.progressAt = nowUs;
    }
    if (p.owing) emit(p, 0);
  }
  void take(uint64_t peer, const std::string &wire) {
    Head head;
    if (wire.size() < sizeof(head)) return;
    std::memcpy(&head, wire.data(), sizeof(head));
    const std::string data = wire.substr(sizeof(head));
    PipePtr p;
    for (const auto &item : all)
      if (item->peer == peer && item->port == head.to && item->remote == head.from) p = item;
    if (!p) {
      if (head.flags & RST) return;
      p = std::make_shared<Pipe>();
      p->peer = peer;
      p->port = head.to;
      p->remote = head.from;
      const auto door = doors.find(head.to);
      if (!(head.flags & SYN) || door == doors.end() || door->second.size() >= 4) return emit(*p, RST);
      p->state = Pipe::OPEN;
      p->window = head.window;
      p->heardAt = p->progressAt = nowUs;
      all.push_back(p);
      door->second.push_back(p);
      emit(*p, SYN);
      signal(&doors);
      return;
    }
    p->heardAt = nowUs;
    if (head.flags & RST) {
      p->refused = p->state == Pipe::OPENING;
      p->state = Pipe::CLOSED;
      return signal(p.get());
    }
    if (head.flags & SYN) {
      if (!p->caller) return emit(*p, SYN);
      if (p->state == Pipe::OPENING) p->state = Pipe::OPEN;
      p->owing = true;
    }
    p->window = head.window;
    const uint32_t passed = head.ack - p->acked;
    if (passed && passed <= p->out.size() + p->finSent) {
      const size_t n = min(size_t(passed), p->out.size());
      if (passed > p->out.size()) p->finished = true;
      p->out.erase(0, n);
      p->sent -= min(p->sent, n);
      p->acked += passed;
      p->progressAt = nowUs;
      p->resendAt = nowUs + retry;
    }
    const uint32_t old = p->got - head.seq;
    if (old < data.size() && p->in.size() < WINDOW) {
      p->in += data.substr(old);
      p->got += uint32_t(data.size() - old);
    }
    if (head.flags & FIN && head.seq + data.size() == p->got && !p->ended) {
      p->ended = true;
      ++p->got;
    }
    if (!data.empty() || head.flags & (FIN | KEEP)) p->owing = true;
    push(*p);
    if (p->finished && p->ended) p->state = Pipe::CLOSED;
    signal(p.get());
  }
  void tick() {
    const auto list = all;
    for (const auto &p : list) {
      if (p->state == Pipe::CLOSED) continue;
      const bool waits = p->state == Pipe::OPENING || p->sent || p->finSent || !p->out.empty();
      const uint32_t quiet = nowUs - p->heardAt;
      if ((waits && !p->finished && nowUs - p->progressAt > patience && quiet > patience) ||
          (beat && quiet > patience) || (p->finished && quiet > 2000000)) {
        p->state = Pipe::CLOSED;
        signal(p.get());
      } else if (waits && !p->finished && int32_t(nowUs - p->resendAt) >= 0) {
        p->resendAt = nowUs + (p->state == Pipe::OPENING ? 1000000 : 2 * retry);
        if (p->state == Pipe::OPENING) {
          emit(*p, SYN);
        } else if (!p->window && !p->out.empty()) {
          emit(*p, KEEP);
        } else {
          p->sent = 0;
          p->finSent = false;
          push(*p);
        }
      } else if (beat && nowUs - p->beatAt >= beat) {
        emit(*p, KEEP);
      }
    }
    all.erase(std::remove_if(all.begin(), all.end(), [](const PipePtr &p) { return p->state == Pipe::CLOSED; }),
              all.end());
  }
};

// The sketch's hold on a stream. The stream ends when the last copy goes away.
struct Socket {
  Pipes &pipes;
  PipePtr pipe;
  Socket(Pipes &owner, PipePtr p) : pipes(owner), pipe(std::move(p)) {}
  ~Socket() { pipes.finish(*pipe); }
};
} // namespace uarc
