# Lab 7 APP 服务端接口契约（8776 REST + /ws/asr；8775 ESP32）

- 音频格式：`16 kHz / 16 bit / 单声道 PCM（s16le）`，帧长 `640 字节（20 ms）`。
- 错误体：`{"error": "原因", "code": 400 | 404 | 500}`。

## 接口列表
1. `GET /api/health`：返回模式、ASR/TTS 引擎、协议版本、`device_port (8775)`、`app_port (8776)`、`connected_devices`、`uptime`。
2. `POST /api/asr[?format=wav]`：接收裸 PCM 或 WAV，返回 `{text, ms, audio_ms, rtf, bytes, engine}`。
3. `WS /ws/asr`：客户端发 `{"type":"start","sample_rate":16000}` -> 服务端回 `ready` -> 二进制 `640B` PCM 帧 -> 服务端推送 `partial` / `segment` -> 客户端发 `{"type":"stop"}` -> 服务端回 `final`（`{text, ms, audio_ms, rtf, bytes}`）。
4. `POST /api/tts[?format=json]`：请求 `{"text":"...","rate":1.0}`。默认返回 `application/octet-stream`（`16kHz PCM`）+ 响应头 `X-TTS-First-Ms / X-TTS-Ms / X-Audio-Ms / X-RTF / X-Engine`；`?format=json` 返回 `{first_ms, total_ms, audio_ms, rtf, engine, bytes, pcm_b64}`。
5. `POST /api/meeting/summarize`：请求 `{title, transcript, asr_engine, duration_ms}`，返回 `{id, title, summary, decisions, actions, keywords, ms, degraded, asr_engine, created_at}` 并落库 `meetings`。
6. `POST /api/translate`：请求 `{text, target?, asr_engine}`，自动检测中/英文（CJK 占比 > 20% 判为 `zh`），返回 `{id, source_lang, target_lang, source_text, target_text, same_language, ms, asr_engine, created_at}` 并落库 `translations`。
7. `POST /api/lifelog/parse`：请求 `{text, asr_engine}`，分类强制落在 `工作/学习/健康/家庭/财务/旅行/其他` 内，`tags`/`actions` 保证为数组，返回结果并落库 `lifelogs`。
8. `GET/DELETE /api/{meetings,translations,lifelogs}[/{id}]` 与 `GET /api/lifelogs/stats`。
9. `GET /api/bench/corpus`、`GET /api/bench/corpus/{id}.wav`、`POST /api/bench/submit`、`GET /api/bench/report[?format=html|csv|json]`。
10. `POST /api/device/say`：请求 `{text, deviceId?}`，复用第 6 课 WS `8775` 向在线 ESP32 推播，无设备连接时返回 `{ok:true, delivered:0, devices:[]}`。
