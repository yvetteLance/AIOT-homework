#include "display.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "board_config.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_vendor.h"
#include "esp_log.h"
#include "font6x8.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

static const char *TAG = "display";

#define LCD_BAND_ROWS 32

static esp_lcd_panel_handle_t s_panel;
static uint16_t *s_fb;
static char s_state[24] = "BOOT";
static char s_line1[64] = "";
static char s_line2[64] = "";
static SemaphoreHandle_t s_lock;
static volatile bool s_dirty;

// 屏幕中央的摄像头预览窗口（320x240 居中裁剪 240x180）
#define PREVIEW_Y 36
#define PREVIEW_W 240
#define PREVIEW_H 180

static uint8_t *s_preview;  // PREVIEW_W * PREVIEW_H * 2 字节 RGB565
static bool s_has_preview;

#define RGB565(r, g, b) ((uint16_t)(((r) & 0xF8) << 8 | ((g) & 0xFC) << 3 | ((b) & 0xF8) >> 3))
#define COL_BG      RGB565(15, 23, 42)
#define COL_TEXT    RGB565(241, 245, 249)
#define COL_DIM     RGB565(148, 163, 184)
#define COL_IDLE    RGB565(71, 85, 105)
#define COL_LISTEN  RGB565(22, 163, 74)
#define COL_THINK   RGB565(217, 119, 6)
#define COL_SPEAK   RGB565(37, 99, 235)
#define COL_ERR     RGB565(220, 38, 38)

static void sanitize(const char *src, char *dst, size_t dst_len)
{
    size_t j = 0;
    bool last_q = false;
    for (size_t i = 0; src[i] && j + 1 < dst_len; i++) {
        unsigned char c = (unsigned char)src[i];
        if (c < 0x80) {
            dst[j++] = (char)c;
            last_q = false;
        } else if (!last_q) {
            dst[j++] = '?';
            last_q = true;
        }
    }
    dst[j] = 0;
}

static void fill(uint16_t color)
{
    for (int i = 0; i < LCD_WIDTH * LCD_HEIGHT; i++) {
        s_fb[i] = color;
    }
}

static void rect(int x, int y, int w, int h, uint16_t color)
{
    for (int yy = y; yy < y + h && yy < LCD_HEIGHT; yy++) {
        if (yy < 0) continue;
        for (int xx = x; xx < x + w && xx < LCD_WIDTH; xx++) {
            if (xx < 0) continue;
            s_fb[yy * LCD_WIDTH + xx] = color;
        }
    }
}

static void draw_char(int x, int y, char ch, int scale, uint16_t color)
{
    if (ch < 32 || ch > 126) ch = '?';
    const uint8_t *glyph = font6x8[ch - 32];
    for (int row = 0; row < 8; row++) {
        for (int col = 0; col < 6; col++) {
            if (glyph[row] & (1 << (5 - col))) {
                rect(x + col * scale, y + row * scale, scale, scale, color);
            }
        }
    }
}

static void draw_text(int x, int y, const char *text, int scale, uint16_t color)
{
    int cx = x;
    for (const char *p = text; *p; p++) {
        if (cx + 6 * scale > LCD_WIDTH) break;
        draw_char(cx, y, *p, scale, color);
        cx += 7 * scale;
    }
}

static uint16_t color_for_state(const char *s)
{
    if (strcmp(s, "LISTENING") == 0) return COL_LISTEN;
    if (strcmp(s, "THINKING") == 0) return COL_THINK;
    if (strcmp(s, "SPEAKING") == 0) return COL_SPEAK;
    if (strcmp(s, "ERROR") == 0) return COL_ERR;
    return COL_IDLE;
}

