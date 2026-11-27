#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "driver/gpio.h"
#include "esp_err.h"

#define EXPANSION_WATER_GPIO GPIO_NUM_1
#define EXPANSION_DHT11_GPIO GPIO_NUM_42

typedef struct {
    bool water_valid;
    bool water_calibrated;
    bool water_near_full_scale;
    uint16_t water_raw_mean;
    uint16_t water_raw_min;
    uint16_t water_raw_max;
    int water_millivolts; // -1 when unavailable; never liquid height/percentage
    esp_err_t water_error;
    int64_t water_sample_time_us;
    bool dht_valid;
    uint16_t temperature_tenths_c;
    uint16_t humidity_tenths_percent;
    esp_err_t dht_error;
    int64_t dht_sample_time_us;
} expansion_sensor_status_t;

// GPIO1 is ADC input only. Sampling runs in a separate approximately 2-second
// task and does not participate in existing relay/HC-SR04/ToF control.
esp_err_t expansion_sensors_start(void);

// Coherent copy for future UI/diagnostics; caller must inspect valid flags and
// sample times. This interface never substitutes a previous value after error.
void expansion_sensors_get_status(expansion_sensor_status_t *status);
