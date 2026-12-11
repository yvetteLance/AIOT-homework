"""ASR 引擎：统一流式接口（feed / flush / reset / new_session）。

- sherpa-onnx 流式 zipformer：逐帧解码，句末由模型端点规则判定（默认）；
- faster-whisper：一次性识别，由 :class:`BufferedASR` 适配成流式接口；
- mock：不加载模型，按能量累计约 0.4 s 有声帧即视为一句结束。

所有引擎都提供 ``new_session()``：模型共享、识别状态独立，
多台设备同时接入时不会互相 reset。
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading

import numpy as np

LOG = logging.getLogger("lab5")
_LOAD_LOCK = threading.Lock()


class WhisperASR:
    """faster-whisper 一次性识别。"""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._model = None

    def _resolve_model(self):
        """优先使用本地已下载的模型目录，避免每次启动都访问 HuggingFace。"""
        name = self.cfg.get("model", "small")
        root = self.cfg.get("download_root")
        if not root:
            return name
        snapshots = os.path.join(root, f"models--Systran--faster-whisper-{name}", "snapshots")
        if os.path.isdir(snapshots):
            versions = sorted(os.listdir(snapshots))
            if versions:
                return os.path.join(snapshots, versions[-1])
        return name

    def _load(self):
        if self._model is None:
            with _LOAD_LOCK:  # warm() 与首轮识别可能并发，双重检查保证只加载一次
                if self._model is None:
                    from faster_whisper import WhisperModel

                    self._model = WhisperModel(
                        self._resolve_model(),
                        device=self.cfg.get("device", "cuda"),
                        compute_type=self.cfg.get("compute_type", "float16"),
                        download_root=self.cfg.get("download_root") or None,
                    )
        return self._model

    async def warm(self):
        """提前加载模型，避免第一轮对话卡住十几秒。"""
        await asyncio.get_running_loop().run_in_executor(None, self._load)

    def _transcribe_sync(self, pcm: bytes) -> str:
        model = self._load()
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = model.transcribe(
            audio,
            language=self.cfg.get("language", "zh"),
            beam_size=int(self.cfg.get("beam_size", 1)),
            # Silero VAD：先切掉静音段，纯噪声片段会直接返回空文本，抑制“来来来”这类幻觉
            vad_filter=bool(self.cfg.get("vad", True)),
            vad_parameters=self.cfg.get("vad_parameters") or None,
            no_speech_threshold=0.9,
            condition_on_previous_text=False,
        )
        return "".join(seg.text for seg in segments).strip()

    async def transcribe(self, pcm: bytes) -> str:
        if not pcm:
            return ""
        return await asyncio.get_running_loop().run_in_executor(None, self._transcribe_sync, pcm)


class BufferedASR:
    """把一次性识别适配成流式接口：feed 累积音频，flush 时整段识别。"""

    streaming = True

    def __init__(self, base: WhisperASR):
        self._base = base
        self._buf = bytearray()

    def new_session(self):
        return BufferedASR(self._base)

    async def warm(self):
        await self._base.warm()

    def reset(self):
        self._buf = bytearray()

    def feed(self, pcm: bytes) -> str | None:
        self._buf.extend(pcm)
        return None

    async def flush(self) -> str:
        pcm = bytes(self._buf)
        self._buf = bytearray()
        if not pcm:
            return ""
        return await self._base.transcribe(pcm)

    async def transcribe(self, pcm: bytes) -> str:
        return await self._base.transcribe(pcm)


class MockStreamASR:
    """不加载模型：累计约 0.4 s 有声帧即视为一句结束，返回固定文本。"""

    streaming = True
    VOICED_FRAMES = 20  # 20 帧 × 20 ms ≈ 0.4 s

    def __init__(self, cfg: dict | None = None):
        self.text = "请用一句话介绍一下你自己"
        self._vad = None
        self._buf = bytearray()
        self._voiced = 0

    def new_session(self):
        return MockStreamASR()

    async def warm(self):
        return None

    def reset(self):
        self._buf = bytearray()
        self._voiced = 0

    def feed(self, pcm: bytes) -> str | None:
        if self._vad is None:
            from vad import EnergyVAD

            self._vad = EnergyVAD({"start_threshold": 550})
        self._buf.extend(pcm)
        if self._vad.is_speech(pcm):
            self._voiced += 1
        if self._voiced >= self.VOICED_FRAMES:
            self.reset()
            return self.text
        return None

    async def flush(self) -> str:
        had_audio = bool(self._buf)
        self.reset()
        return self.text if had_audio else ""

    async def transcribe(self, pcm: bytes) -> str:
        await asyncio.sleep(0.15)
        return self.text


def build_asr(cfg: dict, mock: bool):
    if mock or cfg.get("engine") == "mock":
        return MockStreamASR(cfg)
    if cfg.get("engine") == "sherpa":
        from asr_sherpa import SherpaStreamASR

        return SherpaStreamASR(cfg)
    return BufferedASR(WhisperASR(cfg))
