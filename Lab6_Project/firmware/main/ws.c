#include "ws.h"

#include <stdio.h>
#include <string.h>

#include "audio.h"
#include "board_config.h"
#include "cJSON.h"
#include "camera.h"
#include "display.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_websocket_client.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "mbedtls/base64.h"

static const char *TAG = "ws";

// 由 app_main.c 实现：拍照并把 JPEG 发给网关
void app_capture_for_vision(void);

static void vision_capture_task(void *arg)
{
    app_capture_for_vision();
    vTaskDelete(NULL);
}

static esp_websocket_client_handle_t s_client;
static volatile bool s_connected;
static volatile bool s_need_hello;
static volatile bool s_tts_active;  // 本轮是否收到过 tts_start
static SemaphoreHandle_t s_tx_lock;
static char s_reply[512];
static char s_json_buf[8192];

static const char *state_up(const char *s)
{
    if (strcmp(s, "listening") == 0) return "LISTENING";
    if (strcmp(s, "thinking") == 0) return "THINKING";
    if (strcmp(s, "speaking") == 0) return "SPEAKING";
    if (strcmp(s, "idle") == 0) return "IDLE";
    return "IDLE";
}

static void error_recover_task(void *arg)
{
    vTaskDelay(pdMS_TO_TICKS(2000));
    display_state("IDLE");
    vTaskDelete(NULL);
}

static void handle_json(const char *json, int len)
{
    cJSON *root = cJSON_ParseWithLength(json, len);
    if (root == NULL) {
        return;
    }
    const cJSON *type = cJSON_GetObjectItem(root, "type");
    if (!cJSON_IsString(type)) {
        cJSON_Delete(root);
        return;
    }
    const char *t = type->valuestring;

    if (strcmp(t, "state") == 0) {
        const cJSON *st = cJSON_GetObjectItem(root, "state");
        if (cJSON_IsString(st)) {
            display_state(state_up(st->valuestring));
        }
    } else if (strcmp(t, "asr") == 0) {
        const cJSON *text = cJSON_GetObjectItem(root, "text");
        if (cJSON_IsString(text)) {
            s_reply[0] = 0;
            display_text(text->valuestring);
        }
    } else if (strcmp(t, "delta") == 0) {
        const cJSON *text = cJSON_GetObjectItem(root, "text");
        if (cJSON_IsString(text)) {
            strncat(s_reply, text->valuestring, sizeof(s_reply) - strlen(s_reply) - 1);
        }
    } else if (strcmp(t, "ready") == 0) {
        const cJSON *mode = cJSON_GetObjectItem(root, "mode");
        const cJSON *ver = cJSON_GetObjectItem(root, "protocol_version");
        char line[48];
        snprintf(line, sizeof(line), "%s / v%s",
                 cJSON_IsString(mode) ? mode->valuestring : "?",
                 cJSON_IsString(ver) ? ver->valuestring : "?");
        display_two("ONLINE", line);
        ESP_LOGI(TAG, "ready: %s", line);
    } else if (strcmp(t, "capture") == 0) {
        // ===== TODO-F1（学生实现）=====
        display_two("CAMERA", "capturing...");
        xTaskCreate(vision_capture_task, "vision_cap", 8192, NULL, 5, NULL);
    } else if (strcmp(t, "tts_start") == 0) {
        s_tts_active = true;
        display_text(s_reply);
        display_state("SPEAKING");
    } else if (strcmp(t, "tts_end") == 0) {
        // 播报音频已发完；设备排空缓冲后由 audio_tx_task 上报 playback_done
        s_tts_active = false;
        display_state("IDLE");
    } else if (strcmp(t, "playback_stop") == 0) {
        audio_flush();
        s_tts_active = false;
        display_state("IDLE");
    } else if (strcmp(t, "image_ack") == 0) {
        const cJSON *bytes = cJSON_GetObjectItem(root, "bytes");
        ESP_LOGI(TAG, "image_ack: %d bytes", cJSON_IsNumber(bytes) ? bytes->valueint : 0);
    } else if (strcmp(t, "pong") == 0) {
        ESP_LOGD(TAG, "pong");
    } else if (strcmp(t, "error") == 0) {
        const cJSON *msg = cJSON_GetObjectItem(root, "message");
        s_tts_active = false;
        display_text(cJSON_IsString(msg) ? msg->valuestring : "server error");
        display_state("ERROR");
        xTaskCreate(error_recover_task, "err_recover", 2048, NULL, 3, NULL);
    }
    cJSON_Delete(root);
}