static void render(const char *state, const char *line1, const char *line2)
{
    fill(COL_BG);
    uint16_t accent = color_for_state(state);
    rect(0, 0, LCD_WIDTH, 6, accent);

    // 预览窗口：有画面时贴回上一帧，避免每次重绘状态时闪一下黑屏
    if (s_has_preview && s_preview != NULL) {
        memcpy((uint8_t *)s_fb + (size_t)PREVIEW_Y * LCD_WIDTH * 2, s_preview,
               (size_t)PREVIEW_W * PREVIEW_H * 2);
    } else {
        rect(0, PREVIEW_Y, PREVIEW_W, 2, COL_IDLE);
        rect(0, PREVIEW_Y + PREVIEW_H - 2, PREVIEW_W, 2, COL_IDLE);
    }

    char st[24];
    sanitize(state, st, sizeof(st));
    draw_text(12, 12, st, 2, COL_TEXT);

    char l1[64], l2[64];
    sanitize(line1, l1, sizeof(l1));
    sanitize(line2, l2, sizeof(l2));
    draw_text(12, 222, l1, 2, COL_TEXT);
    draw_text(12, 246, l2, 2, COL_DIM);

    draw_text(12, 306, "LAB5  LOCAL  VOICE", 1, COL_DIM);

    // 分条刷新，限制 SPI 单次传输大小，避免占用大量内部 DMA 内存
    for (int y = 0; y < LCD_HEIGHT; y += LCD_BAND_ROWS) {
        int rows = LCD_HEIGHT - y;
        if (rows > LCD_BAND_ROWS) {
            rows = LCD_BAND_ROWS;
        }
        esp_lcd_panel_draw_bitmap(s_panel, 0, y, LCD_WIDTH, y + rows,
                                  s_fb + (size_t)y * LCD_WIDTH);
    }
}

static void display_task(void *arg)
{
    char st[24], l1[64], l2[64];
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(50));
        if (!s_dirty || s_fb == NULL) {
            continue;
        }
        xSemaphoreTake(s_lock, portMAX_DELAY);
        strlcpy(st, s_state, sizeof(st));
        strlcpy(l1, s_line1, sizeof(l1));
        strlcpy(l2, s_line2, sizeof(l2));
        s_dirty = false;
        render(st, l1, l2);
        xSemaphoreGive(s_lock);
    }
}

static void mark_dirty(void)
{
    if (s_lock == NULL) {
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_dirty = true;
    xSemaphoreGive(s_lock);
}

void display_init(void)
{
    // GPIO39~42 同时是 JTAG 引脚；先复位 IO_MUX，确保 GPIO39/40/41/42
    // 被下面的 SPI/背光配置真正接管，而不是停留在 JTAG 复用功能。
    gpio_reset_pin(LCD_DC_PIN);
    gpio_reset_pin(LCD_CS_PIN);
    gpio_reset_pin(LCD_MOSI_PIN);
    gpio_reset_pin(LCD_CLK_PIN);
    gpio_reset_pin(LCD_BL_PIN);
    gpio_reset_pin(GPIO_NUM_47);

    gpio_config_t bl = {
        .pin_bit_mask = (1ULL << LCD_BL_PIN) | (1ULL << GPIO_NUM_47),
        .mode = GPIO_MODE_OUTPUT,
    };
    ESP_ERROR_CHECK(gpio_config(&bl));
    gpio_set_level(LCD_BL_PIN, 0);  // 低电平点亮
    gpio_set_level(GPIO_NUM_47, 1); // 与官方板级代码的初始状态保持一致

    spi_bus_config_t buscfg = {};
    buscfg.mosi_io_num = LCD_MOSI_PIN;
    buscfg.miso_io_num = GPIO_NUM_NC;
    buscfg.sclk_io_num = LCD_CLK_PIN;
    buscfg.quadwp_io_num = GPIO_NUM_NC;
    buscfg.quadhd_io_num = GPIO_NUM_NC;
    buscfg.max_transfer_sz = LCD_WIDTH * LCD_BAND_ROWS * sizeof(uint16_t);
    ESP_ERROR_CHECK(spi_bus_initialize(SPI3_HOST, &buscfg, SPI_DMA_CH_AUTO));

    esp_lcd_panel_io_handle_t io = NULL;
    esp_lcd_panel_io_spi_config_t io_cfg = {};
    io_cfg.cs_gpio_num = LCD_CS_PIN;
    io_cfg.dc_gpio_num = LCD_DC_PIN;
    io_cfg.spi_mode = 0;
    io_cfg.pclk_hz = 40 * 1000 * 1000;
    io_cfg.trans_queue_depth = 10;
    io_cfg.lcd_cmd_bits = 8;
    io_cfg.lcd_param_bits = 8;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(SPI3_HOST, &io_cfg, &io));

    esp_lcd_panel_dev_config_t panel_cfg = {};
    panel_cfg.reset_gpio_num = LCD_RST_PIN;
    panel_cfg.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB;
    panel_cfg.bits_per_pixel = 16;
    ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(io, &panel_cfg, &s_panel));
    esp_lcd_panel_reset(s_panel);
    esp_lcd_panel_init(s_panel);
    // IDF v5.5 的 ST7789 init 只退出睡眠，不会自动发送 DISPON。
    ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(s_panel, true));
    esp_lcd_panel_invert_color(s_panel, true);
    esp_lcd_panel_swap_xy(s_panel, false);
    esp_lcd_panel_mirror(s_panel, false, false);

    s_fb = heap_caps_malloc(LCD_WIDTH * LCD_HEIGHT * sizeof(uint16_t), MALLOC_CAP_SPIRAM);
    if (s_fb == NULL) {
        ESP_LOGE(TAG, "framebuffer alloc failed");
        return;
    }
    s_lock = xSemaphoreCreateMutex();
    s_preview = heap_caps_malloc((size_t)PREVIEW_W * PREVIEW_H * 2, MALLOC_CAP_SPIRAM);
    if (s_preview == NULL) {
        ESP_LOGW(TAG, "preview buffer alloc failed");
    }
    render(s_state, s_line1, s_line2);
    xTaskCreate(display_task, "display", 4096, NULL, 3, NULL);
    ESP_LOGI(TAG, "LCD ready %dx%d", LCD_WIDTH, LCD_HEIGHT);
}

