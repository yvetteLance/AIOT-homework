#include "audio.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "board_config.h"
#include "driver/i2c_master.h"
#include "driver/i2s_std.h"
#include "esp_codec_dev.h"
#include "esp_codec_dev_defaults.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/stream_buffer.h"

static const char *TAG = "audio";

static i2s_chan_handle_t s_tx;
static i2s_chan_handle_t s_rx;
static esp_codec_dev_handle_t s_out;
static esp_codec_dev_handle_t s_in;
static const audio_codec_ctrl_if_t *s_ctrl_if;
static StreamBufferHandle_t s_pb;

#define PB_SIZE (64 * 1024)  // 约 2 秒 16 kHz/16 bit 单声道

static void audio_dump_regs(void);
static double audio_measure_rms(void);
int audio_read(void *buf, size_t len);

static void create_duplex_channels(void)
{
    i2s_chan_config_t chan_cfg = {
        .id = I2S_NUM_0,
        .role = I2S_ROLE_MASTER,
        .dma_desc_num = 4,
        .dma_frame_num = 240,
        .auto_clear_after_cb = true,
        .auto_clear_before_cb = false,
        .intr_priority = 0,
    };
    ESP_ERROR_CHECK(i2s_new_channel(&chan_cfg, &s_tx, &s_rx));

    i2s_std_config_t std_cfg = {
        .clk_cfg = {
            .sample_rate_hz = SAMPLE_RATE,
            .clk_src = I2S_CLK_SRC_DEFAULT,
            .ext_clk_freq_hz = 0,
            .mclk_multiple = I2S_MCLK_MULTIPLE_256,
        },
        .slot_cfg = {
            .data_bit_width = I2S_DATA_BIT_WIDTH_16BIT,
            .slot_bit_width = I2S_SLOT_BIT_WIDTH_AUTO,
            .slot_mode = I2S_SLOT_MODE_STEREO,
            .slot_mask = I2S_STD_SLOT_BOTH,
            .ws_width = I2S_DATA_BIT_WIDTH_16BIT,
            .ws_pol = false,
            .bit_shift = true,
            .left_align = true,
            .big_endian = false,
            .bit_order_lsb = false,
        },
        .gpio_cfg = {
            .mclk = AUDIO_I2S_MCLK,
            .bclk = AUDIO_I2S_BCLK,
            .ws = AUDIO_I2S_WS,
            .dout = AUDIO_I2S_DOUT,
            .din = AUDIO_I2S_DIN,
            .invert_flags = {.mclk_inv = false, .bclk_inv = false, .ws_inv = false},
        },
    };
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_tx, &std_cfg));
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_rx, &std_cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(s_tx));
    ESP_ERROR_CHECK(i2s_channel_enable(s_rx));
}

