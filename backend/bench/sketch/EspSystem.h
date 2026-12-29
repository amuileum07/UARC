#pragma once
// FreeRTOS and the ESP32 system calls that flight sketches use, on virtual time.
#include "SketchCore.h"

using esp_err_t = int;
constexpr esp_err_t ESP_OK = 0, ESP_FAIL = -1, ESP_ERR_NO_MEM = 0x101, ESP_ERR_INVALID_ARG = 0x102,
                    ESP_ERR_INVALID_STATE = 0x103, ESP_ERR_NOT_FOUND = 0x105,
                    ESP_ERR_TIMEOUT = 0x107;
#define ESP_ERROR_CHECK(x)                                                    \
  do {                                                                        \
    if ((x) != ESP_OK) throw std::runtime_error("ESP_ERROR_CHECK failed: " #x); \
  } while (0)
#define ESP_ERROR_CHECK_WITHOUT_ABORT(x) (x)
inline const char *esp_err_to_name(esp_err_t code) { return code == ESP_OK ? "ESP_OK" : "ESP_FAIL"; }
#define ESP_IDF_VERSION_VAL(a, b, c) (((a) << 16) | ((b) << 8) | (c))
#define ESP_IDF_VERSION_MAJOR 5
#define ESP_IDF_VERSION_MINOR 1
#define ESP_IDF_VERSION_PATCH 4
#define ESP_IDF_VERSION ESP_IDF_VERSION_VAL(5, 1, 4)
#define ESP_ARDUINO_VERSION_VAL(a, b, c) (((a) << 16) | ((b) << 8) | (c))
#define ESP_ARDUINO_VERSION_MAJOR 3
#define ESP_ARDUINO_VERSION_MINOR 0
#define ESP_ARDUINO_VERSION_PATCH 7
#define ESP_ARDUINO_VERSION ESP_ARDUINO_VERSION_VAL(3, 0, 7)
#define ARDUINO_ISR_ATTR
#define CONFIG_BT_ENABLED 1
#define CONFIG_BLUEDROID_ENABLED 1
#define CONFIG_BT_BLE_ENABLED 1
#ifdef CONFIG_IDF_TARGET_ESP32
#define CONFIG_BT_SPP_ENABLED 1
#endif
#define RTC_NOINIT_ATTR
#define ARDUINO_RUNNING_CORE 1
#define CONFIG_ARDUINO_RUNNING_CORE 1
#define ESP_LOGE(tag, ...) Serial.printf(__VA_ARGS__), Serial.println()
#define ESP_LOGW(tag, ...) Serial.printf(__VA_ARGS__), Serial.println()
#define ESP_LOGI(tag, ...) Serial.printf(__VA_ARGS__), Serial.println()
#define ESP_LOGD(tag, ...) ((void)0)
#define ESP_LOGV(tag, ...) ((void)0)
#define log_e(...) Serial.printf(__VA_ARGS__), Serial.println()
#define log_w(...) Serial.printf(__VA_ARGS__), Serial.println()
#define log_i(...) ((void)0)
#define log_d(...) ((void)0)

using BaseType_t = int;
using UBaseType_t = unsigned;
using StackType_t = uint8_t;
using TickType_t = uint32_t;
using TaskFunction_t = void (*)(void *);
using TaskHandle_t = uarc::Task *;
constexpr BaseType_t pdFALSE = 0, pdTRUE = 1, pdFAIL = 0, pdPASS = 1, errQUEUE_FULL = 0,
                     errQUEUE_EMPTY = 0, tskNO_AFFINITY = 0x7fffffff;
constexpr TickType_t portMAX_DELAY = 0xffffffff, portTICK_PERIOD_MS = 1, portTICK_RATE_MS = 1;
constexpr int configMAX_PRIORITIES = 25, configMINIMAL_STACK_SIZE = 768, configTICK_RATE_HZ = 1000,
              tskIDLE_PRIORITY = 0, portNUM_PROCESSORS = 2;
#define pdMS_TO_TICKS(ms) (TickType_t(ms))
#define pdTICKS_TO_MS(ticks) (uint32_t(ticks))
#define configASSERT(x) \
  if (!(x)) throw std::runtime_error("configASSERT failed: " #x)

struct portMUX_TYPE {
  int owner = 0;
};
#define portMUX_INITIALIZER_UNLOCKED \
  {}
inline void portMUX_INITIALIZE(portMUX_TYPE *) {}
// Leaves out the lock: nothing else runs until the section ends.
template <class... Mux> void uarcEnter(Mux...) { ++uarc::critical; }
template <class... Mux> void uarcExit(Mux...) { uarc::critical = max(uarc::critical - 1, 0); }
#define portENTER_CRITICAL(...) uarcEnter(__VA_ARGS__)
#define portEXIT_CRITICAL(...) uarcExit(__VA_ARGS__)
#define portENTER_CRITICAL_ISR(...) uarcEnter(__VA_ARGS__)
#define portEXIT_CRITICAL_ISR(...) uarcExit(__VA_ARGS__)
#define portENTER_CRITICAL_SAFE(...) uarcEnter(__VA_ARGS__)
#define portEXIT_CRITICAL_SAFE(...) uarcExit(__VA_ARGS__)
#define taskENTER_CRITICAL(...) uarcEnter(__VA_ARGS__)
#define taskEXIT_CRITICAL(...) uarcExit(__VA_ARGS__)
#define taskENTER_CRITICAL_ISR(...) uarcEnter(__VA_ARGS__)
#define taskEXIT_CRITICAL_ISR(...) uarcExit(__VA_ARGS__)
#define portYIELD_FROM_ISR(...) ((void)0)
#define portEND_SWITCHING_ISR(...) ((void)0)
#define taskYIELD() yield()
#define portYIELD() yield()
inline void vTaskSuspendAll() { ++uarc::critical; }
inline BaseType_t xTaskResumeAll() {
  uarcExit();
  return pdTRUE;
}

// Tasks
inline BaseType_t xTaskCreate(TaskFunction_t code, const char *name, uint32_t, void *arg,
                              UBaseType_t priority, TaskHandle_t *handle = nullptr) {
  uarc::Task *task = uarc::startTask(name ? name : "task", int(priority), [code, arg] { code(arg); });
  if (handle) *handle = task;
  uarc::spend(2);
  return pdPASS;
}
inline BaseType_t xTaskCreatePinnedToCore(TaskFunction_t code, const char *name, uint32_t stack,
                                          void *arg, UBaseType_t priority, TaskHandle_t *handle,
                                          BaseType_t) {
  return xTaskCreate(code, name, stack, arg, priority, handle);
}
inline TaskHandle_t xTaskGetCurrentTaskHandle() { return uarc::current; }
inline void vTaskDelete(TaskHandle_t task) {
  if (task && task != uarc::current) {
    task->done = true;
    return;
  }
  throw uarc::TaskEnd{};
}
inline void vTaskSuspend(TaskHandle_t task) {
  if (!task) task = uarc::current;
  task->suspended = true;
  if (task == uarc::current) uarc::spend(1);
}
inline void vTaskResume(TaskHandle_t task) {
  if (task) task->suspended = false;
}
inline BaseType_t xTaskResumeFromISR(TaskHandle_t task) {
  vTaskResume(task);
  return pdTRUE;
}
inline void vTaskDelay(TickType_t n) { uarc::spend(n ? min(n, TickType_t(4000000)) * 1000 : 1); }
inline TickType_t xTaskGetTickCount() { return millis(); }
inline TickType_t xTaskGetTickCountFromISR() { return millis(); }
inline BaseType_t xTaskDelayUntil(TickType_t *last, TickType_t period) {
  *last += period;
  const int64_t left = int64_t(*last) * 1000 - uarc::nowUs;
  uarc::spend(left > 0 ? uint32_t(left) : 1);
  return left > 0;
}
inline void vTaskDelayUntil(TickType_t *last, TickType_t period) { xTaskDelayUntil(last, period); }
inline UBaseType_t uxTaskPriorityGet(TaskHandle_t task) {
  return UBaseType_t((task ? task : uarc::current)->priority);
}
inline void vTaskPrioritySet(TaskHandle_t task, UBaseType_t priority) {
  (task ? task : uarc::current)->priority = int(priority);
}
inline const char *pcTaskGetName(TaskHandle_t task) {
  return (task ? task : uarc::current)->name.c_str();
}
// A fixed stand-in. The PC cannot measure the stack of the board.
inline UBaseType_t uxTaskGetStackHighWaterMark(TaskHandle_t) { return 2048; }
inline UBaseType_t uxTaskGetNumberOfTasks() { return uarc::taskCount(); }
inline BaseType_t xPortGetCoreID() { return 1; }
inline BaseType_t xPortInIsrContext() { return uarc::inInterrupt; }
enum eTaskState { eRunning, eReady, eBlocked, eSuspended, eDeleted, eInvalid };
inline eTaskState eTaskGetState(TaskHandle_t task) {
  return task->done                        ? eDeleted
         : task->suspended                 ? eSuspended
         : task == uarc::current           ? eRunning
         : task->wake > uint64_t(uarc::nowUs) ? eBlocked
                                           : eReady;
}

// Notifications
enum eNotifyAction { eNoAction, eSetBits, eIncrement, eSetValueWithOverwrite, eSetValueWithoutOverwrite };
inline BaseType_t xTaskNotify(TaskHandle_t task, uint32_t value, eNotifyAction action) {
  if (!task) return pdFAIL;
  if (action == eSetValueWithoutOverwrite && task->noticed) return pdFAIL;
  if (action == eSetBits) task->notice |= value;
  if (action == eIncrement) ++task->notice;
  if (action == eSetValueWithOverwrite || action == eSetValueWithoutOverwrite) task->notice = value;
  task->noticed = true;
  uarc::signal(&task->notice);
  if (!uarc::inInterrupt) uarc::spend(2);
  return pdPASS;
}
inline BaseType_t xTaskNotifyGive(TaskHandle_t task) { return xTaskNotify(task, 0, eIncrement); }
inline BaseType_t xTaskNotifyFromISR(TaskHandle_t task, uint32_t value, eNotifyAction action,
                                     BaseType_t *woken) {
  if (woken) *woken = pdTRUE;
  return xTaskNotify(task, value, action);
}
inline void vTaskNotifyGiveFromISR(TaskHandle_t task, BaseType_t *woken) {
  xTaskNotifyFromISR(task, 0, eIncrement, woken);
}
inline uint32_t ulTaskNotifyTake(BaseType_t clear, TickType_t wait) {
  uarc::Task *self = uarc::current;
  uarc::spend(1);
  uarc::waitFor(&self->notice, wait, [self] { return self->notice != 0; });
  const uint32_t value = self->notice;
  if (value) self->notice = clear ? 0 : value - 1;
  self->noticed = false;
  return value;
}
inline BaseType_t xTaskNotifyWait(uint32_t before, uint32_t after, uint32_t *value, TickType_t wait) {
  uarc::Task *self = uarc::current;
  uarc::spend(1);
  if (!self->noticed) self->notice &= ~before;
  const bool got = uarc::waitFor(&self->notice, wait, [self] { return self->noticed; });
  if (value) *value = self->notice;
  if (got) self->notice &= ~after;
  self->noticed = false;
  return got;
}
inline BaseType_t xTaskNotifyStateClear(TaskHandle_t task) {
  uarc::Task *t = task ? task : uarc::current;
  const bool had = t->noticed;
  t->noticed = false;
  return had;
}

// Queues. A semaphore is a queue whose items hold no data.
struct QueueDefinition {
  size_t length, size;
  std::deque<std::vector<uint8_t>> items;
  uarc::Task *owner = nullptr;
  int depth = 0;
  bool mutex = false;
};
using QueueHandle_t = QueueDefinition *;
using xQueueHandle = QueueHandle_t;
using SemaphoreHandle_t = QueueHandle_t;
using xSemaphoreHandle = SemaphoreHandle_t;
inline QueueHandle_t xQueueCreate(UBaseType_t length, UBaseType_t size) {
  return new QueueDefinition{length, size};
}
inline void vQueueDelete(QueueHandle_t q) { delete q; }
inline BaseType_t uarcPut(QueueHandle_t q, const void *item, TickType_t wait, bool front) {
  if (!uarc::inInterrupt) uarc::spend(2);
  if (!uarc::waitFor(q, wait, [q] { return q->items.size() < q->length; })) return errQUEUE_FULL;
  auto p = static_cast<const uint8_t *>(item);
  std::vector<uint8_t> data(p, p + (p ? q->size : 0));
  if (front)
    q->items.push_front(data);
  else
    q->items.push_back(data);
  uarc::signal(q);
  return pdTRUE;
}
inline BaseType_t uarcGet(QueueHandle_t q, void *item, TickType_t wait, bool keep) {
  if (!uarc::inInterrupt) uarc::spend(2);
  if (!uarc::waitFor(q, wait, [q] { return !q->items.empty(); })) return errQUEUE_EMPTY;
  if (item && q->size) std::memcpy(item, q->items.front().data(), q->size);
  if (!keep) q->items.pop_front();
  uarc::signal(q);
  return pdTRUE;
}
inline BaseType_t xQueueSend(QueueHandle_t q, const void *v, TickType_t w) { return uarcPut(q, v, w, false); }
inline BaseType_t xQueueSendToBack(QueueHandle_t q, const void *v, TickType_t w) { return uarcPut(q, v, w, false); }
inline BaseType_t xQueueSendToFront(QueueHandle_t q, const void *v, TickType_t w) { return uarcPut(q, v, w, true); }
inline BaseType_t xQueueReceive(QueueHandle_t q, void *v, TickType_t w) { return uarcGet(q, v, w, false); }
inline BaseType_t xQueuePeek(QueueHandle_t q, void *v, TickType_t w) { return uarcGet(q, v, w, true); }
inline BaseType_t xQueueOverwrite(QueueHandle_t q, const void *v) {
  q->items.clear();
  return uarcPut(q, v, 0, false);
}
inline BaseType_t xQueueSendFromISR(QueueHandle_t q, const void *v, BaseType_t *woken) {
  if (woken) *woken = pdTRUE;
  return uarcPut(q, v, 0, false);
}
inline BaseType_t xQueueSendToBackFromISR(QueueHandle_t q, const void *v, BaseType_t *woken) {
  return xQueueSendFromISR(q, v, woken);
}
inline BaseType_t xQueueOverwriteFromISR(QueueHandle_t q, const void *v, BaseType_t *woken) {
  q->items.clear();
  return xQueueSendFromISR(q, v, woken);
}
inline BaseType_t xQueueReceiveFromISR(QueueHandle_t q, void *v, BaseType_t *woken) {
  if (woken) *woken = pdFALSE;
  return uarcGet(q, v, 0, false);
}
inline UBaseType_t uxQueueMessagesWaiting(QueueHandle_t q) { return UBaseType_t(q->items.size()); }
inline UBaseType_t uxQueueMessagesWaitingFromISR(QueueHandle_t q) { return uxQueueMessagesWaiting(q); }
inline UBaseType_t uxQueueSpacesAvailable(QueueHandle_t q) { return UBaseType_t(q->length - q->items.size()); }
inline BaseType_t xQueueReset(QueueHandle_t q) {
  q->items.clear();
  uarc::signal(q);
  return pdPASS;
}

inline SemaphoreHandle_t xSemaphoreCreateCounting(UBaseType_t most, UBaseType_t start) {
  auto q = new QueueDefinition{most, 0};
  q->items.resize(start);
  return q;
}
inline SemaphoreHandle_t xSemaphoreCreateBinary() { return xSemaphoreCreateCounting(1, 0); }
inline SemaphoreHandle_t xSemaphoreCreateMutex() {
  auto q = xSemaphoreCreateCounting(1, 1);
  q->mutex = true;
  return q;
}
inline SemaphoreHandle_t xSemaphoreCreateRecursiveMutex() { return xSemaphoreCreateMutex(); }
#define vSemaphoreCreateBinary(s) ((s) = xSemaphoreCreateCounting(1, 1))
inline void vSemaphoreDelete(SemaphoreHandle_t s) { delete s; }
inline BaseType_t xSemaphoreTake(SemaphoreHandle_t s, TickType_t wait) {
  if (!uarcGet(s, nullptr, wait, false)) return pdFALSE;
  s->owner = uarc::current;
  s->depth = 1;
  return pdTRUE;
}
inline BaseType_t xSemaphoreGive(SemaphoreHandle_t s) {
  if (s->mutex && s->owner != uarc::current) return pdFALSE;
  s->owner = nullptr;
  return uarcPut(s, nullptr, 0, false);
}
inline BaseType_t xSemaphoreTakeRecursive(SemaphoreHandle_t s, TickType_t wait) {
  if (s->owner == uarc::current) {
    ++s->depth;
    return pdTRUE;
  }
  return xSemaphoreTake(s, wait);
}
inline BaseType_t xSemaphoreGiveRecursive(SemaphoreHandle_t s) {
  if (s->owner != uarc::current) return pdFALSE;
  return --s->depth ? pdTRUE : xSemaphoreGive(s);
}
inline BaseType_t xSemaphoreGiveFromISR(SemaphoreHandle_t s, BaseType_t *woken) {
  if (woken) *woken = pdTRUE;
  return uarcPut(s, nullptr, 0, false);
}
inline BaseType_t xSemaphoreTakeFromISR(SemaphoreHandle_t s, BaseType_t *woken) {
  return xQueueReceiveFromISR(s, nullptr, woken);
}
inline TaskHandle_t xSemaphoreGetMutexHolder(SemaphoreHandle_t s) { return s->owner; }
inline UBaseType_t uxSemaphoreGetCount(SemaphoreHandle_t s) { return uxQueueMessagesWaiting(s); }

// Event groups
using EventBits_t = uint32_t;
struct EventGroupDef_t {
  EventBits_t bits = 0;
};
using EventGroupHandle_t = EventGroupDef_t *;
#ifndef BIT0
#define BIT0 0x1
#define BIT1 0x2
#define BIT2 0x4
#define BIT3 0x8
#define BIT4 0x10
#define BIT5 0x20
#define BIT6 0x40
#define BIT7 0x80
#define BIT(n) (1UL << (n))
#endif
inline EventGroupHandle_t xEventGroupCreate() { return new EventGroupDef_t; }
inline void vEventGroupDelete(EventGroupHandle_t g) { delete g; }
inline EventBits_t xEventGroupSetBits(EventGroupHandle_t g, EventBits_t bits) {
  g->bits |= bits;
  const EventBits_t now = g->bits;
  uarc::signal(g);
  if (!uarc::inInterrupt) uarc::spend(2);
  return now;
}
inline BaseType_t xEventGroupSetBitsFromISR(EventGroupHandle_t g, EventBits_t bits, BaseType_t *woken) {
  if (woken) *woken = pdTRUE;
  xEventGroupSetBits(g, bits);
  return pdPASS;
}
inline EventBits_t xEventGroupClearBits(EventGroupHandle_t g, EventBits_t bits) {
  const EventBits_t before = g->bits;
  g->bits &= ~bits;
  return before;
}
inline EventBits_t xEventGroupGetBits(EventGroupHandle_t g) { return g->bits; }
inline EventBits_t xEventGroupWaitBits(EventGroupHandle_t g, EventBits_t bits, BaseType_t clear,
                                       BaseType_t all, TickType_t wait) {
  uarc::spend(1);
  const bool got = uarc::waitFor(g, wait, [=] { return all ? (g->bits & bits) == bits : (g->bits & bits) != 0; });
  const EventBits_t value = g->bits;
  if (got && clear) g->bits &= ~bits;
  return value;
}

// Software timers of FreeRTOS, esp_timer, the hardware timers and Ticker.
namespace uarc {
struct Alarm {
  Timer timer;
  std::function<void()> call;
  uint64_t period = 0;
  bool repeat = false;
  bool active() const { return std::find(timers.begin(), timers.end(), &timer) != timers.end(); }
  void stop() {
    if (active()) timers.erase(std::find(timers.begin(), timers.end(), &timer));
  }
  void start(uint64_t us, bool again) {
    stop();
    period = max(us, uint64_t(1));
    repeat = again;
    timer = {call, again ? uint32_t(period) : 0, uint32_t(nowUs + period)};
    timers.push_back(&timer);
  }
};
} // namespace uarc
struct tmrTimerControl : uarc::Alarm {
  void *id = nullptr;
  std::string name;
};
using TimerHandle_t = tmrTimerControl *;
using TimerCallbackFunction_t = void (*)(TimerHandle_t);
inline TimerHandle_t xTimerCreate(const char *name, TickType_t period, BaseType_t again, void *id,
                                  TimerCallbackFunction_t call) {
  auto t = new tmrTimerControl;
  t->call = [t, call] { call(t); };
  t->id = id;
  t->name = name ? name : "";
  t->period = uint64_t(period) * 1000;
  t->repeat = again;
  return t;
}
inline BaseType_t xTimerStart(TimerHandle_t t, TickType_t) {
  t->start(t->period, t->repeat);
  return pdPASS;
}
inline BaseType_t xTimerReset(TimerHandle_t t, TickType_t wait) { return xTimerStart(t, wait); }
inline BaseType_t xTimerStop(TimerHandle_t t, TickType_t) {
  t->stop();
  return pdPASS;
}
inline BaseType_t xTimerDelete(TimerHandle_t t, TickType_t wait) { return xTimerStop(t, wait); }
inline BaseType_t xTimerChangePeriod(TimerHandle_t t, TickType_t period, TickType_t) {
  t->start(uint64_t(period) * 1000, t->repeat);
  return pdPASS;
}
inline BaseType_t xTimerIsTimerActive(TimerHandle_t t) { return t->active(); }
inline void *pvTimerGetTimerID(TimerHandle_t t) { return t->id; }

inline int64_t esp_timer_get_time() { return micros(); }
using esp_timer_cb_t = void (*)(void *);
enum esp_timer_dispatch_t { ESP_TIMER_TASK, ESP_TIMER_ISR };
struct esp_timer_create_args_t {
  esp_timer_cb_t callback;
  void *arg;
  esp_timer_dispatch_t dispatch_method;
  const char *name;
  bool skip_unhandled_events;
};
using esp_timer_handle_t = uarc::Alarm *;
inline esp_err_t esp_timer_init() { return ESP_OK; }
inline esp_err_t esp_timer_create(const esp_timer_create_args_t *args, esp_timer_handle_t *out) {
  *out = new uarc::Alarm;
  const auto call = args->callback;
  void *arg = args->arg;
  (*out)->call = [call, arg] { call(arg); };
  return ESP_OK;
}
inline esp_err_t uarcStart(esp_timer_handle_t t, uint64_t us, bool again) {
  if (t->active()) return ESP_ERR_INVALID_STATE;
  t->start(us, again);
  return ESP_OK;
}
inline esp_err_t esp_timer_start_periodic(esp_timer_handle_t t, uint64_t us) { return uarcStart(t, us, true); }
inline esp_err_t esp_timer_start_once(esp_timer_handle_t t, uint64_t us) { return uarcStart(t, us, false); }
inline esp_err_t esp_timer_stop(esp_timer_handle_t t) {
  if (!t->active()) return ESP_ERR_INVALID_STATE;
  t->stop();
  return ESP_OK;
}
inline esp_err_t esp_timer_delete(esp_timer_handle_t t) {
  t->stop();
  return ESP_OK;
}
inline bool esp_timer_is_active(esp_timer_handle_t t) { return t->active(); }

// Both the 2.x and the 3.x forms of the Arduino core.
struct hw_timer_t : uarc::Alarm {
  double tick = 1; // Microseconds
  uint64_t alarm = 0;
  bool again = true;
};
inline hw_timer_t *timerBegin(uint32_t hz) {
  auto t = new hw_timer_t;
  t->tick = 1e6 / max(hz, uint32_t(1));
  return t;
}
inline hw_timer_t *timerBegin(uint8_t, uint16_t divider, bool) {
  auto t = new hw_timer_t;
  t->tick = divider / 80.0;
  return t;
}
inline void timerAttachInterrupt(hw_timer_t *t, void (*call)()) { t->call = call; }
inline void timerAttachInterrupt(hw_timer_t *t, void (*call)(), bool) { t->call = call; }
inline void timerAlarm(hw_timer_t *t, uint64_t ticks, bool again, uint64_t = 0) {
  t->start(uint64_t(ticks * t->tick), again);
}
inline void timerAlarmWrite(hw_timer_t *t, uint64_t ticks, bool again) {
  t->alarm = ticks;
  t->again = again;
}
inline void timerAlarmEnable(hw_timer_t *t) { timerAlarm(t, t->alarm, t->again); }
inline void timerAlarmDisable(hw_timer_t *t) { t->stop(); }
inline void timerStop(hw_timer_t *t) { t->stop(); }
inline void timerStart(hw_timer_t *t) { t->start(t->period, t->repeat); }
inline void timerEnd(hw_timer_t *t) { t->stop(); }

// Task watchdog. A timeout with the panic setting restarts the board.
struct esp_task_wdt_config_t {
  uint32_t timeout_ms;
  uint32_t idle_core_mask;
  bool trigger_panic;
};
using esp_task_wdt_user_handle_t = int *;
namespace uarc {
struct Watchdog {
  Alarm alarm;
  std::map<Task *, uint32_t> fed;
  uint32_t limit = 5000000;
  bool panic = false, reported = false;
  void set(uint32_t ms, bool stop) {
    limit = max(ms, uint32_t(1)) * 1000;
    panic = stop;
    alarm.call = [this] { check(); };
    alarm.start(max(limit / 8, uint32_t(1000)), true);
  }
  void check() {
    for (const auto &[task, at] : fed) {
      if (task->done || nowUs - at <= limit) continue;
      if (panic) restart(WATCHDOG);
      reported = true;
    }
  }
};
inline Watchdog watchdog;
} // namespace uarc
inline esp_err_t esp_task_wdt_init(uint32_t seconds, bool panic) {
  uarc::watchdog.set(seconds * 1000, panic);
  return ESP_OK;
}
// Arduino starts the watchdog itself, so a second start fails and only a change works.
inline esp_err_t esp_task_wdt_init(const esp_task_wdt_config_t *) { return ESP_ERR_INVALID_STATE; }
inline esp_err_t esp_task_wdt_reconfigure(const esp_task_wdt_config_t *c) {
  uarc::watchdog.set(c->timeout_ms, c->trigger_panic);
  return ESP_OK;
}
inline esp_err_t esp_task_wdt_deinit() {
  uarc::watchdog.alarm.stop();
  return ESP_OK;
}
inline esp_err_t esp_task_wdt_add(TaskHandle_t task) {
  uarc::watchdog.fed[task ? task : uarc::current] = uarc::nowUs;
  if (!uarc::watchdog.alarm.active()) uarc::watchdog.set(5000, uarc::watchdog.panic);
  return ESP_OK;
}
inline esp_err_t esp_task_wdt_delete(TaskHandle_t task) {
  return uarc::watchdog.fed.erase(task ? task : uarc::current) ? ESP_OK : ESP_ERR_NOT_FOUND;
}
inline esp_err_t esp_task_wdt_reset() {
  auto found = uarc::watchdog.fed.find(uarc::current);
  if (found == uarc::watchdog.fed.end()) return ESP_ERR_NOT_FOUND;
  found->second = uarc::nowUs;
  return ESP_OK;
}
inline esp_err_t esp_task_wdt_status(TaskHandle_t task) {
  return uarc::watchdog.fed.count(task ? task : uarc::current) ? ESP_OK : ESP_ERR_NOT_FOUND;
}
inline void enableLoopWDT() {}
inline void disableLoopWDT() {}

enum esp_reset_reason_t {
  ESP_RST_UNKNOWN, ESP_RST_POWERON, ESP_RST_EXT, ESP_RST_SW, ESP_RST_PANIC, ESP_RST_INT_WDT,
  ESP_RST_TASK_WDT, ESP_RST_WDT, ESP_RST_DEEPSLEEP, ESP_RST_BROWNOUT, ESP_RST_SDIO
};
namespace uarc {
inline esp_reset_reason_t resetReason = ESP_RST_POWERON;
inline uint64_t baseMac = 0x240ac4000001; // First byte highest, as it is written.
inline void macBytes(uint64_t value, uint8_t *out) {
  for (int i = 0; i < 6; ++i) out[i] = uint8_t(value >> (40 - 8 * i));
}
inline uint64_t macNumber(const uint8_t *in) {
  uint64_t value = 0;
  for (int i = 0; i < 6; ++i) value = value << 8 | in[i];
  return value;
}
} // namespace uarc
inline esp_reset_reason_t esp_reset_reason() { return uarc::resetReason; }
[[noreturn]] inline void esp_restart() { uarc::restart(uarc::SOFTWARE); }
inline uint32_t esp_get_free_heap_size() { return 200000; }
inline uint32_t esp_get_minimum_free_heap_size() { return 180000; }
inline uint32_t esp_random() { return uint32_t(random(0, 0x7fffffff)); }
enum esp_mac_type_t { ESP_MAC_WIFI_STA, ESP_MAC_WIFI_SOFTAP, ESP_MAC_BT, ESP_MAC_ETH };
inline esp_err_t esp_efuse_mac_get_default(uint8_t *mac) {
  uarc::macBytes(uarc::baseMac, mac);
  return ESP_OK;
}
inline esp_err_t esp_base_mac_addr_get(uint8_t *mac) { return esp_efuse_mac_get_default(mac); }
inline esp_err_t esp_base_mac_addr_set(const uint8_t *mac) {
  uarc::baseMac = uarc::macNumber(mac);
  return ESP_OK;
}
inline esp_err_t esp_read_mac(uint8_t *mac, esp_mac_type_t type) {
  uarc::macBytes(uarc::baseMac + type, mac);
  return ESP_OK;
}
struct EspClass {
  [[noreturn]] void restart() { esp_restart(); }
  uint32_t getFreeHeap() { return 200000; }
  uint32_t getMinFreeHeap() { return 180000; }
  uint32_t getHeapSize() { return 320000; }
  uint32_t getPsramSize() { return 0; }
  uint32_t getFreePsram() { return 0; }
  uint32_t getCpuFreqMHz() { return 240; }
  uint32_t getFlashChipSize() { return 8 << 20; }
  uint8_t getChipRevision() { return 0; }
  const char *getSdkVersion() { return "v5.1.4"; }
  // The first byte of the address is the lowest one here, as on the chip.
  uint64_t getEfuseMac() {
    uint8_t mac[6];
    uarc::macBytes(uarc::baseMac, mac);
    uint64_t out = 0;
    std::memcpy(&out, mac, 6);
    return out;
  }
};
inline EspClass ESP;
inline uint32_t getCpuFrequencyMhz() { return 240; }
inline bool setCpuFrequencyMhz(uint32_t) { return true; }
inline void disableCore0WDT() {}
inline void disableCore1WDT() {}
inline void enableCore0WDT() {}

// LEDC pulse outputs, by channel in core 2.x and by pin in core 3.x.
namespace uarc {
struct Pulse {
  double hz = 1000;
  int bits = 8, pin = -1;
  double firstUs = -1;
};
inline std::array<Pulse, 16> pulseChannels{};
inline std::map<int, Pulse> pulsePins;
// At servo rates only the pulse width counts, as for the Servo library.
inline void setPulse(Pulse &p, uint32_t duty) {
  if (p.pin < 0) return;
  const double us = 1e6 / p.hz * duty / double(1u << p.bits);
  if (p.hz <= 400 && us >= 400 && us <= 2600) {
    if (p.firstUs < 0) p.firstUs = us;
    setOutput(uint8_t(p.pin), std::fabs(us - p.firstUs) >= 100);
  } else {
    levels[p.pin] = duty > 0;
    modes[p.pin] = OUTPUT;
    checkOutput(uint8_t(p.pin));
  }
}
} // namespace uarc
inline double ledcSetup(uint8_t channel, double hz, uint8_t bits) {
  auto &p = uarc::pulseChannels.at(channel);
  p.hz = hz;
  p.bits = bits;
  return hz;
}
inline void ledcAttachPin(uint8_t pin, uint8_t channel) { uarc::pulseChannels.at(channel).pin = pin; }
inline void ledcDetachPin(uint8_t pin) {
  for (auto &p : uarc::pulseChannels)
    if (p.pin == pin) p.pin = -1;
}
inline bool ledcAttach(uint8_t pin, uint32_t hz, uint8_t bits) {
  uarc::pulsePins[pin] = {double(hz), bits, pin, -1};
  return true;
}
inline bool ledcAttachChannel(uint8_t pin, uint32_t hz, uint8_t bits, int8_t) { return ledcAttach(pin, hz, bits); }
inline bool ledcDetach(uint8_t pin) { return uarc::pulsePins.erase(pin); }
inline bool ledcWrite(uint8_t at, uint32_t duty) {
  const auto found = uarc::pulsePins.find(at);
  if (found != uarc::pulsePins.end())
    uarc::setPulse(found->second, duty);
  else if (at < 16)
    uarc::setPulse(uarc::pulseChannels[at], duty);
  return true;
}

// The plain GPIO driver
using gpio_num_t = int;
enum gpio_mode_t { GPIO_MODE_DISABLE, GPIO_MODE_INPUT, GPIO_MODE_OUTPUT, GPIO_MODE_INPUT_OUTPUT = 3 };
enum gpio_pull_mode_t { GPIO_PULLUP_ONLY, GPIO_PULLDOWN_ONLY, GPIO_PULLUP_PULLDOWN, GPIO_FLOATING };
inline esp_err_t gpio_set_direction(gpio_num_t pin, gpio_mode_t mode) {
  pinMode(uint8_t(pin), mode == GPIO_MODE_INPUT ? INPUT : OUTPUT);
  return ESP_OK;
}
inline esp_err_t gpio_set_level(gpio_num_t pin, uint32_t level) {
  digitalWrite(uint8_t(pin), level != 0);
  return ESP_OK;
}
inline int gpio_get_level(gpio_num_t pin) { return digitalRead(uint8_t(pin)); }
inline esp_err_t gpio_set_pull_mode(gpio_num_t pin, gpio_pull_mode_t pull) {
  if (uarc::modes[pin] != OUTPUT) uarc::modes[pin] = pull == GPIO_PULLUP_ONLY ? INPUT_PULLUP : INPUT;
  return ESP_OK;
}
inline esp_err_t gpio_reset_pin(gpio_num_t) { return ESP_OK; }

// Names that libraries expect of an ESP32. No library here reaches a pin register.
#define I2C_BUFFER_LENGTH 128
#define SPI_LSBFIRST 0
#define SPI_MSBFIRST 1
constexpr uint8_t FSPI = 0, HSPI = 1, VSPI = 2;
namespace uarc {
inline uint32_t pinRegister = 0;
}
#define digitalPinToPort(pin) (0)
#define digitalPinToBitMask(pin) (1UL << ((pin) & 31))
#define portOutputRegister(port) (&uarc::pinRegister)
#define portInputRegister(port) (&uarc::pinRegister)
inline void neopixelWrite(uint8_t, uint8_t, uint8_t, uint8_t) { uarc::spend(30); }
inline void rgbLedWrite(uint8_t, uint8_t, uint8_t, uint8_t) { uarc::spend(30); }
#include "BluetoothRadio.h"
#include "WifiRadio.h"
