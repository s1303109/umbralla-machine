#include <string.h>
#include "r4_tof_bank.h"
#ifdef R4_TOF_BANK_HOST_TEST
#include "r4_tof_test_port.h"
#else
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "vl53l0x.h"
#endif

#define RETRY_US 3000000LL
#define RANGE_TIMEOUT_US 180000LL
#define PROBE_TIMEOUT_MS 30
#if R4_TWO_TOF_RELAY_TEST
#define I2C_GLITCH_FILTER_CYCLES 15U  // ESP32-S3 SDA/SCL filter registers are 4 bits.
#else
#define I2C_GLITCH_FILTER_CYCLES 7U
#endif
#if R4_TEST_WITH_BLOWER
#define READY_IO_MAX_RETRIES 2U
static unsigned ready_io_retries;
#endif
static const char *TAG = "R4_TOF_BANK";
#if R4_J12_ONLY_RELAY_TEST
static const unsigned pair_member[2][2] = {{2, 0}, {1, 3}};
#else
static const unsigned pair_member[2][2] = {{0, 2}, {1, 3}};
#endif
static const char *const tof_connectors[] = {"J3", "J4", "J12", "J13"};
#if R4_J4_ONLY_RELAY_TEST
#define FIRST_TOF_INDEX 1U
#define FIRST_I2C_BUS 1U
#define I2C_BUS_END 2U
#define ACTIVE_TOF_COUNT 1U
static const unsigned members_on_bus[2] = {0, 1};
#elif R4_J3_ONLY_RELAY_TEST
#define FIRST_TOF_INDEX 0U
#define FIRST_I2C_BUS 0U
#define I2C_BUS_END 1U
#define ACTIVE_TOF_COUNT 1U
static const unsigned members_on_bus[2] = {1, 0};
#elif R4_J12_ONLY_RELAY_TEST
#define FIRST_TOF_INDEX 2U
#define FIRST_I2C_BUS 0U
#define I2C_BUS_END 1U
#define ACTIVE_TOF_COUNT 1U
static const unsigned members_on_bus[2] = {1, 0};
#elif R4_J13_ONLY_RELAY_TEST
#define FIRST_TOF_INDEX 3U
#define FIRST_I2C_BUS 1U
#define I2C_BUS_END 2U
#define ACTIVE_TOF_COUNT 1U
// J4 shares bus 1 and lacks XSHUT. Move it away from J13's boot address if present.
static const unsigned members_on_bus[2] = {0, 2};
#else
#define FIRST_TOF_INDEX 0U
#define FIRST_I2C_BUS 0U
#define I2C_BUS_END 2U
#if R4_TWO_TOF_RELAY_TEST
#define ACTIVE_TOF_COUNT 2U
static const unsigned members_on_bus[2] = {1, 1};
#elif R4_THREE_TOF_MOTOR_TEST
#define ACTIVE_TOF_COUNT 3U
static const unsigned members_on_bus[2] = {2, 1};
#else
#define ACTIVE_TOF_COUNT R4_TOF_COUNT
static const unsigned members_on_bus[2] = {2, 2};
#endif
#endif
static const int xs_gpio[4] = {10, -1, 5, 6};
static const int sda_gpio[2] = {8, 11};
static const int scl_gpio[2] = {9, 12};
static i2c_master_bus_handle_t buses[2];
static vl53l0x_handle_t sensors[4];
static r4_tof_sample_t samples[4];
static const r4_tof_sample_t unavailable = {.range_status = UINT8_MAX};
static bool pair_ready[2];
static int64_t retry_at[2];
static bool initialized;
static int active_index = -1;
static unsigned next_index = FIRST_TOF_INDEX;
static int64_t started_us;
static r4_tof_update_cb_t observer;
static void *observer_context;

void r4_tof_bank_set_observer(r4_tof_update_cb_t cb, void *ctx)
{
    observer = cb;
    observer_context = ctx;
}

