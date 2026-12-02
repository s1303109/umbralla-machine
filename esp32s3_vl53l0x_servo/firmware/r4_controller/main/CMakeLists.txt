set(dashboard_source "lcd_display.c")
set(dashboard_assets "assets")
if(R4_THREE_TOF_MOTOR_TEST)
  # The replacement ESP32 uses the original dashboard and panel settings.
  set(dashboard_source "../../../main/lcd_display.c")
  set(dashboard_assets "../../../main/assets")
endif()

idf_component_register(
  SRCS
    "main.c"
    "r4_control_policy.c"
    "r4_tof_bank.c"
    "${dashboard_source}"
    "expansion_sensors.c"
    "dht11_decode.c"
    "${dashboard_assets}/menu_fonts.c"
  INCLUDE_DIRS "."
  REQUIRES
    vl53l0x_idf
    esp_driver_gpio
    esp_driver_i2c
    esp_driver_rmt
    esp_adc
    esp_psram
    esp_timer
    lvgl
  EMBED_FILES
    "${dashboard_assets}/lvgl_background.rgb565"
    "${dashboard_assets}/lvgl_fan_frames.rgb565"
    "${dashboard_assets}/lvgl_states.rgb565"
)

if(R4_THREE_TOF_MOTOR_TEST)
  target_compile_definitions(${COMPONENT_LIB} PRIVATE R4_THREE_TOF_MOTOR_TEST=1)
endif()
if(R4_TEST_WITH_BLOWER)
  target_compile_definitions(${COMPONENT_LIB} PRIVATE R4_TEST_WITH_BLOWER=1)
endif()
if(R4_TWO_TOF_RELAY_TEST)
  target_compile_definitions(${COMPONENT_LIB} PRIVATE R4_TWO_TOF_RELAY_TEST=1)
endif()
if(R4_J4_ONLY_RELAY_TEST)
  target_compile_definitions(${COMPONENT_LIB} PRIVATE R4_J4_ONLY_RELAY_TEST=1)
endif()
if(R4_J3_ONLY_RELAY_TEST)
  target_compile_definitions(${COMPONENT_LIB} PRIVATE R4_J3_ONLY_RELAY_TEST=1)
endif()
if(R4_J12_ONLY_RELAY_TEST)
  target_compile_definitions(${COMPONENT_LIB} PRIVATE R4_J12_ONLY_RELAY_TEST=1)
endif()
if(R4_J13_ONLY_RELAY_TEST)
  target_compile_definitions(${COMPONENT_LIB} PRIVATE R4_J13_ONLY_RELAY_TEST=1)
endif()
