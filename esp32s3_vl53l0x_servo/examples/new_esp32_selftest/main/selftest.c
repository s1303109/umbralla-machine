#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdatomic.h>

#include "driver/gpio.h"
#include "esp_app_desc.h"
#include "esp_chip_info.h"
#include "esp_crc.h"
#include "esp_err.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_psram.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "NEW_BOARD_SELFTEST";
static unsigned passed;
static unsigned failed;
static uint32_t logical_flash_size;
static uint32_t physical_flash_size;
static atomic_uint worker_ticks[2];
static atomic_uint timer_ticks;
static atomic_bool worker_stop;

static void result(const char *name, bool ok)
{
    if (ok) {
        ++passed;
    } else {
        ++failed;
    }
    ESP_LOGI(TAG, "SELFTEST %s %s", ok ? "PASS" : "FAIL", name);
}

static bool preset_gpio(void)
{
    // R4 relay outputs stay OFF. No relay actuation or load test is performed.
    bool ok = gpio_set_level(GPIO_NUM_2, 0) == ESP_OK;
    ok &= gpio_set_level(GPIO_NUM_7, 0) == ESP_OK;
    const gpio_config_t relays = {
        .pin_bit_mask = (1ULL << 2) | (1ULL << 7),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ok &= gpio_config(&relays) == ESP_OK;
    const gpio_config_t xshut = {
        .pin_bit_mask = (1ULL << 5) | (1ULL << 6) | (1ULL << 10),
        .mode = GPIO_MODE_OUTPUT_OD,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ok &= gpio_set_level(GPIO_NUM_5, 0) == ESP_OK;
    ok &= gpio_set_level(GPIO_NUM_6, 0) == ESP_OK;
    ok &= gpio_set_level(GPIO_NUM_10, 0) == ESP_OK;
    ok &= gpio_config(&xshut) == ESP_OK;
    ESP_LOGI(TAG, "GPIO policy: relays2/7=LOW, XSHUT5/6/10=OD_LOW; external voltages/pins NOT measured");
    return ok;
}

static void identify_chip(void)
{
    esp_chip_info_t info;
    esp_chip_info(&info);
    const esp_app_desc_t *app = esp_app_get_description();
    ESP_LOGI(TAG, "APP project=%s version=%s IDF=%s built=%s %s", app->project_name,
             app->version, app->idf_ver, app->date, app->time);
    ESP_LOGI(TAG, "CHIP model=%d cores=%d revision=%d features=0x%08" PRIx32 " reset_reason=%d",
             info.model, info.cores, info.revision, info.features, esp_reset_reason());
    result("ESP32_S3_TWO_CORES", info.model == CHIP_ESP32S3 && info.cores == 2);
    uint32_t id = 0;
    const esp_err_t id_err = esp_flash_read_id(NULL, &id);
    const esp_err_t logical_err = esp_flash_get_size(NULL, &logical_flash_size);
    const esp_err_t physical_err = esp_flash_get_physical_size(NULL, &physical_flash_size);
    ESP_LOGI(TAG, "FLASH id=0x%06" PRIx32 " logical=%" PRIu32 " physical=%" PRIu32
             " id_status=%s logical_status=%s physical_status=%s", id,
             logical_flash_size, physical_flash_size, esp_err_to_name(id_err),
             esp_err_to_name(logical_err), esp_err_to_name(physical_err));
    result("FLASH_ID_AND_16M_SIZE", id_err == ESP_OK && id != 0 && id != 0xffffff &&
           logical_err == ESP_OK && physical_err == ESP_OK &&
           logical_flash_size == 16U * 1024U * 1024U &&
           physical_flash_size == 16U * 1024U * 1024U);
}

static void check_partitions_and_image(void)
{
    uint32_t start[16] = {0};
    uint32_t end[16] = {0};
    unsigned count = 0;
    bool valid = logical_flash_size != 0;
    esp_partition_iterator_t it = esp_partition_find(
        ESP_PARTITION_TYPE_ANY, ESP_PARTITION_SUBTYPE_ANY, NULL);
    while (it) {
        const esp_partition_t *part = esp_partition_get(it);
        const uint64_t limit = (uint64_t)part->address + part->size;
        ESP_LOGI(TAG, "PARTITION %s addr=0x%08" PRIx32 " size=0x%08" PRIx32,
                 part->label, part->address, part->size);
        if (count >= 16 || part->size == 0 || limit > logical_flash_size || limit > physical_flash_size) {
            valid = false;
        } else {
            start[count] = part->address;
            end[count] = (uint32_t)limit;
            for (unsigned previous = 0; previous < count; ++previous) {
                if (start[count] < end[previous] && start[previous] < end[count]) {
                    valid = false;
                }
            }
        }
        ++count;
        it = esp_partition_next(it);
    }
    result("PARTITION_BOUNDS_AND_NO_OVERLAP", valid && count >= 1 && count <= 16);
    const esp_partition_t *running = esp_ota_get_running_partition();
    uint8_t digest[32] = {0};
    const esp_err_t err = running ? esp_partition_get_sha256(running, digest) : ESP_ERR_NOT_FOUND;
    char hex[65];
    for (unsigned i = 0; i < sizeof(digest); ++i) {
        snprintf(hex + i * 2, 3, "%02x", digest[i]);
    }
    ESP_LOGI(TAG, "RUNNING_APP image_sha256=%s status=%s", hex, esp_err_to_name(err));
    // For an app containing an appended SHA256, this API verifies it before returning.
    result("RUNNING_APP_SHA256_VERIFIED", err == ESP_OK);
}

static void check_flash_reads(void)
{
    uint8_t *a = heap_caps_malloc(4096, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    uint8_t *b = heap_caps_malloc(4096, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    bool ok = a && b && logical_flash_size >= 0x11000;
    uint32_t locations[] = {0, 0x8000, 0x10000, logical_flash_size / 2,
                            logical_flash_size >= 4096 ? logical_flash_size - 4096 : 0};
    if (ok) {
        for (unsigned i = 0; i < sizeof(locations) / sizeof(locations[0]); ++i) {
            esp_err_t err = esp_flash_read(NULL, a, locations[i], 4096);
            ok &= err == ESP_OK;
            for (unsigned repeat = 0; repeat < 3 && err == ESP_OK; ++repeat) {
                err = esp_flash_read(NULL, b, locations[i], 4096);
                ok &= err == ESP_OK && memcmp(a, b, 4096) == 0;
            }
            ESP_LOGI(TAG, "FLASH_READ offset=0x%08" PRIx32 " bytes=4096 crc32=0x%08" PRIx32
                     " status=%s", locations[i], err == ESP_OK ? esp_crc32_le(0, a, 4096) : 0,
                     esp_err_to_name(err));
            vTaskDelay(1);
        }
    }
    free(a);
    free(b);
    result("FLASH_FIVE_SECTORS_READ_STABLE", ok);
}

static uint32_t pattern(unsigned pass, size_t index, unsigned block)
{
    static const uint32_t fixed[] = {0, 0xffffffffU, 0x55555555U, 0xaaaaaaaaU,
                                     0x00ff00ffU, 0xff00ff00U};
    return pass < 6 ? fixed[pass] : ((uint32_t)index * 0x9e3779b9U) ^ ((block + 1U) * 0x85ebca6bU);
}

static bool memory_patterns(const char *name, uint32_t caps, size_t block_bytes)
{
    volatile uint32_t *blocks[8] = {0};
    bool ok = true;
    size_t allocated = 0;
    for (unsigned block = 0; block < 8; ++block) {
        blocks[block] = heap_caps_malloc(block_bytes, caps);
        if (!blocks[block]) {
            ok = false;
            ESP_LOGE(TAG, "%s allocation failed at block=%u bytes=%u", name, block, (unsigned)block_bytes);
            break;
        }
        allocated += block_bytes;
    }
    // Write every block before reading any, to expose aliasing across allocations.
    for (unsigned pass = 0; pass < 7 && ok; ++pass) {
        for (unsigned block = 0; block < 8; ++block) {
            for (size_t word = 0; word < block_bytes / sizeof(uint32_t); ++word) {
                blocks[block][word] = pattern(pass, word, block);
            }
            vTaskDelay(1);
        }
        for (unsigned block = 0; block < 8 && ok; ++block) {
            for (size_t word = 0; word < block_bytes / sizeof(uint32_t); ++word) {
                const uint32_t expected = pattern(pass, word, block);
                const uint32_t actual = blocks[block][word];
                if (actual != expected) {
                    ESP_LOGE(TAG, "%s mismatch pass=%u block=%u word=%u got=%08" PRIx32
                             " want=%08" PRIx32, name, pass, block, (unsigned)word, actual, expected);
                    ok = false;
                    break;
                }
            }
            vTaskDelay(1);
        }
    }
    for (unsigned block = 0; block < 8; ++block) {
        heap_caps_free((void *)blocks[block]);
    }
    ESP_LOGI(TAG, "%s allocated_bytes=%u requested_patterns=7 expected_bytes=%u",
             name, (unsigned)allocated, (unsigned)(8 * block_bytes));
    return ok && allocated == 8 * block_bytes;
}

static void worker(void *argument)
{
    const unsigned core = (unsigned)(uintptr_t)argument;
    while (!atomic_load(&worker_stop)) {
        atomic_fetch_add(&worker_ticks[core], 1);
        vTaskDelay(pdMS_TO_TICKS(10));
    }
    vTaskDelete(NULL);
}

static void timer_callback(void *argument)
{
    (void)argument;
    atomic_fetch_add(&timer_ticks, 1);
}

static void check_scheduler(void)
{
    esp_timer_handle_t timer = NULL;
    const esp_timer_create_args_t args = {.callback = timer_callback, .name = "selftest20ms"};
    bool ok = esp_timer_create(&args, &timer) == ESP_OK;
    if (ok) {
        ok = esp_timer_start_periodic(timer, 20000) == ESP_OK;
    }
    for (unsigned core = 0; core < 2; ++core) {
        ok &= xTaskCreatePinnedToCore(worker, core ? "selftest_core1" : "selftest_core0",
                                     2048, (void *)(uintptr_t)core, 2, NULL, (BaseType_t)core) == pdPASS;
    }
    const int64_t start = esp_timer_get_time();
    vTaskDelay(pdMS_TO_TICKS(250));
    const int64_t elapsed = esp_timer_get_time() - start;
    atomic_store(&worker_stop, true);
    if (timer) {
        esp_timer_stop(timer);
        esp_timer_delete(timer);
    }
    // Let both workers self-delete before final heap integrity checks.
    vTaskDelay(pdMS_TO_TICKS(30));
    const unsigned ticks0 = atomic_load(&worker_ticks[0]);
    const unsigned ticks1 = atomic_load(&worker_ticks[1]);
    const unsigned ticks_timer = atomic_load(&timer_ticks);
    ESP_LOGI(TAG, "SCHEDULER elapsed_us=%" PRIi64 " core0_ticks=%u core1_ticks=%u timer_ticks=%u",
             elapsed, ticks0, ticks1, ticks_timer);
    result("DUAL_CORE_FREERTOS_AND_PERIODIC_TIMER", ok && ticks0 >= 5 && ticks1 >= 5 &&
           ticks_timer >= 3 && elapsed >= 200000 && elapsed < 2000000);
}

void app_main(void)
{
    // Configure quiet output levels immediately; delay logging so host can attach USB.
    const bool gpio_ok = preset_gpio();
    vTaskDelay(pdMS_TO_TICKS(1500));
    ESP_LOGI(TAG, "SELFTEST BEGIN standalone_board_only no_external_modules no_flash_writes");
    result("GPIO_SAFE_CONFIGURATION_API_ONLY", gpio_ok);
    identify_chip();
    check_partitions_and_image();
    check_flash_reads();
    result("INTERNAL_SRAM_64K_SEVEN_PATTERNS",
           memory_patterns("INTERNAL_SRAM", MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT, 8192));
    const bool psram_ready = esp_psram_is_initialized();
    const size_t psram_bytes = psram_ready ? esp_psram_get_size() : 0;
    ESP_LOGI(TAG, "PSRAM initialized=%d detected_bytes=%u configured_octal_mhz=80",
             psram_ready, (unsigned)psram_bytes);
    result("OCTAL_PSRAM_8M_INITIALIZED", psram_ready && psram_bytes == 8U * 1024U * 1024U);
    result("PSRAM_4M_SEVEN_PATTERNS", psram_ready &&
           memory_patterns("PSRAM", MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, 512U * 1024U));
    check_scheduler();
    result("HEAP_INTEGRITY", heap_caps_check_integrity_all(true));
    ESP_LOGI(TAG, "SELFTEST SUMMARY passed=%u failed=%u overall=%s", passed, failed, failed ? "FAIL" : "PASS");
    ESP_LOGI(TAG, "NOT_TESTED external_GPIO_loopback ADC sensors LCD relays loads WiFi_BLE analog_rails full_SRAM full_PSRAM flash_erase_program_endurance");
    unsigned heartbeat = 0;
    while (true) {
        ESP_LOGI(TAG, "HEARTBEAT n=%u uptime_ms=%" PRIi64 " internal_free=%u psram_free=%u minimum_heap=%u overall=%s",
                 ++heartbeat, esp_timer_get_time() / 1000,
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT),
                 (unsigned)esp_get_minimum_free_heap_size(), failed ? "FAIL" : "PASS");
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
