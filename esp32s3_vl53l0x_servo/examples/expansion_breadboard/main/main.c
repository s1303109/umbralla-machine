#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

#include "driver/gpio.h"
#include "driver/rmt_rx.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_check.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#include "breadboard_pins.h"
#include "dht11_decode.h"

static const char *TAG = "BREADBOARD_DEMO";
static rmt_channel_handle_t dht_rx;
static QueueHandle_t dht_events;
static rmt_symbol_word_t dht_symbols[64];
static adc_oneshot_unit_handle_t water_adc;
static adc_cali_handle_t water_cali;

static void keep_existing_outputs_off(void)
{
    const uint64_t outputs = (1ULL << EXISTING_K1_GPIO) |
                             (1ULL << EXISTING_K2_GPIO) |
                             (1ULL << EXISTING_HC_TRIG_GPIO);
    ESP_ERROR_CHECK(gpio_set_level(EXISTING_K1_GPIO, 0));
    ESP_ERROR_CHECK(gpio_set_level(EXISTING_K2_GPIO, 0));
    ESP_ERROR_CHECK(gpio_set_level(EXISTING_HC_TRIG_GPIO, 0));
    const gpio_config_t config = {
        .pin_bit_mask = outputs,
        .mode = GPIO_MODE_OUTPUT,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&config));
    ESP_ERROR_CHECK(gpio_set_direction(EXISTING_HC_ECHO_GPIO, GPIO_MODE_INPUT));
    // No servo/LEDC, LCD, ToF, relay scheduling, or load test is started here.
}

static bool dht_received(rmt_channel_handle_t channel,
                         const rmt_rx_done_event_data_t *event, void *context)
{
    (void)channel;
    BaseType_t wake = pdFALSE;
    xQueueSendFromISR((QueueHandle_t)context, event, &wake);
    return wake == pdTRUE;
}

static void dht_init(void)
{
    dht_events = xQueueCreate(1, sizeof(rmt_rx_done_event_data_t));
    ESP_ERROR_CHECK(dht_events ? ESP_OK : ESP_ERR_NO_MEM);
    const rmt_rx_channel_config_t rx_config = {
        .gpio_num = DHT11_DATA_GPIO,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = 1000000,
        .mem_block_symbols = 64,
    };
    ESP_ERROR_CHECK(rmt_new_rx_channel(&rx_config, &dht_rx));
    const rmt_rx_event_callbacks_t callbacks = {.on_recv_done = dht_received};
    ESP_ERROR_CHECK(rmt_rx_register_event_callbacks(dht_rx, &callbacks, dht_events));

    // RMT RX keeps its input route while this GPIO sends only an open-drain
    // LOW start pulse. HIGH means released, never push-pull against the sensor.
    ESP_ERROR_CHECK(gpio_set_level(DHT11_DATA_GPIO, 1));
    ESP_ERROR_CHECK(gpio_set_direction(DHT11_DATA_GPIO, GPIO_MODE_INPUT_OUTPUT_OD));
    ESP_ERROR_CHECK(gpio_set_pull_mode(DHT11_DATA_GPIO, GPIO_PULLUP_ONLY));
    ESP_ERROR_CHECK(rmt_enable(dht_rx));
}

static void read_dht(void)
{
    if (gpio_get_level(DHT11_DATA_GPIO) == 0) {
        ESP_LOGW(TAG, "DHT11 INVALID: DAT stuck LOW before request; check wiring/pull-up");
        return;
    }
    xQueueReset(dht_events);
    ESP_ERROR_CHECK(gpio_set_level(DHT11_DATA_GPIO, 0));
    vTaskDelay(pdMS_TO_TICKS(20)); // DHT11 start LOW >=18 ms
    const rmt_receive_config_t config = {
        .signal_range_min_ns = 1000,
        .signal_range_max_ns = 500000,
    };
    // Start capture while LOW, then release; the parser finds the sensor's
    // 80 us LOW/HIGH response after the short remainder of the start pulse.
    const esp_err_t arm_result =
        rmt_receive(dht_rx, dht_symbols, sizeof(dht_symbols), &config);
    ESP_ERROR_CHECK(gpio_set_level(DHT11_DATA_GPIO, 1));
    if (arm_result != ESP_OK) {
        ESP_LOGE(TAG, "DHT11 INVALID: RMT receive error %s", esp_err_to_name(arm_result));
        return;
    }
    rmt_rx_done_event_data_t event;
    if (xQueueReceive(dht_events, &event, pdMS_TO_TICKS(100)) != pdPASS) {
        ESP_LOGW(TAG, "DHT11 INVALID: receive timeout; check 3.3V power/DAT/pull-up");
        ESP_ERROR_CHECK(rmt_disable(dht_rx));
        xQueueReset(dht_events);
        ESP_ERROR_CHECK(rmt_enable(dht_rx));
        return;
    }
    dht11_pulse_t pulses[128];
    size_t pulse_count = 0;
    for (size_t i = 0; i < event.num_symbols && i < 64; ++i) {
        const rmt_symbol_word_t symbol = event.received_symbols[i];
        if (symbol.duration0 != 0) {
            pulses[pulse_count++] = (dht11_pulse_t){symbol.level0, symbol.duration0};
        }
        if (symbol.duration1 != 0) {
            pulses[pulse_count++] = (dht11_pulse_t){symbol.level1, symbol.duration1};
        }
    }
    dht11_reading_t reading;
    const dht11_decode_status_t result = dht11_decode(pulses, pulse_count, &reading);
    if (result != DHT11_DECODE_OK) {
        ESP_LOGW(TAG, "DHT11 INVALID: %s (%u pulses); no fabricated temperature/humidity",
                 dht11_decode_status_name(result), (unsigned)pulse_count);
        return;
    }
    ESP_LOGI(TAG, "DHT11 VALID: temperature=%u.%u C humidity=%u.%u %%RH",
             reading.temperature_tenths / 10U, reading.temperature_tenths % 10U,
             reading.humidity_tenths / 10U, reading.humidity_tenths % 10U);
}

