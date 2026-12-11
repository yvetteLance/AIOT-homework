#include "camera.h"

#include "board_config.h"
#include "driver/i2c_types.h"
#include "driver/ledc.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

static const char *TAG = "camera";
static SemaphoreHandle_t s_lock;

esp_err_t camera_init(void)
{
    vTaskDelay(pdMS_TO_TICKS(1500));  // 等摄像头电源稳定

    camera_config_t cfg = {};
    cfg.ledc_channel = LEDC_CHANNEL_2;
    cfg.ledc_timer = LEDC_TIMER_2;
    cfg.pin_d0 = CAM_D0;
    cfg.pin_d1 = CAM_D1;
    cfg.pin_d2 = CAM_D2;
    cfg.pin_d3 = CAM_D3;
    cfg.pin_d4 = CAM_D4;
    cfg.pin_d5 = CAM_D5;
    cfg.pin_d6 = CAM_D6;
    cfg.pin_d7 = CAM_D7;
    cfg.pin_xclk = CAM_XCLK;
    cfg.pin_pclk = CAM_PCLK;
    cfg.pin_vsync = CAM_VSYNC;
    cfg.pin_href = CAM_HREF;
    cfg.pin_sccb_sda = -1;
    cfg.pin_sccb_scl = -1;
    cfg.sccb_i2c_port = I2C_NUM_0;
    cfg.pin_pwdn = -1;
    cfg.pin_reset = -1;
    cfg.xclk_freq_hz = 20000000;
    // GC0308 不支持 JPEG 输出，改为 RGB565 采集后再由 frame2jpg 编码
    cfg.pixel_format = PIXFORMAT_RGB565;
    cfg.frame_size = FRAMESIZE_QVGA;
    cfg.jpeg_quality = 12;
    cfg.fb_count = 2;
    cfg.fb_location = CAMERA_FB_IN_PSRAM;
    cfg.grab_mode = CAMERA_GRAB_LATEST;

    esp_err_t err = esp_camera_init(&cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "camera init failed: %s", esp_err_to_name(err));
        return err;
    }
    ESP_LOGI(TAG, "camera ready (RGB565 QVGA)");
    s_lock = xSemaphoreCreateMutex();
    return ESP_OK;
}

camera_fb_t *camera_grab(void)
{
    // 预览与拍照共用同一摄像头，串行访问
    if (s_lock == NULL || xSemaphoreTake(s_lock, pdMS_TO_TICKS(3000)) != pdTRUE) {
        return NULL;
    }
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb == NULL) {
        xSemaphoreGive(s_lock);
    }
    return fb;
}

void camera_release(camera_fb_t *fb)
{
    if (fb == NULL) {
        return;
    }
    esp_camera_fb_return(fb);
    if (s_lock != NULL) {
        xSemaphoreGive(s_lock);
    }
}
