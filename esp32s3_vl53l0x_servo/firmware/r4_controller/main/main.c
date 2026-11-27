#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include <string.h>

#include "driver/gpio.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "expansion_sensors.h"
#if R4_THREE_TOF_MOTOR_TEST
#include "../../../main/lcd_display.h"
#else
#include "lcd_display.h"
#endif
#include "r4_control_policy.h"
#include "r4_tof_bank.h"
#include "vl53l0x_def.h"

#if R4_TEST_WITH_BLOWER
static const char *TAG = "R4_K1_K2_TEST";
#define OUTPUT_LOG_LABEL "K1_K2_command"
#elif R4_THREE_TOF_MOTOR_TEST
static const char *TAG = "R4_MOTOR_TEST";
#define OUTPUT_LOG_LABEL "K2_command"
#else
static const char *TAG = "R4_FOUR_TOF";
#define OUTPUT_LOG_LABEL "relays"
#endif
#if R4_THREE_TOF_MOTOR_TEST && !R4_TEST_WITH_BLOWER
#define CONTROL_BLOWER false
#else
#define CONTROL_BLOWER true
#endif
#define RELAY_BLOWER_GPIO GPIO_NUM_7
#define RELAY_MOTOR_GPIO GPIO_NUM_2
#define SUPERVISOR_INTERVAL_MS 10U
#define SENSOR_POLL_INTERVAL_MS 20U
#define INIT_RETRY_INTERVAL_MS 3000U
#define UI_INTERVAL_MS 100U

// Pin conflict check includes every application GPIO; all seven ToF pins are
// listed once. GPIO5/6 are XSHUT only, never ultrasonic TRIG/ECHO.
#define LCD_GPIO_MASK ((1ULL << 4) | (0x3FULL << 13) | (1ULL << 21) | \
                       (0xFULL << 38) | (1ULL << 47))
#define TOF_GPIO_MASK ((1ULL << 5) | (1ULL << 6) | (1ULL << 8) | (1ULL << 9) | \
                       (1ULL << 10) | (1ULL << 11) | (1ULL << 12))
#define RELAY_GPIO_MASK ((1ULL << RELAY_BLOWER_GPIO) | (1ULL << RELAY_MOTOR_GPIO))
#define EXPANSION_GPIO_MASK ((1ULL << EXPANSION_WATER_GPIO) | (1ULL << EXPANSION_DHT11_GPIO))
_Static_assert((LCD_GPIO_MASK & TOF_GPIO_MASK) == 0 &&
               ((LCD_GPIO_MASK | TOF_GPIO_MASK) & RELAY_GPIO_MASK) == 0 &&
               ((LCD_GPIO_MASK | TOF_GPIO_MASK | RELAY_GPIO_MASK) & EXPANSION_GPIO_MASK) == 0,
               "R4 application GPIO groups must not overlap");
_Static_assert(__builtin_popcountll(LCD_GPIO_MASK | TOF_GPIO_MASK | RELAY_GPIO_MASK |
                                    EXPANSION_GPIO_MASK) == 24,
               "R4 application must use exactly 24 unique GPIOs");

static portMUX_TYPE snapshot_lock = portMUX_INITIALIZER_UNLOCKED;
static r4_control_snapshot_t shared_snapshot;
static r4_control_state_t shared_policy;
static int64_t latest_sample_us[R4_SENSOR_COUNT];
static int64_t counted_sample_us[R4_SENSOR_COUNT];
static bool shared_gpio_fault;
static bool shared_relay_on;
static atomic_bool lcd_available;
static atomic_bool control_inhibit;

static uint32_t now_ms(void)
{
    return (uint32_t)((uint64_t)esp_timer_get_time() / 1000U);
}