static void publish(unsigned index, r4_tof_sample_t sample)
{
    samples[index] = sample;
    if (observer) observer(index, &samples[index], observer_context);
}

static void invalidate_pair(unsigned pair)
{
    // Notify supervisor before any blocking hardware operation or reset.
    for (unsigned side = 0; side < members_on_bus[pair]; ++side) {
        const unsigned index = pair_member[pair][side];
#if R4_J13_ONLY_RELAY_TEST
        if (index != FIRST_TOF_INDEX) continue;
#endif
        publish(index, unavailable);
    }
    pair_ready[pair] = false;
    if (active_index >= 0 && ((unsigned)active_index == pair_member[pair][0] ||
                              (unsigned)active_index == pair_member[pair][1])) active_index = -1;
}

static esp_err_t xshut(unsigned index, bool release)
{
    return xs_gpio[index] < 0 ? ESP_OK : gpio_set_level(xs_gpio[index], release ? 1 : 0);
}

static esp_err_t discard_pair(unsigned pair)
{
    esp_err_t result = ESP_OK;
    for (unsigned side = 0; side < members_on_bus[pair]; ++side) {
        unsigned index = pair_member[pair][side];
        if (sensors[index]) {
            esp_err_t err = vl53l0x_destroy(sensors[index]);
            if (err == ESP_OK) sensors[index] = NULL;
            else result = err; // retain ownership; next retry can remove it, never lose handle
        }
    }
    return result;
}

static void fail_pair(unsigned pair, const char *reason, esp_err_t error)
{
    invalidate_pair(pair);
    for (unsigned side = 0; side < members_on_bus[pair]; ++side) {
        (void)xshut(pair_member[pair][side], false);
    }
    (void)discard_pair(pair);
    retry_at[pair] = esp_timer_get_time() + RETRY_US;
    ESP_LOGW(TAG, "bus%u unavailable (%s, %s); readings INVALID, retry in 3s",
             pair, reason, esp_err_to_name(error));
}

#if R4_TEST_WITH_BLOWER
static bool reject_expired_ready_retry(unsigned pair)
{
    if (ready_io_retries == 0 || esp_timer_get_time() - started_us < RANGE_TIMEOUT_US) {
        return false;
    }
    fail_pair(pair, "range timeout", ESP_ERR_TIMEOUT);
    return true;
}
#endif

static esp_err_t probe(unsigned pair, uint8_t address, bool *present)
{
    esp_err_t err = i2c_master_probe(buses[pair], address, PROBE_TIMEOUT_MS);
    *present = err == ESP_OK;
    return err == ESP_ERR_NOT_FOUND ? ESP_OK : err; // timeout is not proof of absence
}

static esp_err_t require_presence(unsigned pair, uint8_t address, bool expected)
{
    bool present = false;
    esp_err_t err = probe(pair, address, &present);
    if (err != ESP_OK) return err;
    return present == expected ? ESP_OK : ESP_ERR_INVALID_STATE;
}

static esp_err_t identity(unsigned index)
{
    uint8_t model = 0, revision = 0;
    esp_err_t err = vl53l0x_read_identity(sensors[index], &model, &revision);
    if (err != ESP_OK) return err;
    // ST API 1.0.4 identifies product 1.1 by high revision nibble == 1.
    if (model != 0xee || (revision & 0xf0) != 0x10) {
        ESP_LOGE(TAG, "ToF%u wrong identity model=0x%02x revision=0x%02x", index+1, model, revision);
        return ESP_ERR_NOT_SUPPORTED;
    }
    return ESP_OK;
}