esp_err_t audio_init(void)
{
    i2c_master_bus_config_t bus_cfg = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = AUDIO_I2C_SDA,
        .scl_io_num = AUDIO_I2C_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    i2c_master_bus_handle_t i2c_bus = NULL;
    ESP_ERROR_CHECK(i2c_new_master_bus(&bus_cfg, &i2c_bus));

    create_duplex_channels();

    audio_codec_i2s_cfg_t i2s_cfg = {
        .port = I2S_NUM_0,
        .rx_handle = s_rx,
        .tx_handle = s_tx,
    };
    const audio_codec_data_if_t *data_if = audio_codec_new_i2s_data(&i2s_cfg);
    if (data_if == NULL) {
        ESP_LOGE(TAG, "audio_codec_new_i2s_data failed");
        return ESP_FAIL;
    }

    audio_codec_i2c_cfg_t i2c_cfg = {
        .port = I2C_NUM_0,
        .addr = ES8388_CODEC_DEFAULT_ADDR,
        .bus_handle = i2c_bus,
    };
    const audio_codec_ctrl_if_t *ctrl_if = audio_codec_new_i2c_ctrl(&i2c_cfg);
    const audio_codec_gpio_if_t *gpio_if = audio_codec_new_gpio();
    if (ctrl_if == NULL || gpio_if == NULL) {
        ESP_LOGE(TAG, "ctrl_if=%p gpio_if=%p", ctrl_if, gpio_if);
        return ESP_FAIL;
    }
    s_ctrl_if = ctrl_if;

    es8388_codec_cfg_t es_cfg = {
        .ctrl_if = ctrl_if,
        .gpio_if = gpio_if,
        .codec_mode = ESP_CODEC_DEV_WORK_MODE_BOTH,
        .master_mode = true,
        .pa_pin = AUDIO_PA_PIN,
        .pa_reverted = false,
        .hw_gain = {.pa_voltage = 5.0, .codec_dac_voltage = 3.3},
    };
    const audio_codec_if_t *codec_if = es8388_codec_new(&es_cfg);
    if (codec_if == NULL) {
        ESP_LOGE(TAG, "es8388_codec_new failed");
        return ESP_FAIL;
    }

    esp_codec_dev_cfg_t out_cfg = {
        .dev_type = ESP_CODEC_DEV_TYPE_OUT,
        .codec_if = codec_if,
        .data_if = data_if,
    };
    esp_codec_dev_cfg_t in_cfg = {
        .dev_type = ESP_CODEC_DEV_TYPE_IN,
        .codec_if = codec_if,
        .data_if = data_if,
    };
    s_out = esp_codec_dev_new(&out_cfg);
    s_in = esp_codec_dev_new(&in_cfg);
    if (s_out == NULL || s_in == NULL) {
        ESP_LOGE(TAG, "esp_codec_dev_new failed out=%p in=%p", s_out, s_in);
        return ESP_FAIL;
    }
    esp_codec_set_disable_when_closed(s_out, false);
    esp_codec_set_disable_when_closed(s_in, false);

    esp_codec_dev_sample_info_t out_fs = {
        .bits_per_sample = 16,
        .channel = 1,
        .channel_mask = 0,
        .sample_rate = SAMPLE_RATE,
        .mclk_multiple = 0,
    };
    ESP_ERROR_CHECK(esp_codec_dev_open(s_out, &out_fs));
    ESP_ERROR_CHECK(esp_codec_dev_set_out_vol(s_out, 70));

    // 与官方 zhengchen-minicam 一致：HP_L/HP_R/SPK_L/SPK_R 模拟音量设为 0dB。
    // ES8388 上电默认约 -45dB，只设 codec_dev 数字音量可能仍然几乎无声。
    if (s_ctrl_if != NULL) {
        uint8_t reg_val = 30;
        const uint8_t regs[] = {46, 47, 48, 49};
        for (size_t i = 0; i < sizeof(regs); i++) {
            int ret = s_ctrl_if->write_reg(s_ctrl_if, regs[i], 1, &reg_val, 1);
            ESP_LOGI(TAG, "ES8388 reg %u <- 30 ret=%d", regs[i], ret);
        }
    }

    esp_codec_dev_sample_info_t in_fs = {
        .bits_per_sample = 16,
        .channel = 1,
        .channel_mask = ESP_CODEC_DEV_MAKE_CHANNEL_MASK(0),
        .sample_rate = SAMPLE_RATE,
        .mclk_multiple = 0,
    };
    ESP_ERROR_CHECK(esp_codec_dev_open(s_in, &in_fs));
    // 与官方 zhengchen-minicam 一致：ES8388 输入 PGA 上限为 24 dB，
    // 设置更高会写入非法增益，偶发导致 ADC 输出满幅噪声。
    esp_err_t gain_ret = esp_codec_dev_set_in_gain(s_in, 24.0);
    if (gain_ret != ESP_OK) {
        ESP_LOGW(TAG, "set_in_gain failed: %d", (int)gain_ret);
    }

    uint8_t *pb_mem = heap_caps_malloc(PB_SIZE, MALLOC_CAP_SPIRAM);
    if (pb_mem == NULL) {
        ESP_LOGE(TAG, "playback buffer alloc failed in PSRAM");
        return ESP_FAIL;
    }
    static StaticStreamBuffer_t pb_struct;
    s_pb = xStreamBufferCreateStatic(PB_SIZE, 640, pb_mem, &pb_struct);
    if (s_pb == NULL) {
        ESP_LOGE(TAG, "stream buffer create failed, free heap=%u psram=%u",
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
        return ESP_FAIL;
    }
    audio_dump_regs();
    // 正常底噪 < 500；出现数千级 RMS 说明 ADC 进入异常状态，重开 Codec 恢复
    double rms = audio_measure_rms();
    for (int attempt = 1; attempt <= 3 && rms > 3000; attempt++) {
        ESP_LOGW(TAG, "boot mic noise rms=%.0f, re-init codec (attempt %d)", rms, attempt);
        esp_codec_dev_close(s_in);
        esp_codec_dev_open(s_in, &in_fs);
        esp_codec_dev_set_in_gain(s_in, 24.0f);
        rms = audio_measure_rms();
    }
    ESP_LOGI(TAG, "boot mic rms=%.0f", rms);
    ESP_LOGI(TAG, "audio ready: %d Hz mono, playback buffer %d KB", SAMPLE_RATE, PB_SIZE / 1024);
    return ESP_OK;
}

int audio_read(void *buf, size_t len)
{
    if (s_in == NULL) {
        return -1;
    }
    esp_err_t ret = esp_codec_dev_read(s_in, buf, len);
    return ret == ESP_OK ? (int)len : -1;
}

int audio_write(const void *buf, size_t len)
{
    if (s_out == NULL) {
        return -1;
    }
    esp_err_t ret = esp_codec_dev_write(s_out, buf, len);
    return ret == ESP_OK ? (int)len : -1;
}

void audio_play(const uint8_t *data, size_t len)
{
    if (s_pb == NULL || len == 0) {
        return;
    }
    static bool first = true;
    if (first) {
        first = false;
        ESP_LOGI(TAG, "first下行 PCM: %u bytes", (unsigned)len);
    }
    size_t sent = xStreamBufferSend(s_pb, data, len, pdMS_TO_TICKS(20));
    if (sent < len) {
        ESP_LOGW(TAG, "playback buffer full, dropped %u bytes", (unsigned)(len - sent));
    }
}

int audio_fetch(void *buf, size_t len, int timeout_ms)
{
    if (s_pb == NULL) {
        return -1;
    }
    return (int)xStreamBufferReceive(s_pb, buf, len, pdMS_TO_TICKS(timeout_ms));
}

void audio_flush(void)
{
    if (s_pb != NULL) {
        xStreamBufferReset(s_pb);
    }
}

static double audio_measure_rms(void)
{
    uint8_t buf[640];
    double sum = 0;
    int frames = 0;
    for (int i = 0; i < 25; i++) {
        if (audio_read(buf, sizeof(buf)) < 0) {
            break;
        }
        const int16_t *pcm = (const int16_t *)buf;
        for (size_t j = 0; j < sizeof(buf) / sizeof(int16_t); j++) {
            sum += (double)pcm[j] * pcm[j];
        }
        frames += sizeof(buf) / sizeof(int16_t);
    }
    return frames > 0 ? sqrt(sum / frames) : -1;
}

static void audio_dump_regs(void)
{
    if (s_ctrl_if == NULL) {
        return;
    }
    char line[3 * 24 + 1];
    int off = 0;
    for (uint8_t reg = 0; reg <= 0x17 && off < (int)sizeof(line) - 4; reg++) {
        uint8_t val = 0;
        if (s_ctrl_if->read_reg(s_ctrl_if, reg, 1, &val, 1) == ESP_CODEC_DEV_OK) {
            off += snprintf(line + off, sizeof(line) - off, "%02x:%02x ", reg, val);
        }
    }
    line[off] = 0;
    ESP_LOGI(TAG, "ES8388 regs: %s", line);
}