static bool relay_initialize_off(void)
{
    // This is the only output write outside the supervisor, before that task
    // exists. No other task may touch either relay GPIO after this function.
    bool ok = gpio_set_level(RELAY_BLOWER_GPIO, 0) == ESP_OK;
    ok &= gpio_set_level(RELAY_MOTOR_GPIO, 0) == ESP_OK;
    const gpio_config_t outputs = {
        .pin_bit_mask = RELAY_GPIO_MASK,
#if R4_THREE_TOF_MOTOR_TEST
        .mode = GPIO_MODE_INPUT_OUTPUT,
#else
        .mode = GPIO_MODE_OUTPUT,
#endif
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ok &= gpio_config(&outputs) == ESP_OK;
    return ok;
}

static bool supervisor_write_relays(bool enable)
{
    const bool blower_enable = CONTROL_BLOWER && enable;
    const esp_err_t a = gpio_set_level(RELAY_BLOWER_GPIO, blower_enable ? 1 : 0);
    const esp_err_t b = gpio_set_level(RELAY_MOTOR_GPIO, enable ? 1 : 0);
    if (a != ESP_OK || b != ESP_OK) {
        gpio_set_level(RELAY_BLOWER_GPIO, 0);
        gpio_set_level(RELAY_MOTOR_GPIO, 0);
        return false;
    }
    return true;
}

static void copy_state(r4_control_snapshot_t *snapshot, r4_control_state_t *policy,
                       bool *relay_on, bool *gpio_fault)
{
    portENTER_CRITICAL(&snapshot_lock);
    *snapshot = shared_snapshot;
    *policy = shared_policy;
    *relay_on = shared_relay_on;
    *gpio_fault = shared_gpio_fault;
    portEXIT_CRITICAL(&snapshot_lock);
}

static void supervisor_task(void *argument)
{
    (void)argument;
    r4_control_state_t policy;
    r4_control_init(&policy);
    bool actual_on = false;
    bool gpio_fault = shared_gpio_fault;
    TickType_t wake = xTaskGetTickCount();
    while (true) {
        r4_control_snapshot_t snapshot;
        portENTER_CRITICAL(&snapshot_lock);
        snapshot = shared_snapshot;
        portEXIT_CRITICAL(&snapshot_lock);
        snapshot.inhibit = atomic_load(&control_inhibit);
        const bool requested_on = r4_control_step(&policy, &snapshot, now_ms()) && !gpio_fault;
        if (requested_on != actual_on) {
            if (!supervisor_write_relays(requested_on)) {
                gpio_fault = true; // Require reset after GPIO API failure.
                atomic_store(&control_inhibit, true);
                actual_on = false;
            } else {
                actual_on = requested_on;
            }
        }
        if (gpio_fault) {
            policy.relay_enabled = false;
            policy.consecutive_cycles = 0;
        }
        portENTER_CRITICAL(&snapshot_lock);
        shared_policy = policy;
        shared_relay_on = actual_on;
        shared_gpio_fault = gpio_fault;
        portEXIT_CRITICAL(&snapshot_lock);
        // No logging, LCD, sensor calls or blocking I2C in this task.
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(SUPERVISOR_INTERVAL_MS));
    }
}

static void sample_observer(unsigned index, const r4_tof_sample_t *sample, void *context)
{
    (void)context;
    if (index - R4_FIRST_CONTROL_SENSOR >= R4_REQUIRED_SENSOR_COUNT || sample == NULL) {
        return;
    }
    const bool valid = sample->valid && sample->distance_mm > 0 && sample->completed_us > 0;
    portENTER_CRITICAL(&snapshot_lock);
    r4_control_observe(&shared_snapshot, index, valid, sample->distance_mm,
                       (uint32_t)((uint64_t)sample->completed_us / 1000U),
                       sample->completed_us > 0 ? sample->range_status : UINT8_MAX);
    latest_sample_us[index] = valid ? sample->completed_us : 0;
    portEXIT_CRITICAL(&snapshot_lock);
}

static void invalidate_all(void)
{
    portENTER_CRITICAL(&snapshot_lock);
    memset(shared_snapshot.sensor, 0, sizeof(shared_snapshot.sensor));
    memset(latest_sample_us, 0, sizeof(latest_sample_us));
    memset(counted_sample_us, 0, sizeof(counted_sample_us));
    ++shared_snapshot.fault_epoch;
    portEXIT_CRITICAL(&snapshot_lock);
}

static void publish_complete_cycle(void)
{
    // Each complete cycle requires one fresh measurement from each selected sensor.
    // Polling the same cached sensor results must never qualify as three cycles.
    portENTER_CRITICAL(&snapshot_lock);
    bool all_new = true;
    for (unsigned i = R4_FIRST_CONTROL_SENSOR; i < R4_CONTROL_SENSOR_END; ++i) {
        all_new &= latest_sample_us[i] > 0 && latest_sample_us[i] != counted_sample_us[i];
    }
    if (all_new) {
        ++shared_snapshot.complete_cycle;
        memcpy(counted_sample_us, latest_sample_us, sizeof(counted_sample_us));
    }
    portEXIT_CRITICAL(&snapshot_lock);
}