static void ws_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    esp_websocket_event_data_t *ev = (esp_websocket_event_data_t *)data;
    switch (id) {
    case WEBSOCKET_EVENT_CONNECTED:
        s_connected = true;
        s_need_hello = true;
        display_state("IDLE");
        display_text("ONLINE");
        ESP_LOGI(TAG, "connected");
        break;
    case WEBSOCKET_EVENT_DISCONNECTED:
        s_connected = false;
        s_tts_active = false;
        audio_flush();
        display_state("IDLE");
        display_text("OFFLINE");
        ESP_LOGW(TAG, "disconnected");
        break;
    case WEBSOCKET_EVENT_DATA:
        if (ev->op_code == 0x02 && ev->data_len > 0) {
            audio_play((const uint8_t *)ev->data_ptr, ev->data_len);
        } else if (ev->op_code == 0x01 && ev->data_len > 0) {
            int off = ev->payload_offset;
            if (off == 0) {
                s_json_buf[0] = 0;
            }
            if (off + ev->data_len < (int)sizeof(s_json_buf)) {
                memcpy(s_json_buf + off, ev->data_ptr, ev->data_len);
                s_json_buf[off + ev->data_len] = 0;
            }
            if (off + ev->data_len >= ev->payload_len) {
                handle_json(s_json_buf, ev->payload_len);
            }
        }
        break;
    case WEBSOCKET_EVENT_ERROR:
        ESP_LOGE(TAG, "websocket error");
        break;
    default:
        break;
    }
}

void ws_start(void)
{
    s_tx_lock = xSemaphoreCreateMutex();
    esp_websocket_client_config_t cfg = {
        .uri = CONFIG_LAB5_SERVER_URI,
        .buffer_size = 128 * 1024,
        .task_stack = 8192,
        .reconnect_timeout_ms = 3000,
        .network_timeout_ms = 10000,
    };
    s_client = esp_websocket_client_init(&cfg);
    ESP_ERROR_CHECK(esp_websocket_register_events(s_client, WEBSOCKET_EVENT_ANY, ws_event, NULL));
    ESP_ERROR_CHECK(esp_websocket_client_start(s_client));
    ESP_LOGI(TAG, "connecting to %s", CONFIG_LAB5_SERVER_URI);
}

bool ws_connected(void)
{
    return s_connected;
}

bool ws_tts_active(void)
{
    return s_tts_active;
}

// 以组件内部状态为准：s_connected 只是事件回调的镜像，断链瞬间可能滞后，
// 继续发送会刷出大量 "Websocket client is not connected" 并抢占客户端锁。
static bool can_send(void)
{
    return s_client != NULL && esp_websocket_client_is_connected(s_client);
}

bool ws_take_hello(void)
{
    if (!s_need_hello) {
        return false;
    }
    s_need_hello = false;
    return true;
}

void ws_send_audio(const uint8_t *data, size_t len)
{
    if (!can_send()) {
        return;
    }
    // 麦克风音频统一走发送锁，避免与事件循环里的控制帧/文本帧竞争；
    // 超时则丢弃这一帧，绝不能阻塞 I2S 采集任务。
    if (xSemaphoreTake(s_tx_lock, pdMS_TO_TICKS(20)) != pdTRUE) {
        return;
    }
    esp_websocket_client_send_bin(s_client, (const char *)data, len, pdMS_TO_TICKS(20));
    xSemaphoreGive(s_tx_lock);
}

void ws_send_text(const char *json)
{
    if (!can_send()) {
        return;
    }
    xSemaphoreTake(s_tx_lock, portMAX_DELAY);
    esp_websocket_client_send_text(s_client, json, strlen(json), pdMS_TO_TICKS(2000));
    xSemaphoreGive(s_tx_lock);
}

void ws_send_image(const uint8_t *jpeg, size_t len)
{
    if (!can_send() || len == 0) {
        return;
    }
    size_t b64_len = 0;
    if (mbedtls_base64_encode(NULL, 0, &b64_len, jpeg, len) != 0) {
        return;
    }
    char *b64 = heap_caps_malloc(b64_len + 1, MALLOC_CAP_SPIRAM);
    char *json = heap_caps_malloc(b64_len + 128, MALLOC_CAP_SPIRAM);
    if (b64 == NULL || json == NULL) {
        free(b64);
        free(json);
        ESP_LOGE(TAG, "no memory for image");
        return;
    }
    size_t out = 0;
    mbedtls_base64_encode((unsigned char *)b64, b64_len + 1, &out, jpeg, len);
    int n = snprintf(json, b64_len + 128,
                     "{\"type\":\"image\",\"format\":\"jpeg\",\"data\":\"%s\"}", b64);
    if (n > 0) {
        xSemaphoreTake(s_tx_lock, portMAX_DELAY);
        esp_websocket_client_send_text(s_client, json, n, pdMS_TO_TICKS(5000));
        xSemaphoreGive(s_tx_lock);
        ESP_LOGI(TAG, "image sent: %d bytes jpeg -> %d bytes json", (int)len, n);
    }
    free(b64);
    free(json);
}
