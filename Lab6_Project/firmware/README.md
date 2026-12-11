# Lab5 ESP32-S3 参考固件

把「征辰视觉 mini（WiFi 版，2.0" 屏）」当作本地语音网关的输入/输出终端：
ES8388 麦克风 → WebSocket → PC 网关；PC 网关 TTS → WebSocket → ES8388 喇叭；屏幕显示状态与文本。

## 1. 硬件与引脚（取自官方 zhengchen-minicam 板级配置）

| 功能 | 引脚 |
|---|---|
| ES8388 I²C | SDA IO1 / SCL IO2，地址 0x10 |
| I²S | MCLK 38 / BCLK 14 / WS 13 / DIN 12（ADC）/ DOUT 45（DAC） |
| LCD ST7789 | MOSI 41 / CLK 46 / DC 39 / CS 40 / BL 42，240×320，SPI3，40 MHz |
| 摄像头 | D0~D7 = 7/43/5/6/8/44/10/15，XCLK 17，PCLK 16，VSYNC 21，HREF 18 |
| 按键 | BOOT IO11（低有效） |
| 状态灯 | IO48 |

## 2. 编译与烧录

要求：**ESP-IDF 5.5.6**（已验证）。

```powershell
cd lab5\firmware
idf.py set-target esp32s3
idf.py menuconfig      # Lab5 Voice -> WiFi SSID / Password / 网关 ws://<PC-IP>:8765
idf.py build flash monitor
```

`sdkconfig.defaults` 已开启 16 MB Flash、8 MB Octal PSRAM。

首次构建会从组件仓库拉取 `esp_codec_dev` 与 `esp32-camera`。

## 3. 运行逻辑

- 上电：初始化 LCD → ES8388 → 摄像头（失败不阻塞）→ 连 WiFi → 连接网关。
- `audio_rx_task`：每 20 ms 读 640 B PCM，连上就持续上传；网关在 thinking / speaking 期间会丢弃这些帧（半双工）。
- `audio_tx_task`：从 64 KB 播放环形缓冲取 PCM 写 ES8388。
- WebSocket 事件：
  - `state` → 屏显 IDLE/LISTENING/THINKING/SPEAKING
  - `asr` → 屏显识别结果
  - `delta` → 累积回复文本
  - `tts_start` → 屏显回复，开始播放二进制 PCM
  - `playback_stop` → 清空播放缓冲（打断）
- 按键：短按发送 `{"type":"abort"}`；长按 >800 ms 拍照并发送 `{"type":"image"}` + 文本提问。

## 4. 已知限制（实验课需说明）

1. **未启用 AEC**：外放声音可能被麦克风回采；当前采用半双工（网关在播报期间丢弃上行帧），不做人声自动打断。量产应启用 ES8388 参考回采 + 服务端 AEC。
2. **LCD 只显示 ASCII**：内置 6×8 字体，中文显示为 `?`；量产可换 LVGL + 中文字库。
3. 摄像头与屏幕同面：拍照识物时看不到屏幕，适合“举卡拍照”或自拍。
4. 图片以 base64 放在单条 JSON 中，VGA JPEG 约 30~60 KB，Base64 后约 40~80 KB，已把 WebSocket 缓冲设为 128 KB。
5. 本目录是**参考实现**：若你的 IDF 小版本 API 有差异，按编译错误微调（主要集中在 `esp_lcd` / `esp_codec_dev`）。

## 5. 验收现象

- 串口出现 `got ip` / `connected`；
- OLED/LCD 显示 `ONLINE` 与 `IDLE`；
- 对麦克风说话 → `LISTENING` → `THINKING` → 屏显识别文本 → `SPEAKING` 并出声；
- 短按 BOOT 打断 → 立即静音并回到 `IDLE`；
- 长按 BOOT → `CAMERA capturing...` → 网关返回图片描述。