static void sensor_task(void *argument)
{
    (void)argument;
    r4_tof_bank_set_observer(sample_observer, NULL);
    while (true) {
        invalidate_all();
        const esp_err_t err = r4_tof_bank_init();
        if (err == ESP_OK) {
            break;
        }
        ESP_LOGE(TAG, "FAULT bank_init=%s retry_in_ms=%u relays_required=OFF",
                 esp_err_to_name(err), INIT_RETRY_INTERVAL_MS);
        vTaskDelay(pdMS_TO_TICKS(INIT_RETRY_INTERVAL_MS));
    }
    r4_tof_sample_t samples[R4_SENSOR_COUNT] = {0};
    while (true) {
        r4_tof_bank_poll(samples);
        // Observer publishes each new/invalid measurement immediately within
        // poll; only count a completed cycle after poll returns.
        publish_complete_cycle();
        vTaskDelay(pdMS_TO_TICKS(SENSOR_POLL_INTERVAL_MS));
    }
}

static bool reading_fresh(const r4_control_reading_t *sample, uint32_t time_ms)
{
    return sample->valid && sample->distance_mm > 0 &&
           (uint32_t)(time_ms - sample->sample_ms) <= R4_MAX_SAMPLE_AGE_MS;
}

static void publish_display(const r4_control_snapshot_t *snapshot, bool relay_on, uint32_t time_ms)
{
    const bool valid[] = {
        reading_fresh(&snapshot->sensor[0], time_ms), reading_fresh(&snapshot->sensor[1], time_ms),
#if !R4_THREE_TOF_MOTOR_TEST
        reading_fresh(&snapshot->sensor[2], time_ms), reading_fresh(&snapshot->sensor[3], time_ms),
#endif
    };
    const lcd_display_status_t status = {
        .blower_running = CONTROL_BLOWER && relay_on,
#if !R4_THREE_TOF_MOTOR_TEST
        .tof_3_valid = valid[2], .tof_4_valid = valid[3],
        .tof_3_active = valid[2] && snapshot->sensor[2].distance_mm < R4_TRIGGER_DISTANCE_MM,
        .tof_4_active = valid[3] && snapshot->sensor[3].distance_mm < R4_TRIGGER_DISTANCE_MM,
        .tof_3_distance_mm = valid[2] ? snapshot->sensor[2].distance_mm : 0,
        .tof_4_distance_mm = valid[3] ? snapshot->sensor[3].distance_mm : 0,
#endif
        .tof_1_valid = valid[0], .tof_2_valid = valid[1],
        .tof_1_active = valid[0] && snapshot->sensor[0].distance_mm < R4_TRIGGER_DISTANCE_MM,
        .tof_2_active = valid[1] && snapshot->sensor[1].distance_mm < R4_TRIGGER_DISTANCE_MM,
        .tof_1_distance_mm = valid[0] ? snapshot->sensor[0].distance_mm : 0,
        .tof_2_distance_mm = valid[1] ? snapshot->sensor[1].distance_mm : 0,
    };
    lcd_display_update(&status);
}