void display_state(const char *state_en)
{
    if (s_lock == NULL) return;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    strlcpy(s_state, state_en, sizeof(s_state));
    xSemaphoreGive(s_lock);
    mark_dirty();
}

void display_text(const char *text)
{
    if (s_lock == NULL) return;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    strlcpy(s_line1, text ? text : "", sizeof(s_line1));
    xSemaphoreGive(s_lock);
    mark_dirty();
}

void display_two(const char *line1, const char *line2)
{
    if (s_lock == NULL) return;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    strlcpy(s_line1, line1 ? line1 : "", sizeof(s_line1));
    strlcpy(s_line2, line2 ? line2 : "", sizeof(s_line2));
    xSemaphoreGive(s_lock);
    mark_dirty();
}

void display_preview_frame(const void *rgb565, int width, int height)
{
    if (s_lock == NULL || s_fb == NULL || s_preview == NULL || rgb565 == NULL) {
        return;
    }
    if (width < PREVIEW_W || height < PREVIEW_H) {
        return;
    }
    // 居中裁剪，不做缩放，保证预览清晰且开销最小
    const int cx = (width - PREVIEW_W) / 2;
    const int cy = (height - PREVIEW_H) / 2;
    const uint8_t *src = (const uint8_t *)rgb565;

    xSemaphoreTake(s_lock, portMAX_DELAY);
    for (int y = 0; y < PREVIEW_H; y++) {
        const uint8_t *row = src + ((size_t)(cy + y) * width + cx) * 2;
        memcpy(s_preview + (size_t)y * PREVIEW_W * 2, row, (size_t)PREVIEW_W * 2);
    }
    // 按原始字节写入帧缓冲：面板收到的就是摄像头的 RGB565 字节流
    memcpy((uint8_t *)s_fb + (size_t)PREVIEW_Y * LCD_WIDTH * 2, s_preview,
           (size_t)PREVIEW_W * PREVIEW_H * 2);
    s_has_preview = true;
    esp_lcd_panel_draw_bitmap(s_panel, 0, PREVIEW_Y, PREVIEW_W, PREVIEW_Y + PREVIEW_H,
                              s_fb + (size_t)PREVIEW_Y * LCD_WIDTH);
    xSemaphoreGive(s_lock);
}