static esp_err_t configure(unsigned index)
{
    const uint32_t errors_before = vl53l0x_comm_error_count();
    esp_err_t err;
    vl53l0x_ref_spad_calibration_t spad = {0};
    vl53l0x_ref_calibration_t reference = {0};
#if R4_THREE_TOF_MOTOR_TEST
    if (xs_gpio[index] >= 0) {
        // J3 and J12 have just been reset. Use their factory reference SPAD settings.
        err = vl53l0x_init(sensors[index]);
        if (err == ESP_OK) err = vl53l0x_get_reference_spads(sensors[index], &spad);
    } else
#endif
    {
        err = vl53l0x_reinitialize(sensors[index], 100);
        if (err == ESP_OK) err = vl53l0x_perform_ref_spad_management(sensors[index], &spad);
    }
    if (err == ESP_OK) err = vl53l0x_perform_ref_calibration(sensors[index], &reference);
    if (err == ESP_OK) err = vl53l0x_set_profile(sensors[index], VL53L0X_PROFILE_DEFAULT);
    if (err == ESP_OK) err = vl53l0x_set_timing_budget(sensors[index], 33000);
    if (err == ESP_OK) err = vl53l0x_set_mode(sensors[index], VL53L0X_MODE_SINGLE);
    if (err == ESP_OK) err = vl53l0x_clear_interrupt_mask(sensors[index]);
    return vl53l0x_comm_error_count() == errors_before ? err : ESP_FAIL;
}

static esp_err_t initialize_pair(unsigned pair)
{
    unsigned first = pair_member[pair][0], second = pair_member[pair][1];
    invalidate_pair(pair);
    esp_err_t err = xshut(first, false);
    if (err == ESP_OK && members_on_bus[pair] == 2) err = xshut(second, false);
    if (err != ESP_OK) return err;
    vTaskDelay(pdMS_TO_TICKS(10));
    err = discard_pair(pair);
    if (err != ESP_OK) return err;
    err = i2c_master_bus_reset(buses[pair]);
    if (err != ESP_OK) return err;
    // An unexpected 0x31 while the controlled sensor is held LOW is unsafe to continue.
    if (members_on_bus[pair] == 2) {
        err = require_presence(pair, 0x31, false);
        if (err != ESP_OK) return err;
    }
    if (pair == 0) {
        err = require_presence(pair, 0x29, false);
        if (err == ESP_OK) err = require_presence(pair, 0x30, false);
        if (err != ESP_OK) return err;
        err = xshut(first, true);
        if (err != ESP_OK) return err;
        vTaskDelay(pdMS_TO_TICKS(10));
    }
    bool at29 = false, at30 = false;
    err = probe(pair, 0x29, &at29);
    if (err == ESP_OK) err = probe(pair, 0x30, &at30);
    if (err != ESP_OK) return err;
    // No-XSHUT ToF2 may retain 0x30 on MCU-only reset; both ACK means ambiguity.
#if R4_J13_ONLY_RELAY_TEST
    const bool first_optional = true;
#else
    const bool first_optional = false;
#endif
    const bool first_present = at29 || at30;
    if ((at29 && at30) || (!first_present && !first_optional) || (pair == 0 && !at29)) {
        return ESP_ERR_INVALID_STATE;
    }
    if (first_present) {
        const uint8_t first_address = at29 ? 0x29 : 0x30;
        err = vl53l0x_create_at_address(&sensors[first], buses[pair], first_address);
        if (err == ESP_OK) err = identity(first);
        if (err == ESP_OK && !first_optional) err = configure(first);
        if (err == ESP_OK && first_address != 0x30) err = vl53l0x_set_address(sensors[first], buses[pair], 0x30);
        if (err == ESP_OK) err = identity(first);
        if (err == ESP_OK) err = require_presence(pair, 0x30, true);
        if (err == ESP_OK) err = require_presence(pair, 0x29, false);
    }
    if (err != ESP_OK) return err; // NEVER release the next XSHUT after partial address change
    if (members_on_bus[pair] == 1) {
        pair_ready[pair] = true;
        ESP_LOGI(TAG, "bus%u ready ToF%u=0x30, %s held in shutdown",
                 pair, first + 1, tof_connectors[second]);
        return ESP_OK;
    }
    err = xshut(second, true);
    if (err != ESP_OK) return err;
    vTaskDelay(pdMS_TO_TICKS(10));
    err = require_presence(pair, 0x29, true);
    if (err == ESP_OK) err = vl53l0x_create_at_address(&sensors[second], buses[pair], 0x29);
    if (err == ESP_OK) err = identity(second);
    if (err == ESP_OK) err = configure(second);
    if (err == ESP_OK) err = vl53l0x_set_address(sensors[second], buses[pair], 0x31);
    if (err == ESP_OK) err = identity(second);
    if (err == ESP_OK && first_present) err = identity(first);
    if (err == ESP_OK) err = require_presence(pair, 0x29, false);
    if (err == ESP_OK) err = require_presence(pair, 0x30, first_present);
    if (err == ESP_OK) err = require_presence(pair, 0x31, true);
    if (err != ESP_OK) return err;
    pair_ready[pair] = true;
#if R4_J13_ONLY_RELAY_TEST
    ESP_LOGI(TAG, "bus%u ready ToF%u=0x31, J4=%s", pair, second + 1,
             first_present ? "parked at 0x30" : "absent");
#else
    ESP_LOGI(TAG, "bus%u ready ToF%u=0x30 ToF%u=0x31, external pullups required, 100kHz",
             pair, first+1, second+1);
#endif
    return ESP_OK;
}

