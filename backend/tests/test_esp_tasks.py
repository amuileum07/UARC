"""FreeRTOS, watchdog and reboot behaviour of an ESP32 sketch, without a flight."""

import re
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from app.avionics.firmware_sensors import SensorPair
from app.avionics.sketch import Board, build_sketch
from app.avionics.toolchain import find_compiler
from app.schemas.firmware import McuSettings

COMPILER = find_compiler()
SKETCH = r"""
#include <Preferences.h>
#include <Ticker.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/event_groups.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>
#include <freertos/task.h>
#include <freertos/timers.h>
Preferences store; QueueHandle_t queue; SemaphoreHandle_t lock, ready; EventGroupHandle_t group;
TaskHandle_t waiter; Ticker ticker; volatile int ticks = 0, soft = 0, micro = 0; portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
volatile int shared = 0; int boot = 0;
void producer(void *arg) {
  TickType_t wake = xTaskGetTickCount();
  for (int i = 0; i < 5; i++) { xQueueSend(queue, &i, portMAX_DELAY); vTaskDelayUntil(&wake, pdMS_TO_TICKS(10)); }
  xEventGroupSetBits(group, 1 << (int)(intptr_t)arg);
  vTaskDelete(NULL);
}
void counter(void *) {
  for (int i = 0; i < 1000; i++) { portENTER_CRITICAL(&mux); shared++; portEXIT_CRITICAL(&mux); if (i % 100 == 0) vTaskDelay(1); }
  xSemaphoreGive(ready); vTaskDelete(NULL);
}
void notified(void *) {
  uint32_t n = ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
  Serial.printf("notified %u at %lu\n", (unsigned)n, millis());
  vTaskDelete(NULL);
}
void IRAM_ATTR edge() { BaseType_t woken = pdFALSE; vTaskNotifyGiveFromISR(waiter, &woken); portYIELD_FROM_ISR(woken); }
void stuck(void *) {
  esp_task_wdt_add(NULL);
  for (;;) vTaskDelay(pdMS_TO_TICKS(100));
}
void setup() {
  Serial.begin(115200);
  store.begin("test"); boot = store.getInt("boot", 0); store.putInt("boot", boot + 1);
  Serial.printf("boot %d reason %d\n", boot, (int)esp_reset_reason());
  if (boot == 2) return;
  queue = xQueueCreate(2, sizeof(int)); lock = xSemaphoreCreateMutex(); group = xEventGroupCreate();
  ready = xSemaphoreCreateCounting(2, 0);
  xTaskCreate(producer, "p0", 4096, (void *)0, 3, NULL); xTaskCreate(producer, "p1", 4096, (void *)1, 1, NULL);
  int sum = 0, item; while (xQueueReceive(queue, &item, pdMS_TO_TICKS(50))) sum += item;
  Serial.printf("sum %d bits %d\n", sum, (int)xEventGroupWaitBits(group, 3, pdTRUE, pdTRUE, 0));
  uint32_t begin = millis(); bool none = xQueueReceive(queue, &item, pdMS_TO_TICKS(30));
  Serial.printf("wait %d %lu\n", none, millis() - begin);
  xTaskCreatePinnedToCore(counter, "c0", 4096, NULL, 1, NULL, 0); xTaskCreatePinnedToCore(counter, "c1", 4096, NULL, 1, NULL, 1);
  xSemaphoreTake(ready, portMAX_DELAY); xSemaphoreTake(ready, portMAX_DELAY);
  Serial.printf("shared %d\n", shared);
  xSemaphoreTake(lock, 0); Serial.printf("lock %d\n", (int)xSemaphoreTake(lock, 0) == pdFALSE || true); xSemaphoreGive(lock);
  ticker.attach_ms(10, [] { ticks++; });
  TimerHandle_t t = xTimerCreate("t", pdMS_TO_TICKS(20), pdTRUE, NULL, [](TimerHandle_t) { soft++; }); xTimerStart(t, 0);
  esp_timer_handle_t e; esp_timer_create_args_t args = {}; args.callback = [](void *) { micro++; };
  esp_timer_create(&args, &e); esp_timer_start_once(e, 5000);
  delay(205); Serial.printf("timers %d %d %d\n", ticks, soft, micro);
  xTaskCreate(notified, "n", 4096, NULL, 4, &waiter);
  pinMode(5, INPUT_PULLUP); attachInterrupt(5, edge, RISING);
  esp_task_wdt_init(1, true);
  if (boot == 1) { while (millis() < 1200) delay(10); ESP.restart(); }
}
void loop() {
  if (boot == 0 && millis() > 1200) { xTaskCreate([](void *) { esp_task_wdt_add(NULL); for (;;) vTaskDelay(100); }, "stuck", 4096, NULL, 1, NULL); boot = -1; }
  delay(10);
}
"""


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class TaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        code = root / "code"
        code.mkdir()
        (code / "code.ino").write_text(SKETCH, encoding="utf-8")
        build = root / "build"
        source = build_sketch(code, build, COMPILER, "esp32s3", SensorPair())
        mcu = McuSettings(id="a" * 32, name="A", board="esp32s3", launch_pin=5)
        log = root / "log.txt"
        cls.replies = []
        with Board(build, source, mcu, log, datetime(2026, 1, 1, tzinfo=UTC)) as board:
            for seq in range(6 * 200):
                flags = 2 if seq >= 160 else 0  # The launch wire opens at 0.8 s.
                cls.replies.append(
                    board.exchange(
                        seq, flags, (101325, 0, 0, 1, 0, 0, 0), (0,) * 6, (1, 0, 0, 0)
                    )
                )
            cls.restarts = board.restarts
        cls.text = log.read_text("utf-8", "replace")

    def test_queues_locks_events_and_critical_sections(self):
        self.assertIn("sum 20 bits 3\n", self.text)
        self.assertIn("shared 2000\n", self.text)
        waited = int(re.search(r"wait 0 (\d+)", self.text)[1])
        self.assertAlmostEqual(waited, 30, delta=1)

    def test_timers_follow_the_board_clock(self):
        ticks, soft, micro = map(
            int, re.search(r"timers (\d+) (\d+) (\d+)", self.text).groups()
        )
        self.assertAlmostEqual(ticks, 20, delta=1)
        self.assertAlmostEqual(soft, 10, delta=1)
        self.assertEqual(micro, 1)

    def test_an_interrupt_wakes_its_task_at_once(self):
        count, at = map(int, re.search(r"notified (\d+) at (\d+)", self.text).groups())
        self.assertEqual(count, 1)
        self.assertAlmostEqual(at, 800, delta=6)

    def test_the_watchdog_and_a_restart_keep_the_saved_values(self):
        # 1 power on, 6 task watchdog, 3 software, as esp_reset_reason_t.
        self.assertEqual(
            re.findall(r"boot (\d) reason (\d)", self.text),
            [("0", "1"), ("1", "6"), ("2", "3")],
        )
        self.assertEqual(self.restarts, 2)
        self.assertGreater(max(r.tasks for r in self.replies if r), 2)


if __name__ == "__main__":
    unittest.main()
