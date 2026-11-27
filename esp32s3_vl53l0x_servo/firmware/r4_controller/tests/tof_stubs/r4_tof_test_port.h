#pragma once
#include <stdint.h>
#include <stdbool.h>
#include "esp_err.h"
typedef struct { uint64_t pin_bit_mask; int mode,pull_up_en,pull_down_en,intr_type; } gpio_config_t;
typedef struct { int i2c_port,sda_io_num,scl_io_num,clk_source,glitch_ignore_cnt; struct{ bool enable_internal_pullup; } flags; } i2c_master_bus_config_t;
struct mock_bus { unsigned pair; };
struct mock_sensor_handle { unsigned index; uint8_t address; };
typedef struct mock_bus *i2c_master_bus_handle_t;
typedef struct mock_sensor_handle *vl53l0x_handle_t;
typedef struct { uint32_t count; bool is_aperture; } vl53l0x_ref_spad_calibration_t;
typedef struct { int dummy; } vl53l0x_ref_calibration_t;
typedef struct { uint16_t distance_mm; uint8_t range_status; bool valid; } vl53l0x_data_t;
#define GPIO_MODE_OUTPUT_OD 3
#define GPIO_PULLUP_DISABLE 0
#define GPIO_PULLDOWN_DISABLE 0
#define GPIO_INTR_DISABLE 0
#define I2C_CLK_SRC_DEFAULT 0
#define VL53L0X_PROFILE_DEFAULT 0
#define VL53L0X_MODE_SINGLE 1
#define pdMS_TO_TICKS(x) (x)
void test_log(const char *,const char *,...);
#define ESP_LOGI(...) test_log(__VA_ARGS__)
#define ESP_LOGW(...) test_log(__VA_ARGS__)
#define ESP_LOGE(...) test_log(__VA_ARGS__)
const char *esp_err_to_name(esp_err_t);
int64_t esp_timer_get_time(void);
void vTaskDelay(unsigned);
esp_err_t gpio_set_level(int,int);
esp_err_t gpio_config(const gpio_config_t *);
esp_err_t i2c_new_master_bus(const i2c_master_bus_config_t *,i2c_master_bus_handle_t *);
esp_err_t i2c_del_master_bus(i2c_master_bus_handle_t);
esp_err_t i2c_master_bus_reset(i2c_master_bus_handle_t);
esp_err_t i2c_master_probe(i2c_master_bus_handle_t,uint8_t,int);
esp_err_t vl53l0x_destroy(vl53l0x_handle_t);
esp_err_t vl53l0x_create_at_address(vl53l0x_handle_t *,i2c_master_bus_handle_t,uint8_t);
esp_err_t vl53l0x_set_address(vl53l0x_handle_t,i2c_master_bus_handle_t,uint8_t);
esp_err_t vl53l0x_read_identity(vl53l0x_handle_t,uint8_t *,uint8_t *);
esp_err_t vl53l0x_init(vl53l0x_handle_t);
esp_err_t vl53l0x_reinitialize(vl53l0x_handle_t,uint32_t);
esp_err_t vl53l0x_get_reference_spads(vl53l0x_handle_t,vl53l0x_ref_spad_calibration_t *);
esp_err_t vl53l0x_perform_ref_spad_management(vl53l0x_handle_t,vl53l0x_ref_spad_calibration_t *);
esp_err_t vl53l0x_perform_ref_calibration(vl53l0x_handle_t,vl53l0x_ref_calibration_t *);
esp_err_t vl53l0x_set_profile(vl53l0x_handle_t,int);
esp_err_t vl53l0x_set_timing_budget(vl53l0x_handle_t,uint32_t);
esp_err_t vl53l0x_set_mode(vl53l0x_handle_t,int);
esp_err_t vl53l0x_clear_interrupt_mask(vl53l0x_handle_t);
esp_err_t vl53l0x_start_measurement(vl53l0x_handle_t);
esp_err_t vl53l0x_get_ready(vl53l0x_handle_t,bool *);
esp_err_t vl53l0x_get_data(vl53l0x_handle_t,vl53l0x_data_t *);
uint32_t vl53l0x_comm_error_count(void);
