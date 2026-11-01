#include "expansion_sensors.h"

#include "driver/rmt_rx.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#include "dht11_decode.h"

#define WATER_ADC_UNIT ADC_UNIT_1
#define WATER_ADC_CHANNEL ADC_CHANNEL_0
#define SAMPLE_INTERVAL_MS 2000U
#define DIAGNOSTIC_STACK_BYTES 4096U

static const char *TAG = "EXPANSION_SENSORS";
static adc_oneshot_unit_handle_t water_adc;
static adc_cali_handle_t water_cali;
static rmt_channel_handle_t dht_rx;
static QueueHandle_t dht_events;
static rmt_symbol_word_t dht_symbols[64];
static bool started;
static bool dht_ready;
static bool water_ready;
static portMUX_TYPE status_lock = portMUX_INITIALIZER_UNLOCKED;
static expansion_sensor_status_t latest = {
    .water_millivolts = -1,
    .water_error = ESP_ERR_INVALID_STATE,
    .dht_error = ESP_ERR_INVALID_STATE,
};

_Static_assert(EXPANSION_WATER_GPIO == GPIO_NUM_1,
               "ESP32-S3 ADC1 channel0 must use GPIO1");
_Static_assert(EXPANSION_DHT11_GPIO != EXPANSION_WATER_GPIO,
               "DHT11 digital data and water ADC must use separate pins");

void expansion_sensors_get_status(expansion_sensor_status_t *status)
{
    if (status == NULL) {
        return;
    }
    portENTER_CRITICAL(&status_lock);
    *status = latest;
    portEXIT_CRITICAL(&status_lock);
}

static bool dht_received(rmt_channel_handle_t channel,
                         const rmt_rx_done_event_data_t *event, void *context)
{
    (void)channel;
    BaseType_t wake = pdFALSE;
    xQueueSendFromISR((QueueHandle_t)context, event, &wake);
    return wake == pdTRUE;
}

static esp_err_t dht_init(void)
{
    dht_events = xQueueCreate(1, sizeof(rmt_rx_done_event_data_t));
    if (dht_events == NULL) {
        return ESP_ERR_NO_MEM;
    }
    const rmt_rx_channel_config_t config = {
        .gpio_num = EXPANSION_DHT11_GPIO,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = 1000000,
        .mem_block_symbols = 64,
    };
    esp_err_t result = rmt_new_rx_channel(&config, &dht_rx);
    if (result != ESP_OK) {
        goto cleanup;
    }
    const rmt_rx_event_callbacks_t callbacks = {.on_recv_done = dht_received};
    result = rmt_rx_register_event_callbacks(dht_rx, &callbacks, dht_events);
    if (result != ESP_OK) {
        goto cleanup;
    }
    // Same open-drain start pulse and RMT receive arrangement as the tested
    // breadboard demo. Pull-ups must remain in the 3.3V signal domain.
    result = gpio_set_level(EXPANSION_DHT11_GPIO, 1);
    if (result != ESP_OK) {
        goto cleanup;
    }
    result = gpio_set_direction(EXPANSION_DHT11_GPIO, GPIO_MODE_INPUT_OUTPUT_OD);
    if (result != ESP_OK) {
        goto cleanup;
    }
    result = gpio_set_pull_mode(EXPANSION_DHT11_GPIO, GPIO_PULLUP_ONLY);
    if (result != ESP_OK) {
        goto cleanup;
    }
    result = rmt_enable(dht_rx);
    if (result == ESP_OK) {
        return ESP_OK;
    }
cleanup:
    if (dht_rx != NULL) {
        rmt_del_channel(dht_rx);
        dht_rx = NULL;
    }
    if (dht_events != NULL) {
        vQueueDelete(dht_events);
        dht_events = NULL;
    }
    gpio_set_direction(EXPANSION_DHT11_GPIO, GPIO_MODE_INPUT);
    return result;
}

static esp_err_t water_init(void)
{
    const adc_oneshot_unit_init_cfg_t unit = {
        .unit_id = WATER_ADC_UNIT,
        .ulp_mode = ADC_ULP_MODE_DISABLE,
    };
    esp_err_t result = adc_oneshot_new_unit(&unit, &water_adc);
    if (result != ESP_OK) {
        return result;
    }
    const adc_oneshot_chan_cfg_t channel = {
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_12,
    };
    result = adc_oneshot_config_channel(water_adc, WATER_ADC_CHANNEL, &channel);
    if (result != ESP_OK) {
        adc_oneshot_del_unit(water_adc);
        water_adc = NULL;
        return result;
    }
    const adc_cali_curve_fitting_config_t cali = {
        .unit_id = WATER_ADC_UNIT,
        .chan = WATER_ADC_CHANNEL,
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_12,
    };
    result = adc_cali_create_scheme_curve_fitting(&cali, &water_cali);
    if (result != ESP_OK) {
        water_cali = NULL;
        ESP_LOGW(TAG, "ADC calibration unavailable: %s; reporting raw counts",
                 esp_err_to_name(result));
    }
    return ESP_OK;
}

