idf_component_register(
    SRCS "app_main.c" "audio.c" "display.c" "ws.c" "camera.c"
    INCLUDE_DIRS "."
    REQUIRES esp_wifi nvs_flash esp_websocket_client json esp_lcd
             esp_driver_spi esp_driver_i2s esp_driver_i2c esp_driver_gpio
             esp_driver_ledc esp32-camera esp_codec_dev esp_psram mbedtls
)
