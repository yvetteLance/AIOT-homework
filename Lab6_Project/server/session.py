"""会话层（学生版）：单条 WebSocket 连接的状态机、半双工与麦克风帧处理。

状态：idle → listening → thinking → speaking → idle
- 半双工：thinking / speaking 期间丢弃上行帧，避免外放回声被当成新问题；
- 恢复监听：设备上报 ``playback_done``，丢失该事件时有 8 秒兜底；
- 打断：设备发 ``abort`` → 取消当前任务 → 下发 ``playback_stop``。

本文件留有 2 处 TODO：
  TODO-S1  set_state   进入回复阶段时重置流式识别上下文（防回声）
  TODO-S2  _on_frame   流式断句：送识别 → 判断句末 → 触发处理
对话编排见 dialog.py，接入与消息分发见 gateway.py。
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field

import websockets

import dialog
from protocol import S_ERROR, S_STATE

LOG = logging.getLogger("lab5")

# 每台设备的累计指标，进程退出时汇总打印
METRICS: dict[str, dict] = {}


def emit(evt: str, device: str = "", turn: int = 0, **kw):
    """单行 key=value 事件日志，便于 grep 与自检断言。"""
    parts = [f"evt={evt}"]
    if device:
        parts.append(f"dev={device}")
    if turn:
        parts.append(f"turn={turn}")
    for key, value in kw.items():
        parts.append(f"{key}={value}")
    LOG.info(" ".join(parts))


def log_summary():
    for dev, m in METRICS.items():
        first = m["first_audio_ms"]
        avg = sum(first) / len(first) if first else 0.0
        LOG.info(
            "evt=summary dev=%s turns=%d first_audio_avg_ms=%.0f aborts=%d capture_timeouts=%d",
            dev, m["turns"], avg, m["aborts"], m["capture_timeouts"],
        )


@dataclass
class Conn:
    ws: object
    cfg: dict
    asr: object
    tts: object
    llm: object
    vad: object
    device_id: str = ""
    protocol_version: str = "1.0"
    frame_ms: int = 20
    frame_bytes: int = 640          # 16 kHz * 16 bit * 单声道 * 20 ms
    state: str = "idle"
    manual: bool = False            # PTT：按住说话
    utt_active: bool = False
    mic_buf: bytearray = field(default_factory=bytearray)
    _vad_pcm: bytearray = field(default_factory=bytearray)
    _vad_speech_cnt: int = 0
    _vad_silence_ms: int = 0
    resume_pending: bool = False    # 半双工：等设备播完再恢复麦克风
    resume_deadline: float = 0.0    # 兜底：事件丢失时不至于永久静音
    pending_image: bytes | None = None
    image_ready: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    tts_started: bool = False
    barged: bool = False
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    diag_frames: int = 0
    asr_ts: float = 0.0
    turn: int = 0                   # 已开始的轮次计数
    turn_t0: float = 0.0            # 本轮开始时间（用于 llm_ms / first_audio_ms）
    turn_bytes: int = 0             # 本轮已下发的 TTS 字节
    stats: dict = field(default_factory=lambda: {
        "turns": 0, "first_audio_ms": [], "aborts": 0, "capture_timeouts": 0,
    })

    # ---------- 发送 ----------
    async def send_json(self, obj: dict):
        async with self.send_lock:
            try:
                await self.ws.send(json.dumps(obj, ensure_ascii=False))
            except websockets.ConnectionClosed:
                LOG.debug("连接已关闭，丢弃消息: %s", obj.get("type"))

    async def send_bytes(self, data: bytes):
        self.turn_bytes += len(data)
        async with self.send_lock:
            try:
                await self.ws.send(data)
            except websockets.ConnectionClosed:
                LOG.debug("连接已关闭，丢弃音频 %d 字节", len(data))

    async def send_error(self, message: str):
        await self.send_json({"type": S_ERROR, "message": message})

    # ---------- 可观测 ----------
    @property
    def metrics_on(self) -> bool:
        return bool((self.cfg.get("logging") or {}).get("metrics", True))

    def emit(self, evt: str, **kw):
        if self.metrics_on:
            emit(evt, device=self.device_id or "-", turn=self.turn, **kw)

    def flush_metrics(self):
        """连接断开时把本连接的指标并入进程级汇总。"""
        if not self.stats["turns"] and not self.stats["aborts"]:
            return
        entry = METRICS.setdefault(self.device_id or "-", {
            "turns": 0, "first_audio_ms": [], "aborts": 0, "capture_timeouts": 0,
        })
        entry["turns"] += self.stats["turns"]
        entry["aborts"] += self.stats["aborts"]
        entry["capture_timeouts"] += self.stats["capture_timeouts"]
        entry["first_audio_ms"].extend(self.stats["first_audio_ms"])

    # ---------- 状态机 ----------
    async def set_state(self, state: str):
        if state == self.state:
            return
        prev = self.state
        if prev == "speaking":
            # 设备播放缓冲里可能还有音频，等它回报排空后再恢复麦克风
            self.resume_pending = True
            self.resume_deadline = time.monotonic() + 8.0

        # ===== TODO-S1（学生实现）=====
        if state in ("thinking", "speaking"):
            self.asr.reset()
            self._vad_speech_cnt = 0
            self._vad_silence_ms = 0
            self._vad_pcm.clear()
            self.utt_active = False

        self.state = state
        LOG.info("state %s -> %s", prev, state)
        await self.send_json({"type": S_STATE, "state": state})

    def resume_listening(self):
        """设备已播完（或兜底超时）：恢复上行麦克风。"""
        if self.resume_pending:
            self.resume_pending = False
            self.asr.reset()
            LOG.info("playback done: 恢复麦克风")

    # ---------- 麦克风帧 ----------
    async def on_binary(self, data: bytes):
        self.mic_buf.extend(data)
        while len(self.mic_buf) >= self.frame_bytes:
            frame = bytes(self.mic_buf[: self.frame_bytes])
            del self.mic_buf[: self.frame_bytes]
            await self._on_frame(frame)

    async def _on_frame(self, frame: bytes):
        self.diag_frames += 1
        if self.diag_frames % 50 == 0:
            LOG.info(
                "mic level=%.0f noise=%.0f state=%s manual=%s",
                self.vad.rms(frame), self.vad.noise, self.state, self.manual,
            )

        # 半双工：思考/播报期间不上行，恢复时清空识别上下文
        if self.state in ("thinking", "speaking"):
            return
        if self.resume_pending:
            if time.monotonic() >= self.resume_deadline:
                self.resume_pending = False
                self.asr.reset()
            return

        # ===== TODO-S2（学生实现）=====
        text = self.asr.feed(frame)
        if self.manual:
            return
        if text:
            LOG.info("流式断句: %s", text)
            if self.state == "idle":
                await self.set_state("listening")
            self.start_process(text=text)
            return

        # 若使用缓冲型 ASR（如 faster-whisper BufferedASR），配合 EnergyVAD 自动分句
        if type(self.asr).__name__ == "BufferedASR":
            vcfg = self.cfg.get("vad") or {}
            need_frames = int(vcfg.get("speech_start_frames", 3))
            max_sil_ms = int(vcfg.get("silence_ms", 700))
            min_sp_ms = int(vcfg.get("min_speech_ms", 300))
            max_utt_ms = int(vcfg.get("max_utterance_ms", 15000))
            is_sp = self.vad.is_speech(frame)
            if not self.utt_active:
                if is_sp:
                    self._vad_speech_cnt += 1
                    self._vad_pcm.extend(frame)
                    if self._vad_speech_cnt >= need_frames:
                        self.utt_active = True
                        self._vad_silence_ms = 0
                        if self.state == "idle":
                            await self.set_state("listening")
                else:
                    self._vad_speech_cnt = 0
                    self._vad_pcm.clear()
            else:
                self._vad_pcm.extend(frame)
                self._vad_silence_ms = 0 if is_sp else (self._vad_silence_ms + self.frame_ms)
                dur_ms = len(self._vad_pcm) // 2 * 1000 // 16000
                if (self._vad_silence_ms >= max_sil_ms and dur_ms >= min_sp_ms) or dur_ms >= max_utt_ms:
                    pcm = bytes(self._vad_pcm)
                    self.utt_active = False
                    self._vad_speech_cnt = 0
                    self._vad_silence_ms = 0
                    self._vad_pcm.clear()
                    self.asr.reset()
                    LOG.info("流式断句(VAD): %d ms (%d bytes)", dur_ms, len(pcm))
                    self.start_process(pcm=pcm)
        return

    # ---------- 处理一轮对话 ----------
    def start_process(self, pcm: bytes | None = None, text: str | None = None):
        if self.task and not self.task.done():
            self.task.cancel()
        self.turn += 1
        self.turn_bytes = 0
        self.stats["turns"] += 1
        self.task = asyncio.create_task(dialog.process_turn(self, pcm, text))
