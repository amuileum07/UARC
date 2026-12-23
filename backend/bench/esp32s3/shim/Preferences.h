#pragma once
#ifdef UARC_OFFLINE
// The host creates a disposable checkpoint per test. Only simulated reboots
// in that test share it. No board or application preferences are accessed.
static uint32_t nvs_writes = 0, nvs_errors = 0, nvs_at_boot = 0;
struct Preferences {
  const char *path = nullptr;
  FILE *checkpoint = nullptr;
  ~Preferences() { if (checkpoint) std::fclose(checkpoint); }
  bool begin(const char *, bool) {
    path = std::getenv("UARC_TEMP_NVS");
    if (path && *path && !checkpoint) checkpoint = std::fopen(path, "r+b");
    return path != nullptr && *path != '\0';
  }
  size_t getBytes(const char *, void *data, size_t count) {
    if (!checkpoint || std::fseek(checkpoint, 0, SEEK_SET)) return 0;
    return std::fread(data, 1, count, checkpoint);
  }
  size_t putBytes(const char *, const void *data, size_t count) {
    if (frame.flags & STORE_FAIL || !path || !*path) { ++nvs_errors; return 0; }
    // The flight tree uses a single fixed-size record. Keep its handle open
    // for this boot, but commit every write before acknowledging it.
    if (!checkpoint) checkpoint = std::fopen(path, "w+b");
    if (!checkpoint || std::fseek(checkpoint, 0, SEEK_SET)) { ++nvs_errors; return 0; }
    const auto written = std::fwrite(data, 1, count, checkpoint);
    const bool ok = std::fflush(checkpoint) == 0 && written == count;
    if (ok) ++nvs_writes;
    else ++nvs_errors;
    return ok ? count : 0;
  }
};
#else
#include_next <Preferences.h>
#endif