static void water_init(void)
{
    const adc_oneshot_unit_init_cfg_t unit_config = {
        .unit_id = WATER_ADC_UNIT,
        .ulp_mode = ADC_ULP_MODE_DISABLE,
    };
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit_config, &water_adc));
    const adc_oneshot_chan_cfg_t channel_config = {
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_12,
    };
    ESP_ERROR_CHECK(adc_oneshot_config_channel(water_adc, WATER_ADC_CHANNEL,
                                               &channel_config));
    const adc_cali_curve_fitting_config_t cali_config = {
        .unit_id = WATER_ADC_UNIT,
        .chan = WATER_ADC_CHANNEL,
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_12,
    };
    const esp_err_t result = adc_cali_create_scheme_curve_fitting(&cali_config, &water_cali);
    if (result != ESP_OK) {
        water_cali = NULL;
        ESP_LOGW(TAG, "ADC calibration unavailable (%s); reporting raw counts only",
                 esp_err_to_name(result));
    }
}

static void read_water(void)
{
    int sum = 0;
    int lowest = 4095;
    int highest = 0;
    for (unsigned i = 0; i < 32; ++i) {
        int raw;
        const esp_err_t result = adc_oneshot_read(water_adc, WATER_ADC_CHANNEL, &raw);
        if (result != ESP_OK) {
            ESP_LOGW(TAG, "WATER INVALID: ADC read %s", esp_err_to_name(result));
            return;
        }
        sum += raw;
        if (raw < lowest) lowest = raw;
        if (raw > highest) highest = raw;
    }
    const int average = (sum + 16) / 32;
    int mv;
    if (water_cali && adc_cali_raw_to_voltage(water_cali, average, &mv) == ESP_OK) {
        ESP_LOGI(TAG, "WATER: raw_mean=%d/4095 range=%d..%d calibrated=%d mV%s",
                 average, lowest, highest, mv,
                 highest >= 4090 ? " ADC_NEAR_FULL_SCALE" : "");
    } else {
        ESP_LOGI(TAG, "WATER: raw_mean=%d/4095 range=%d..%d mV=UNAVAILABLE%s",
                 average, lowest, highest,
                 highest >= 4090 ? " ADC_NEAR_FULL_SCALE" : "");
    }
    // These values are neither calibrated liquid height nor a water percentage.
    // An unplugged/floating ADC input also has a number; it is not proof of a
    // connected sensor. Compare dry/partial/full immersion and the DMM voltage.
}

void app_main(void)
{
    keep_existing_outputs_off();
    ESP_LOGI(TAG, "Independent 2-module demo: DHT11 DAT=GPIO42; WATER S=GPIO1/ADC1_CH0");
    ESP_LOGI(TAG, "Both modules powered from 3.3V, common GND; never connect a 5V signal");
    ESP_LOGW(TAG, "GPIO1 has NO servo PWM in THIS demo; disconnect WATER before restoring old firmware");
    ESP_LOGI(TAG, "GPIO2/7 held LOW; LCD/ToF/ultrasonic/loads not tested; no relay actuation");
    water_init();
    dht_init();
    vTaskDelay(pdMS_TO_TICKS(2000)); // sensor power-up settling
    while (true) {
        read_water();
        read_dht();
        vTaskDelay(pdMS_TO_TICKS(2000)); // DHT11 requests separated by >2 seconds
    }
}