static void ui_and_log_task(void *argument)
{
    (void)argument;
    uint32_t last_log_ms = now_ms() - 1000U;
    uint32_t previous_reason = UINT32_MAX;
    bool previous_on = false;
    unsigned heartbeat = 0;
    while (true) {
        r4_control_snapshot_t snapshot;
        r4_control_state_t policy;
        bool relay_on, gpio_fault;
        copy_state(&snapshot, &policy, &relay_on, &gpio_fault);
        const uint32_t time_ms = now_ms();
        if (atomic_load(&lcd_available)) {
            publish_display(&snapshot, relay_on, time_ms);
        }
        if (policy.reason_mask != previous_reason || relay_on != previous_on) {
            ESP_LOGI(TAG, "CONTROL " OUTPUT_LOG_LABEL "=%s qualified_cycles=%u reason_mask=0x%02" PRIx32
                     " gpio_fault=%d", relay_on ? "ON" : "OFF", policy.consecutive_cycles,
                     policy.reason_mask, gpio_fault);
            previous_reason = policy.reason_mask;
            previous_on = relay_on;
        }
        if ((uint32_t)(time_ms - last_log_ms) >= 1000U) {
            last_log_ms = time_ms;
            ESP_LOGI(TAG, "HEARTBEAT n=%u uptime_ms=%" PRIu32 " complete_cycles=%" PRIu32
                     " " OUTPUT_LOG_LABEL "=%s fault_mask=0x%02" PRIx32 " gpio_fault=%d free_heap=%" PRIu32,
                     ++heartbeat, time_ms, snapshot.complete_cycle, relay_on ? "ON" : "OFF",
                     policy.reason_mask, gpio_fault, esp_get_free_heap_size());
#if R4_THREE_TOF_MOTOR_TEST
            ESP_LOGI(TAG, "GPIO_READBACK K2_GPIO2=%d K1_GPIO7=%d",
                     gpio_get_level(RELAY_MOTOR_GPIO), gpio_get_level(RELAY_BLOWER_GPIO));
#endif
            for (unsigned i = R4_FIRST_CONTROL_SENSOR; i < R4_CONTROL_SENSOR_END; ++i) {
                ESP_LOGI(TAG, "TOF%u valid=%d distance_mm=%" PRIu32 " age_ms=%" PRIu32
                         " threshold_mm=%u range_status=%u", i + 1, reading_fresh(&snapshot.sensor[i], time_ms),
                         snapshot.sensor[i].distance_mm,
                         snapshot.sensor[i].valid ? (uint32_t)(time_ms - snapshot.sensor[i].sample_ms) : UINT32_MAX,
                         R4_TRIGGER_DISTANCE_MM, (unsigned)snapshot.sensor[i].range_status);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(UI_INTERVAL_MS));
    }
}

void app_main(void)
{
    const bool initial_gpio_ready = relay_initialize_off();
    shared_gpio_fault = !initial_gpio_ready;
    atomic_store(&control_inhibit, !initial_gpio_ready);
    r4_control_init(&shared_policy);
    // Supervisor starts before display, diagnostics or sensor initialization.
    if (xTaskCreatePinnedToCore(supervisor_task, "r4_supervisor", 4096, NULL, 8, NULL, 1) != pdPASS) {
        while (true) {
            ESP_LOGE(TAG, "FAULT supervisor_task_allocation_failed; initial relay levels remain OFF");
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }
#if R4_THREE_TOF_MOTOR_TEST
#if R4_J4_ONLY_RELAY_TEST
    ESP_LOGI(TAG, "R4_BOOT j4_only_relay_test reset_reason=%d", esp_reset_reason());
    ESP_LOGI(TAG, "PINMAP J3=disabled ToF2=J4 J12=disabled J13=disabled K2_motor=GPIO2 K1_blower=GPIO7");
    ESP_LOGI(TAG, "I2C VL53L0X_transfer_hz=%u", (unsigned)VL53L0X_I2C_DEFAULT_FREQ_HZ);
#elif R4_J3_ONLY_RELAY_TEST
    ESP_LOGI(TAG, "R4_BOOT j3_only_relay_test reset_reason=%d", esp_reset_reason());
    ESP_LOGI(TAG, "PINMAP ToF1=J3 J4=disabled J12=disabled J13=disabled K2_motor=GPIO2 K1_blower=GPIO7");
    ESP_LOGI(TAG, "I2C VL53L0X_transfer_hz=%u", (unsigned)VL53L0X_I2C_DEFAULT_FREQ_HZ);
#elif R4_J12_ONLY_RELAY_TEST
    ESP_LOGI(TAG, "R4_BOOT j12_only_relay_test reset_reason=%d", esp_reset_reason());
    ESP_LOGI(TAG, "PINMAP J3=disabled J4=disabled ToF3=J12 J13=disabled K2_motor=GPIO2 K1_blower=GPIO7");
    ESP_LOGI(TAG, "I2C VL53L0X_transfer_hz=%u", (unsigned)VL53L0X_I2C_DEFAULT_FREQ_HZ);
#elif R4_J13_ONLY_RELAY_TEST
    ESP_LOGI(TAG, "R4_BOOT j13_only_relay_test reset_reason=%d", esp_reset_reason());
    ESP_LOGI(TAG, "PINMAP J3=disabled J4=address_only_if_present J12=disabled ToF4=J13 K2_motor=GPIO2 K1_blower=GPIO7");
    ESP_LOGI(TAG, "I2C VL53L0X_transfer_hz=%u", (unsigned)VL53L0X_I2C_DEFAULT_FREQ_HZ);
#elif R4_TWO_TOF_RELAY_TEST
    ESP_LOGI(TAG, "R4_BOOT two_ToF_relay_test reset_reason=%d", esp_reset_reason());
    ESP_LOGI(TAG, "PINMAP ToF1=J3 ToF2=J4 J12=disabled J13=disabled K2_motor=GPIO2 K1_blower=GPIO7");
    ESP_LOGI(TAG, "I2C VL53L0X_transfer_hz=%u", (unsigned)VL53L0X_I2C_DEFAULT_FREQ_HZ);
#else
    ESP_LOGI(TAG, "R4_BOOT three_ToF_motor_test reset_reason=%d", esp_reset_reason());
    ESP_LOGI(TAG, "PINMAP ToF1=J3 ToF2=J4 ToF3=J12 J13=disabled K2_motor=GPIO2 K1_blower=%s",
             CONTROL_BLOWER ? "GPIO7" : "OFF");
#endif
    ESP_LOGI(TAG, "POLICY required_sensors=%u distance_mm>0 && distance_mm<%u start_cycles=%u max_age_ms=%u",
             R4_REQUIRED_SENSOR_COUNT, R4_TRIGGER_DISTANCE_MM, R4_REQUIRED_START_CYCLES, R4_MAX_SAMPLE_AGE_MS);
#if R4_TEST_WITH_BLOWER
#if R4_TWO_TOF_RELAY_TEST
    ESP_LOGI(TAG, "POLICY release_mm=%u consecutive_far=2 optical_miss_allowance=2 hard_fault=OFF",
             R4_RELEASE_DISTANCE_MM);
#else
    ESP_LOGI(TAG, "POLICY release_mm=%u consecutive_far_or_optical_miss_per_sensor=2 hard_fault=OFF",
             R4_RELEASE_DISTANCE_MM);
#endif
#endif
#else
    ESP_LOGI(TAG, "R4_BOOT four_ToF no_ultrasonic reset_reason=%d", esp_reset_reason());
    ESP_LOGI(TAG, "PINMAP bus0 SDA8/SCL9 ToF1=J3/XS10/0x30 ToF3=J12/XS5/0x31");
    ESP_LOGI(TAG, "PINMAP bus1 SDA11/SCL12 ToF2=J4/noXS/0x30 ToF4=J13/XS6/0x31");
    ESP_LOGI(TAG, "PINMAP relays=GPIO7,2 DHT11=GPIO42 WATER_ADC=GPIO1 unique_GPIO=24");
    ESP_LOGI(TAG, "POLICY all_four_valid distance_mm>0 && distance_mm<%u start_cycles=%u max_age_ms=%u supervisor_ms=%u",
             R4_TRIGGER_DISTANCE_MM, R4_REQUIRED_START_CYCLES, R4_MAX_SAMPLE_AGE_MS, SUPERVISOR_INTERVAL_MS);
#endif
    if (!initial_gpio_ready) {
        ESP_LOGE(TAG, "FAULT relay_GPIO_configuration_failed; activation latched disabled");
    }
    const esp_err_t expansion_result = expansion_sensors_start();
    if (expansion_result != ESP_OK) {
        ESP_LOGE(TAG, "FAULT expansion_diagnostics_unavailable=%s", esp_err_to_name(expansion_result));
    }
    const esp_err_t lcd_result = lcd_display_start();
    atomic_store(&lcd_available, lcd_result == ESP_OK);
    if (lcd_result != ESP_OK) {
        ESP_LOGE(TAG, "FAULT LCD_initialization=%s; supervisor continues", esp_err_to_name(lcd_result));
    }
    const BaseType_t logger_ok = xTaskCreate(ui_and_log_task, "r4_ui_log", 4096, NULL, 2, NULL);
    const BaseType_t sensor_ok = xTaskCreatePinnedToCore(sensor_task, "r4_tof_poll", 8192, NULL, 3, NULL, 0);
    if (logger_ok != pdPASS || sensor_ok != pdPASS) {
        atomic_store(&control_inhibit, true);
        invalidate_all();
        ESP_LOGE(TAG, "FAULT task_allocation logger=%d sensor=%d; activation_inhibited_until_reset=1",
                 logger_ok == pdPASS, sensor_ok == pdPASS);
    }
    ESP_LOGI(TAG, "%s supervisor=1 sensor_worker=%d logger=%d LCD_driver=%d; physical_modules_unverified",
             logger_ok == pdPASS && sensor_ok == pdPASS ? "R4_BOOT_READY" : "R4_BOOT_DEGRADED",
             sensor_ok == pdPASS, logger_ok == pdPASS, lcd_result == ESP_OK);
}