esp_err_t r4_tof_bank_init(void)
{
    if (initialized) return ESP_OK;
    for (unsigned i = 0; i < R4_TOF_COUNT; ++i) samples[i] = unavailable;
    for (unsigned i = FIRST_TOF_INDEX; i < FIRST_TOF_INDEX + ACTIVE_TOF_COUNT; ++i)
        publish(i, unavailable);
    const gpio_config_t cfg = {.pin_bit_mask=(1ULL<<10)|(1ULL<<5)|(1ULL<<6),
        .mode=GPIO_MODE_OUTPUT_OD, .pull_up_en=GPIO_PULLUP_DISABLE,
        .pull_down_en=GPIO_PULLDOWN_DISABLE, .intr_type=GPIO_INTR_DISABLE};
    // Preload every XSHUT low, including disabled J13/GPIO6, before enabling open drain.
    for (unsigned i = 0; i < R4_TOF_COUNT; ++i) {
        esp_err_t err = xshut(i, false);
        if (err != ESP_OK) return err;
    }
    esp_err_t err = gpio_config(&cfg);
    if (err != ESP_OK) return err;
    for (unsigned pair = FIRST_I2C_BUS; pair < I2C_BUS_END; ++pair) {
        const i2c_master_bus_config_t bus_cfg = {.i2c_port=pair, .sda_io_num=sda_gpio[pair],
            .scl_io_num=scl_gpio[pair], .clk_source=I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt=I2C_GLITCH_FILTER_CYCLES,
            .flags.enable_internal_pullup=false};
        err = i2c_new_master_bus(&bus_cfg, &buses[pair]);
        if (err != ESP_OK) {
            for (unsigned n = 0; n < 2; ++n) {
                if (buses[n]) { (void)i2c_del_master_bus(buses[n]); buses[n] = NULL; }
            }
            return err;
        }
    }
    initialized = true;
    ESP_LOGI(TAG, "R4 ToF bank: %u active, GPIO10/5/6 OD_LOW, external I2C pullups, filter=%u clocks",
             (unsigned)ACTIVE_TOF_COUNT, I2C_GLITCH_FILTER_CYCLES);
    return ESP_OK;
}

