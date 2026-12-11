#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

void ws_start(void);
bool ws_connected(void);
bool ws_take_hello(void);
// 本轮是否收到过 tts_start（用于决定播放排空后是否上报 playback_done）
bool ws_tts_active(void);
void ws_send_audio(const uint8_t *data, size_t len);
void ws_send_text(const char *json);
void ws_send_image(const uint8_t *jpeg, size_t len);