static esp_err_t read_water(expansion_sensor_status_t *status)
{
    int sum = 0;
    int lowest = 4095;
    int highest = 0;
    for (unsigned i = 0; i < 32; ++i) {
        int raw;
        const esp_err_t result = adc_oneshot_read(water_adc, WATER_ADC_CHANNEL, &raw);
        if (result != ESP_OK) {
            return result;
        }
        sum += raw;
        if (raw < lowest) lowest = raw;
        if (raw > highest) highest = raw;
    }
    const int average = (sum + 16) / 32;
    status->water_raw_mean = average;
    status->water_raw_min = lowest;
    status->water_raw_max = highest;
    status->water_near_full_scale = highest >= 4090;
    int mv;
    if (water_cali != NULL &&
        adc_cali_raw_to_voltage(water_cali, average, &mv) == ESP_OK) {
        status->water_millivolts = mv;
        status->water_calibrated = true;
    }
    // ADC success is not proof a sensor is connected. An open/floating input
    // also has a value; no water level percentage or actuation is inferred.
    return ESP_OK;
}

static esp_err_t recover_dht_receiver(void)
{
    esp_err_t result = rmt_disable(dht_rx);
    if (result != ESP_OK) {
        return result;
    }
    xQueueReset(dht_events);
    return rmt_enable(dht_rx);
}

static esp_err_t read_dht(expansion_sensor_status_t *status)
{
    if (gpio_get_level(EXPANSION_DHT11_GPIO) == 0) {
        ESP_LOGW(TAG, "DHT11 DAT stuck LOW; check wiring and pull-up");
        return ESP_ERR_INVALID_STATE;
    }
    xQueueReset(dht_events);
    esp_err_t result = gpio_set_level(EXPANSION_DHT11_GPIO, 0);
    if (result != ESP_OK) {
        return result;
    }
    // A delay can lose almost one tick relative to wall time. Add a tick so
    // the LOW pulse is at least 20 ms even at the configured 100 Hz tick rate.
    // This task sleeps; the main HC/ToF task can continue running.
    vTaskDelay(pdMS_TO_TICKS(20) + 1);
    const rmt_receive_config_t config = {
        .signal_range_min_ns = 1000,
        .signal_range_max_ns = 500000,
    };
    result = rmt_receive(dht_rx, dht_symbols, sizeof(dht_symbols), &config);
    const esp_err_t release_result = gpio_set_level(EXPANSION_DHT11_GPIO, 1);
    if (result != ESP_OK || release_result != ESP_OK) {
        if (result == ESP_OK && recover_dht_receiver() != ESP_OK) {
            dht_ready = false;
        }
        return result != ESP_OK ? result : release_result;
    }
    rmt_rx_done_event_data_t event;
    if (xQueueReceive(dht_events, &event, pdMS_TO_TICKS(100)) != pdPASS) {
        if (recover_dht_receiver() != ESP_OK) {
            dht_ready = false;
        }
        return ESP_ERR_TIMEOUT;
    }
    dht11_pulse_t pulses[128];
    size_t count = 0;
    for (size_t i = 0; i < event.num_symbols && i < 64; ++i) {
        const rmt_symbol_word_t symbol = event.received_symbols[i];
        if (symbol.duration0 != 0) {
            pulses[count++] = (dht11_pulse_t){symbol.level0, symbol.duration0};
        }
        if (symbol.duration1 != 0) {
            pulses[count++] = (dht11_pulse_t){symbol.level1, symbol.duration1};
        }
    }
    dht11_reading_t reading;
    const dht11_decode_status_t decoded = dht11_decode(pulses, count, &reading);
    if (decoded != DHT11_DECODE_OK) {
        ESP_LOGW(TAG, "DHT11 frame rejected: %s (%u pulses)",
                 dht11_decode_status_name(decoded), (unsigned)count);
        return decoded == DHT11_CHECKSUM_ERROR ? ESP_ERR_INVALID_CRC :
                                                ESP_ERR_INVALID_RESPONSE;
    }
    status->temperature_tenths_c = reading.temperature_tenths;
    status->humidity_tenths_percent = reading.humidity_tenths;
    return ESP_OK;
}

