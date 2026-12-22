#ifndef UARC_ISOLATED_CORE
#include_next <freertos/task.h>
#else
#pragma once
// The bench drives controlStep directly. It never starts background tasks.
void ulTaskNotifyTake(int, TickType_t) {}
void vTaskDelay(TickType_t) {}
void vTaskDelete(TaskHandle_t) {}
void vTaskNotifyGiveFromISR(TaskHandle_t, BaseType_t *) {}
void portYIELD_FROM_ISR() {}
template<class... Args> int xTaskCreatePinnedToCore(Args...) { return 0; }
#endif
