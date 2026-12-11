#pragma once

// 极简状态屏：不依赖 LVGL，直接用 ST7789 帧缓冲绘制
// 注意：内置 6x8 字体仅支持 ASCII；中文会显示为 '?'，量产请接 LVGL 中文字库。

void display_init(void);
void display_state(const char *state_en);       // IDLE / LISTENING / THINKING / SPEAKING
void display_text(const char *text);            // 底部文本（ASR / 回复）
void display_two(const char *line1, const char *line2);
void display_preview_frame(const void *rgb565, int width, int height);  // 中央预览一帧
