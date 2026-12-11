# Lab 5 学生版骨架代码

这是配套《Lab 5 ESP32 大模型基础实验》的学生版工程：硬件驱动、通信框架和语音链路都已搭好，
但**核心逻辑留了 7 个 TODO**（服务端 4 个、固件 3 个），需要你补全后才能完成完整验收。

> 完整参考实现不随本目录发放；遇到问题时先看日志和 `server/protocol.md`，再向教师确认。

## 1. 目录

```
starter/
├─ config.yaml          # 参数配置（模型路径、端口、断句规则、vision.hints）
├─ requirements.txt
├─ server/              # 网关与模型调用
│  ├─ gateway.py        # ★ 需要修改：TODO-S4（接入与消息分发）
│  ├─ session.py        # ★ 需要修改：TODO-S1、TODO-S2（状态机与麦克风帧）
│  ├─ dialog.py         # ★ 需要修改：TODO-S3（视觉意图 / LLM / TTS）
│  ├─ protocol.py       # 已提供：协议常量与握手校验
│  ├─ asr.py / asr_sherpa.py / vad.py / tts.py / llm.py   # 已提供
│  └─ protocol.md       # 协议（v1.1）
├─ firmware/            # ESP-IDF 工程
│  ├─ main/app_main.c   # ★ 需要修改：TODO-F2、TODO-F3
│  ├─ main/ws.c         # ★ 需要修改：TODO-F1
│  └─ main/ 其他驱动     # 已提供，不需要改
└─ tools/client_sim.py  # PC 模拟设备，便于不开板子调试
```

## 2. 未改 TODO 也能先跑通的链路（mock 模式）

```powershell
cd <本目录>
python -m pip install -r requirements.txt
python server/gateway.py --mock

# 另开一个终端
python tools/client_sim.py --text "请用一句话介绍你自己"
```

`--mock` 不加载任何模型，用内置模拟 ASR/TTS，可以先确认 WebSocket、状态机、音频下发是否正常。
注意：`--wav`（模拟麦克风）依赖 TODO-S2，未完成前不会断句。

## 3. TODO 清单

### 服务端

| 编号 | 位置 | 目标 | 对应协议消息 | 可观测日志行 | 验收现象 |
|---|---|---|---|---|---|
| TODO-S1 | `session.py` `Conn.set_state` | 进入 thinking / speaking 时重置流式识别上下文 | 网关→设备 `state` | `state idle -> thinking` | 播报后不会把喇叭声当成新一句话 |
| TODO-S2 | `session.py` `Conn._on_frame` | 每帧送识别；断句时切 listening 并 `start_process(text)` | 设备→网关 二进制 PCM | `流式断句: …`、`evt=asr` | 日志出现“流式断句: …”，设备开始回答 |
| TODO-S3 | `dialog.py` `process_turn` | 判断视觉意图，下发 `capture` 并等待图片 | 网关→设备 `capture`；设备→网关 `image` | `evt=capture result=ok/timeout` | 说“看看这是什么”会触发拍照 |
| TODO-S4 | `gateway.py` `handle()` 的 `end` 分支 | 手动模式结束时 `await asr.flush()` 取剩余文本 | 设备→网关 `end` | `evt=asr` | 按住说话松开后能触发一次问答 |

### 固件（firmware/main）

| 编号 | 位置 | 目标 | 对应协议消息 | 验收现象 |
|---|---|---|---|---|
| TODO-F1 | `ws.c` 的 `capture` 分支 | 收到拍照请求后创建任务，异步拍照回传 | 网关→设备 `capture`；设备→网关 `image` | 屏显 CAMERA，随后收到视觉回答 |
| TODO-F2 | `app_main.c` 的 `capture_and_ask` | 长按 BOOT 兜底：抓图 → 上传 → 提问 | 设备→网关 `image` | 长按 BOOT 后得到图片描述 |
| TODO-F3 | `app_main.c` 的 `audio_tx_task` | 播放排空后发送 `playback_done` | 设备→网关 `playback_done` | 播完约 1 秒内恢复监听，而不是等 8 秒兜底 |

> 提示：每处 TODO 上方都写了目标与可用函数名，按注释补全即可。
> **不得新增 `protocol.md` 未声明的字段**；如需扩展协议，先在 `protocol.md` 说明再实现。

## 4. 推荐完成顺序（任务梯度）

| 任务 | 内容 | 涉及 TODO | 验收 |
|---|---|---|---|
| T1 | mock 链路跑通 | 无 | `client_sim.py --text` 能收到 `state / delta / tts_start / tts_end` |
| T2 | 接入真实 ASR | S1 + S2 | 说一句话能触发回答，且不会自问自答 |
| T3 | 半双工与按键打断 | F3 + 设备短按 `abort` | 播完 1 秒内恢复监听；短按 BOOT 立即静音回 IDLE |
| T4 | 语音触发视觉 | S3 + F1 + F2 | 说“看看这是什么”触发拍照并得到图片描述 |
| T5 | 按住说话（PTT） | S4 | 按住说话松开后触发一次问答 |

选做：

- 在 `config.yaml → vision.hints` 增删词，观察触发变化；
- 调 `asr.rule2_silence`（0.8 → 1.5），对比断句时延与误断句次数。

## 5. 验收自查（与教师端 `scripts/selfcheck.py` 断言对应）

- [ ] A1 事件序列：`ready → state → asr → delta → tts_start → 二进制 → tts_end`（对应 T1）
- [ ] A2 打断：发 `abort` 后 1 秒内收到 `playback_stop`，且其后无音频（对应 T3）
- [ ] A3 视觉：文本含视觉词时收到 `capture`，回图后收到 `image_ack` 并完成回复（对应 T4）
- [ ] A4 错误处理：非法 JSON / 未知 type 返回 `error`
- [ ] A5 `playback_done` 后 1 秒内可开始下一轮（对应 T3）
- [ ] A6 协议 1.0 设备不下发 `capture`（向后兼容）
- [ ] 真实链路冒烟：稳态首字 < 3 s（看日志 `evt=tts_first first_audio_ms=`）

> 教师端可用 `powershell -ExecutionPolicy Bypass -File scripts/selfcheck.ps1 [-Real]` 自动跑上述断言。

## 6. 提交要求

- 修改后的 `server/{gateway.py, session.py, dialog.py}` 与 `firmware/main/{app_main.c, ws.c}`；
- 一份说明：每个 TODO 的思路、遇到的问题与验证方式；
- 关键日志片段（含一次语音问答与一次识图，以及 `evt=` 指标行）。

## 7. 注意

- 模型文件不在本目录，按实验指南放到 `models/` 下，或修改 `config.yaml` 的路径。
- 烧录前在 `menuconfig → Lab5 Voice` 填 WiFi 与 `ws://<PC-IP>:8765`。
- 不要删除 `(void)vision_capture_task;` 以外的既有代码；如果实现了 F1，请删掉这一行。