static void expansion_task(void *context)
{
    (void)context;
    vTaskDelay(pdMS_TO_TICKS(SAMPLE_INTERVAL_MS));
    while (true) {
        expansion_sensor_status_t sample = {
            .water_millivolts = -1,
            .water_error = ESP_ERR_INVALID_STATE,
            .dht_error = ESP_ERR_INVALID_STATE,
        };
        if (water_ready) {
            sample.water_error = read_water(&sample);
            sample.water_valid = sample.water_error == ESP_OK;
        }
        sample.water_sample_time_us = esp_timer_get_time();
        if (dht_ready) {
            sample.dht_error = read_dht(&sample);
            sample.dht_valid = sample.dht_error == ESP_OK;
        }
        sample.dht_sample_time_us = esp_timer_get_time();
        portENTER_CRITICAL(&status_lock);
        latest = sample;
        portEXIT_CRITICAL(&status_lock);
        if (sample.water_valid) {
            if (sample.water_calibrated) {
                ESP_LOGI(TAG, "WATER: raw_mean=%u/4095 range=%u..%u calibrated=%d mV%s",
                         (unsigned)sample.water_raw_mean,
                         (unsigned)sample.water_raw_min, (unsigned)sample.water_raw_max,
                         sample.water_millivolts,
                         sample.water_near_full_scale ? " ADC_NEAR_FULL_SCALE" : "");
            } else {
                ESP_LOGI(TAG, "WATER: raw_mean=%u/4095 range=%u..%u mV=UNAVAILABLE%s",
                         (unsigned)sample.water_raw_mean,
                         (unsigned)sample.water_raw_min, (unsigned)sample.water_raw_max,
                         sample.water_near_full_scale ? " ADC_NEAR_FULL_SCALE" : "");
            }
        } else {
            ESP_LOGW(TAG, "WATER INVALID: %s", esp_err_to_name(sample.water_error));
        }
        if (sample.dht_valid) {
            ESP_LOGI(TAG, "DHT11 VALID: temperature=%u.%u C humidity=%u.%u %%RH",
                     (unsigned)(sample.temperature_tenths_c / 10U),
                     (unsigned)(sample.temperature_tenths_c % 10U),
                     (unsigned)(sample.humidity_tenths_percent / 10U),
                     (unsigned)(sample.humidity_tenths_percent % 10U));
        } else {
            ESP_LOGW(TAG, "DHT11 INVALID: %s", esp_err_to_name(sample.dht_error));
        }
        vTaskDelay(pdMS_TO_TICKS(SAMPLE_INTERVAL_MS));
    }
}

esp_err_t expansion_sensors_start(void)
{
    if (started) {
        return ESP_ERR_INVALID_STATE;
    }
    // The old application configured GPIO1 as servo output. This application
    // never does so, including when ADC initialization later fails.
    esp_err_t result = gpio_reset_pin(EXPANSION_WATER_GPIO);
    if (result != ESP_OK) {
        return result;
    }
    result = gpio_set_direction(EXPANSION_WATER_GPIO, GPIO_MODE_INPUT);
    if (result != ESP_OK) {
        return result;
    }
    result = gpio_set_pull_mode(EXPANSION_WATER_GPIO, GPIO_FLOATING);
    if (result != ESP_OK) {
        return result;
    }
    const esp_err_t water_result = water_init();
    const esp_err_t dht_result = dht_init();
    water_ready = water_result == ESP_OK;
    dht_ready = dht_result == ESP_OK;
    if (!water_ready) {
        ESP_LOGE(TAG, "Water ADC initialization failed: %s", esp_err_to_name(water_result));
    }
    if (!dht_ready) {
        ESP_LOGE(TAG, "DHT11 receiver initialization failed: %s", esp_err_to_name(dht_result));
    }
    if (xTaskCreate(expansion_task, "expansion_diag", DIAGNOSTIC_STACK_BYTES,
                    NULL, 1, NULL) != pdPASS) {
        if (dht_ready) rmt_disable(dht_rx);
        if (dht_rx != NULL) rmt_del_channel(dht_rx);
        if (dht_events != NULL) vQueueDelete(dht_events);
        if (water_cali != NULL) adc_cali_delete_scheme_curve_fitting(water_cali);
        if (water_adc != NULL) adc_oneshot_del_unit(water_adc);
        dht_rx = NULL;
        dht_events = NULL;
        water_cali = NULL;
        water_adc = NULL;
        dht_ready = false;
        water_ready = false;
        return ESP_ERR_NO_MEM;
    }
    started = true;
    ESP_LOGI(TAG, "Diagnostics: DHT11 GPIO42; water GPIO1 ADC1_CH0; no servo PWM");
    ESP_LOGI(TAG, "Existing HC-SR04/ToF/LCD and relay conditions retained; diagnostics do not control loads");
    return ESP_OK;
}
