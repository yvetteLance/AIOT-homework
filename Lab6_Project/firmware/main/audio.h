#pragma once

#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

esp_err_t audio_init(void);

int audio_read(void *buf, size_t len);            // 阻塞读取麦克风 PCM（16 kHz/16 bit/单声道）
int audio_write(const void *buf, size_t len);     // 写入播放缓冲（内部环形缓冲）
int audio_fetch(void *buf, size_t len, int timeout_ms);  // 从播放缓冲取数据

void audio_play(const uint8_t *data, size_t len); // 追加 TTS PCM
void audio_flush(void);                           // 打断时清空播放缓冲
