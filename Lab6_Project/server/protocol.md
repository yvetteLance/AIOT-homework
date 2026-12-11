# Lab5 语音网关协议（v1.1）

传输：WebSocket（默认 `ws://<PC-IP>:8765`）。
- **文本帧**：UTF-8 JSON，控制与事件。
- **二进制帧**：音频裸流。
  - 上行：16 kHz / 16 bit / 单声道 PCM（小端），由设备麦克风连续发送。
  - 下行：16 kHz / 16 bit / 单声道 PCM（小端），由网关在 `tts_start` 之后发送。

**版本**：设备在 `hello.version` 声明协议版本，缺省视为 `1.0`；网关在 `ready.protocol_version` 回带自身版本。
网关对 `1.0` 设备**不下发 `capture`**，命中视觉意图时降级为纯文本回答（保证旧固件可用）。

## 设备 → 网关

| 类型 | 示例 | 说明 |
|---|---|---|
| `hello` | `{"type":"hello","device":"esp32s3","deviceId":"esp32s3-3cdc75fdadac","secret":"","version":"1.1","sample_rate":16000}` | 连接后第一条；`deviceId` 缺省回退为 `device@IP` |
| 二进制 | 640 B / 20 ms | 连续麦克风 PCM；服务端自动断句 |
| `start` | `{"type":"start"}` | 可选：按住说话（PTT）开始 |
| `end` | `{"type":"end"}` | 可选：PTT 结束，立即取回剩余识别文本 |
| `text` | `{"type":"text","text":"你好"}` | 直接文本提问（调试/无麦场景） |
| `image` | `{"type":"image","format":"jpeg","data":"<base64>"}` | 附带图片，本轮问题走视觉模型 |
| `abort` | `{"type":"abort"}` | 设备主动打断（短按 BOOT），停止播报 |
| `playback_done` | `{"type":"playback_done"}` | 设备播放缓冲已排空，网关可立即恢复监听 |
| `ping` | `{"type":"ping"}` | 心跳 |

## 网关 → 设备

| 类型 | 示例 | 说明 |
|---|---|---|
| `ready` | `{"type":"ready","sample_rate":16000,"mode":"real","protocol_version":"1.1"}` | 握手成功 |
| `state` | `{"type":"state","state":"listening"}` | `idle / listening / thinking / speaking` |
| `asr` | `{"type":"asr","text":"今天天气","final":true}` | 识别结果（整句） |
| `capture` | `{"type":"capture"}` | 语音含视觉意图时请求设备拍照（仅 1.1 设备） |
| `delta` | `{"type":"delta","text":"今天"}` | LLM 流式增量，用于屏显 |
| `tts_start` | `{"type":"tts_start","format":"pcm_s16le","sample_rate":16000}` | 随后是二进制 PCM |
| 二进制 | 3200 B / 100 ms | TTS 音频块 |
| `tts_end` | `{"type":"tts_end"}` | 本轮播报结束；设备播完缓冲后回 `playback_done` |
| `playback_stop` | `{"type":"playback_stop"}` | 打断：设备立即清空播放缓冲 |
| `image_ack` | `{"type":"image_ack","bytes":24567}` | 图片已接收 |
| `pong` | `{"type":"pong"}` | 心跳应答 |
| `error` | `{"type":"error","message":"..."}` | 错误 |

## 鉴权与设备身份

- `server.allowed_devices` 非空时，按来源 IP 白名单拒绝连接；
- `server.shared_secret` 非空时，校验 `hello.secret`；
- `hello.deviceId` 是设备的稳定身份（固件用 MAC 生成 `esp32s3-<mac6>`），网关日志与指标按它区分设备。

## 半双工与打断

1. 设备**持续上传**麦克风 PCM；网关处于 `thinking / speaking` 时**丢弃上行帧**，避免外放回声被当成新问题。
2. 设备播完缓冲后发送 `playback_done`，网关立即恢复监听；该事件丢失时网关有 8 秒兜底超时。
3. 打断由**设备发起**：短按 BOOT 发送 `abort`，网关取消当前 LLM/TTS 任务并下发 `playback_stop`，设备清空播放缓冲，状态回 `idle`。
4. 设备端没有软件 AEC，因此不做「播报中检测人声自动打断」。量产方案应启用 ES8388 参考回采 + 服务端 AEC。

## 视觉触发

识别文本命中 `vision.hints`（配置项）且本轮没有图片时，网关下发 `capture` 并等待 `image`；10 秒超时则降级为纯文本回答。

## 时延预算（sherpa 流式 ASR，参考）

| 环节 | 目标 |
|---|---|
| 流式断句 | 已有文字后静音 0.8 s（`asr.rule2_silence`）；无文字时 2.4 s |
| ASR 出字 | 边说边解码，句末即出 |
| LLM 首 token | < 400 ms（Qwen3-1.7B，局域网） |
| TTS 首包 | < 400 ms（Piper 单句） |
| **首字可听** | **约 1.2 ~ 2.0 s** |
