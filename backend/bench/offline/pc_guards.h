#pragma once
#if !defined(UARC_OFFLINE) || defined(ARDUINO) || FLIGHT_PHYSICAL_DEPLOY_OUTPUT
#error "These experiments require the PC-only, output-isolated harness"
#endif

// Included only in the disposable candidate, inside namespace simulated.
// All observations come from the controller's drivers, never simulator truth.
namespace pc {
constexpr uint32_t kRepeatedMs = 200;

template <size_t N> struct RepeatedSample {
  float values[N]{};
  uint32_t changedAt = 0;
  unsigned changes = 0;
  bool ready = false;
  bool stuck = false;

  void observe(const float (&next)[N], bool otherSensorChanged) {
    if (!flightStartedLatched) {
      *this = {};
      return;
    }
    bool changed = false;
    for (size_t i = 0; i < N; ++i) {
      changed |= values[i] != next[i];
      values[i] = next[i];
    }
    if (!ready || changed) {
      if (ready && changes < 2) ++changes;
      changedAt = millis();
      ready = true;
      stuck = false;
    } else {
      // No evidence of a freeze in a static fixture with constant inputs
      // from the start. Repeated successful reads are distinct from I/O loss.
      stuck = (changes >= 2 || otherSensorChanged) && millis() - changedAt >= kRepeatedMs;
    }
  }
};

static RepeatedSample<6> imu;
static RepeatedSample<1> pressure;

// Fit the recent raw barometric heights at their actual conversion times.
// Do not differentiate the slower display filter or count held readings.
struct HeightHistory {
  static constexpr int count = 8;
  uint32_t times[count]{};
  float heights[count]{};
  unsigned used = 0, descending = 0;
  bool climbed = false;

  void gap() { used = descending = 0; }
  void add(uint32_t now, float height) {
    if (!flightStartedLatched) {
      *this = {};
      return;
    }
    if (used && now - times[used - 1] > 40) gap();
    if (used == count) {
      for (int i = 1; i < count; ++i) {
        heights[i - 1] = heights[i];
        times[i - 1] = times[i];
      }
      --used;
    }
    heights[used] = height;
    times[used++] = now;
    if (used < count) return;
    float sx = 0, sy = 0, sxx = 0, sxy = 0;
    for (int i = 0; i < count; ++i) {
      const float x = (times[i] - times[0]) * 0.001f;
      const float y = heights[i] - heights[0];
      sx += x; sy += y; sxx += x*x; sxy += x*y;
    }
    const float denominator = count*sxx - sx*sx;
    const float slope = denominator > 0 ? (count*sxy - sx*sy) / denominator : 0;
    if (slope > 1.0f && height > kGroundHeightDeadbandM) climbed = true;
    if (climbed && slope < -0.35f) {
      if (descending < 2) ++descending;
    } else descending = 0;
  }
  bool fresh() const {
    return used && millis() - times[used - 1] <= 40 &&
           (sensors.sensorStatus & SENSOR_BARO_OK);
  }
  bool confirmed() const { return fresh() && descending == 2; }
  bool timerAllowed(uint32_t overdueMs) const {
    // A short gap in the barometer stream must not cancel a measured ascent.
    // Test-only grace period for the existing no-data fallback. A remaining
    // outage is reported independently of the nominal descent checks.
    constexpr uint32_t kGapGraceMs = 200;
    return !climbed || confirmed() || (!fresh() && overdueMs >= kGapGraceMs);
  }
};
static HeightHistory trend;

// Validate sustained rest after measured descent. The solver's touchdown
// time and truth altitude never enter the controller.
struct LandingMonitor {
  uint32_t since = 0, previous = 0;
  float low = 0, high = 0;
  bool observing = false;

  bool settled() {
    if (!trend.fresh() || !(sensors.sensorStatus & SENSOR_IMU1_OK) ||
        imu.stuck || pressure.stuck || !deployCompletedLatched ||
        !(fabsf(sensors.accelNormG - 1.0f) < 0.12f &&
          fabsf(sensors.gxDps) < 5 && fabsf(sensors.gyDps) < 5 &&
          fabsf(sensors.gzDps) < 5 && fabsf(sensors.velocityMps) < 0.8f)) {
      observing = false;
      return false;
    }
    const auto index = trend.used - 1;
    const auto now = trend.times[index];
    // Use the flight filter's continuous height, before its ground clamp.
    // Individual high-noise pressure samples can span the whole rest band.
    const float h = sensors.baroHeightM;
    if (!(fabsf(h) < 2.5f)) {
      observing = false;
      return false;
    }
    if (!observing || now - previous > 40) {
      since = previous = now;
      low = high = h;
      observing = true;
      return false;
    }
    if (now == previous) return false;
    previous = now;
    low = fminf(low, h);
    high = fmaxf(high, h);
    if (high - low > 0.5f) observing = false;
    return observing && now - since >= 1200;
  }
};
static LandingMonitor landing;

// A separate simulated receiver accepts at most one request per test session.
// Its durable receipt is independent of the mock controller NVS. A process
// restart reuses the fixture directory. A new flight gets a new directory.
enum class Receipt { Empty, Accepted, Unknown };
static std::string receiptPath() {
  const char *base = std::getenv("UARC_TEMP_NVS");
  return base && *base ? std::string(base) + ".accepted" : "";
}
constexpr char kReceipt[] = "UARC simulated command accepted v1";
static Receipt receipt() {
  const auto path = receiptPath();
  if (path.empty()) return Receipt::Unknown;
  FILE *file = std::fopen(path.c_str(), "rb");
  if (!file) return errno == ENOENT ? Receipt::Empty : Receipt::Unknown;
  char stored[sizeof(kReceipt)+1]{};
  const size_t n = std::fread(stored, 1, sizeof(stored), file);
  const bool ok = !std::ferror(file) && n == sizeof(kReceipt) &&
                  std::memcmp(stored, kReceipt, sizeof(kReceipt)) == 0;
  std::fclose(file);
  return ok ? Receipt::Accepted : Receipt::Unknown;
}
static bool acceptOnce() {
  if (receipt() != Receipt::Empty || (frame.flags & RECEIVER_FAIL)) return false;
  FILE *file = std::fopen(receiptPath().c_str(), "wbx");
  if (!file) return false;
  const size_t n = std::fwrite(kReceipt, 1, sizeof(kReceipt), file);
  return std::fclose(file) == 0 && n == sizeof(kReceipt) &&
         receipt() == Receipt::Accepted;
}
}  // namespace pc
