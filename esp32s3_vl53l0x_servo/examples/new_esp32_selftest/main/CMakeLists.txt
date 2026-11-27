idf_component_register(SRCS "selftest.c" INCLUDE_DIRS "."
    REQUIRES esp_driver_gpio esp_timer spi_flash esp_partition app_update
             esp_app_format esp_psram esp_hw_support heap)
