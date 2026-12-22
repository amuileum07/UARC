#pragma once
#ifdef UARC_OFFLINE
// The host creates a disposable checkpoint per test. Only simulated reboots
// in that test share it. No board or application preferences are accessed.
static uint32_t nvs_writes = 0, nvs_errors = 0, nvs_at_boot = 0;
struct Preferences {
  const char *path = nullptr;
  bool begin(const char *, bool) {
    path = std::getenv("UARC_TEMP_NVS");
    return path != nullptr && *path != '\0';
  }
  size_t getBytes(const char *, void *data, size_t count) {
    if (!path || !*path) return 0;
    FILE *file = std::fopen(path, "rb");
    if (!file) return 0;
    const auto read = std::fread(data, 1, count, file);
    std::fclose(file);
    return read;
  }
  size_t putBytes(const char *, const void *data, size_t count) {
    if (frame.flags & STORE_FAIL || !path || !*path) { ++nvs_errors; return 0; }
    FILE *file = std::fopen(path, "wb");
    if (!file) { ++nvs_errors; return 0; }
    const auto written = std::fwrite(data, 1, count, file);
    const bool ok = std::fclose(file) == 0 && written == count;
    if (ok) ++nvs_writes;
    else ++nvs_errors;
    return ok ? count : 0;
  }
};
#else
#include_next <Preferences.h>
#endif