void r4_tof_bank_poll(r4_tof_sample_t out[R4_TOF_COUNT])
{
    if (!out) return;
    if (!initialized) {
        for (unsigned i = 0; i < R4_TOF_COUNT; ++i) out[i] = unavailable;
        return;
    }
    // At most one pair setup per call. Invalid notifications precede all setup I/O.
    for (unsigned pair = FIRST_I2C_BUS; pair < I2C_BUS_END; ++pair) {
        if (active_index < 0 && !pair_ready[pair] && esp_timer_get_time() >= retry_at[pair]) {
            esp_err_t err = initialize_pair(pair);
            if (err != ESP_OK) fail_pair(pair, "initialization/address check", err);
            memcpy(out, samples, sizeof(samples));
            return;
        }
    }
    if (active_index >= 0) {
        unsigned i = (unsigned)active_index;
        unsigned pair = i == 0 || i == 2 ? 0 : 1;
#if R4_TEST_WITH_BLOWER
        if (reject_expired_ready_retry(pair)) {
            memcpy(out, samples, sizeof(samples));
            return;
        }
#endif
        bool ready = false;
        const uint32_t errors_before = vl53l0x_comm_error_count();
        esp_err_t err = vl53l0x_get_ready(sensors[i], &ready);
        if (vl53l0x_comm_error_count() != errors_before) err = ESP_FAIL;
#if R4_TEST_WITH_BLOWER
        if (reject_expired_ready_retry(pair)) {
            memcpy(out, samples, sizeof(samples));
            return;
        }
        if (err != ESP_OK && ready_io_retries < READY_IO_MAX_RETRIES &&
            esp_timer_get_time() - started_us < RANGE_TIMEOUT_US) {
            // The next poll can retry this read without restarting the shot.
            // Leave prior readings untouched so the supervisor still enforces freshness.
            ++ready_io_retries;
            memcpy(out, samples, sizeof(samples));
            return;
        }
#endif
        if (err != ESP_OK) fail_pair(pair, "ready I2C", err);
        else if (ready) {
            vl53l0x_data_t data = {0};
            err = vl53l0x_get_data(sensors[i], &data);
            if (err == ESP_OK) err = vl53l0x_clear_interrupt_mask(sensors[i]);
            if (vl53l0x_comm_error_count() != errors_before) err = ESP_FAIL;
#if R4_TEST_WITH_BLOWER
            if (reject_expired_ready_retry(pair)) {
                memcpy(out, samples, sizeof(samples));
                return;
            }
#endif
            if (err != ESP_OK) fail_pair(pair, "read/clear I2C", err);
            else publish(i, (r4_tof_sample_t){
                .distance_mm = data.distance_mm,
                .valid = data.valid && data.distance_mm > 0,
                .range_status = data.range_status,
                .completed_us = esp_timer_get_time(),
            });
            active_index = -1;
        } else if (esp_timer_get_time() - started_us >= RANGE_TIMEOUT_US) {
            fail_pair(pair, "range timeout", ESP_ERR_TIMEOUT);
        }
    }
    if (active_index < 0) {
        for (unsigned pair = FIRST_I2C_BUS; pair < I2C_BUS_END; ++pair) {
            if (!pair_ready[pair] && esp_timer_get_time() >= retry_at[pair]) {
                memcpy(out, samples, sizeof(samples));
                return; // Let next poll initialize without another emitter still ranging.
            }
        }
        // Sequential single shots avoid simultaneous emitters; data keep individual timestamps.
        for (unsigned attempts = 0; attempts < ACTIVE_TOF_COUNT; ++attempts) {
            unsigned i = next_index;
            next_index = FIRST_TOF_INDEX + (i - FIRST_TOF_INDEX + 1U) % ACTIVE_TOF_COUNT;
            unsigned pair = i == 0 || i == 2 ? 0 : 1;
            if (!pair_ready[pair]) continue;
            const uint32_t errors_before = vl53l0x_comm_error_count();
            esp_err_t err = vl53l0x_clear_interrupt_mask(sensors[i]);
            if (err == ESP_OK) err = vl53l0x_start_measurement(sensors[i]);
            if (vl53l0x_comm_error_count() != errors_before) err = ESP_FAIL;
            if (err != ESP_OK) { fail_pair(pair, "start I2C", err); break; }
            active_index = (int)i;
#if R4_TEST_WITH_BLOWER
            ready_io_retries = 0;
#endif
            started_us = esp_timer_get_time();
            break;
        }
    }
    memcpy(out, samples, sizeof(samples));
}
