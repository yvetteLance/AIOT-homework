"""对话层（学生版）：识别文本 → 视觉意图 → LLM 流式回复 → 按句 TTS 下发。

视觉意图词表来自 ``config.yaml → vision.hints``；未配置时用下面的默认值。
设备协议低于 1.1 时不下发 ``capture``，直接降级为纯文本回答。

本文件留有 1 处 TODO：
  TODO-S3  process_turn  视觉意图：命中后请求设备拍照并等待图片
"""
from __future__ import annotations

import asyncio
import logging
import time

from protocol import S_ASR, S_CAPTURE, S_DELTA, S_ERROR, S_TTS_END, S_TTS_START, supports_capture

LOG = logging.getLogger("lab5")
SENTENCE_END = set("。！？!?；;\n")
TTS_RATE = 16000

DEFAULT_VISION_HINTS = (
    "看到", "看见", "看看", "看一下", "瞧", "拍一张", "拍张", "拍照",
    "画面", "图片", "照片", "镜头", "摄像头", "相机", "屏幕",
    "什么颜色", "颜色", "几个人", "有没有人", "有谁", "谁在", "什么字",
    "写的什么", "上面写", "长什么样", "穿什么", "在做什么", "在干什么",
    "手里", "拿着", "桌上", "前面有", "面前", "周围", "环境",
    "这是什么", "这个是", "那是什么",
)

CAPTURE_TIMEOUT = 10.0


def vision_hints(cfg: dict) -> tuple[str, ...]:
    hints = (cfg.get("vision") or {}).get("hints")
    if hints:
        return tuple(str(h) for h in hints)
    return DEFAULT_VISION_HINTS


async def process_turn(conn, pcm: bytes | None, text: str | None):
    conn.task = asyncio.current_task()
    conn.barged = False
    conn.tts_started = False
    conn.asr_ts = time.monotonic()
    conn.turn_t0 = conn.asr_ts
    image = conn.pending_image
    conn.pending_image = None
    try:
        await conn.set_state("thinking")
        if text is None:
            try:
                text = await asyncio.wait_for(conn.asr.transcribe(pcm or b""), timeout=25)
            except asyncio.TimeoutError:
                # 识别卡住时不能让状态机一直停在 thinking
                LOG.warning("ASR 超时，忽略本轮")
                await conn.set_state("idle")
                return
        text = (text or "").strip()
        if not text:
            LOG.info("ASR: <空>，忽略本轮")
            await conn.set_state("idle")
            return
        await conn.send_json({"type": S_ASR, "text": text, "final": True})
        LOG.info("ASR[%s]: %s", conn.device_id or "-", text)
        conn.emit("asr", text=text, asr_ms=int((time.monotonic() - conn.asr_ts) * 1000))

        # ===== TODO-S3（学生实现）=====
        if image is None and any(h in text for h in vision_hints(conn.cfg)):
            if supports_capture(conn.protocol_version):
                conn.image_ready.clear()
                await conn.send_json({"type": S_CAPTURE})
                try:
                    await asyncio.wait_for(conn.image_ready.wait(), timeout=CAPTURE_TIMEOUT)
                    image = conn.pending_image
                    conn.pending_image = None
                    conn.emit("capture", result="ok", bytes=len(image) if image else 0)
                except asyncio.TimeoutError:
                    conn.emit("capture", result="timeout")
                    LOG.warning("capture 等待超时，降级为纯文本回答")
            else:
                LOG.info("协议版本 %s 不支持 capture，降级为纯文本回答", conn.protocol_version)

        await reply(conn, text, image)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        LOG.exception("处理失败")
        conn.emit("error", message=str(exc).replace(" ", "_"))
        await conn.send_json({"type": S_ERROR, "message": str(exc)})
        await conn.set_state("idle")
    finally:
        conn.task = None


async def reply(conn, text: str, image: bytes | None):
    buf = ""
    full = ""
    first_token = True
    try:
        async for token in conn.llm.stream(text, image):
            if first_token:
                first_token = False
                conn.emit("llm_first", llm_ms=int((time.monotonic() - conn.turn_t0) * 1000))
            await conn.send_json({"type": S_DELTA, "text": token})
            buf += token
            full += token
            if buf and buf[-1] in SENTENCE_END:
                await speak(conn, buf)
                buf = ""
        if buf.strip():
            await speak(conn, buf)
        LOG.info("LLM 回复: %s", full)
    finally:
        conn.emit(
            "turn_end",
            bytes=conn.turn_bytes,
            total_ms=int((time.monotonic() - conn.turn_t0) * 1000),
        )
        if conn.tts_started and not conn.barged:
            await conn.send_json({"type": S_TTS_END})
            await conn.set_state("idle")


async def speak(conn, sentence: str):
    async for chunk in conn.tts.stream(sentence):
        if not conn.tts_started:
            conn.tts_started = True
            first_audio_ms = int((time.monotonic() - conn.turn_t0) * 1000)
            conn.stats["first_audio_ms"].append(first_audio_ms)
            conn.emit("tts_first", first_audio_ms=first_audio_ms)
            await conn.send_json(
                {"type": S_TTS_START, "format": "pcm_s16le", "sample_rate": TTS_RATE}
            )
            await conn.set_state("speaking")
        await conn.send_bytes(chunk)
        # 略快于实时下发，既预缓冲又避免突发写满设备 64 KB 播放缓冲导致丢帧
        await asyncio.sleep(len(chunk) / 2 / TTS_RATE * 0.85)
