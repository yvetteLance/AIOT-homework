"""流式 ASR 引擎：sherpa-onnx zipformer + 内置端点检测。

相比 faster-whisper 方案：
- 逐帧喂入、边说边解码，句末立刻出文本；
- 端点判断由模型内部的 trailing silence 规则完成，不依赖音量阈值；
- CPU 实时，不占用显卡。
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading

import numpy as np

LOG = logging.getLogger("lab5")
_LOAD_LOCK = threading.Lock()

DEFAULT_FILES = {
    "encoder": "encoder-epoch-99-avg-1.int8.onnx",
    "decoder": "decoder-epoch-99-avg-1.onnx",
    "joiner": "joiner-epoch-99-avg-1.int8.onnx",
    "tokens": "tokens.txt",
}


class SherpaStreamASR:
    streaming = True

    def __init__(self, cfg: dict, rec=None):
        self.cfg = cfg
        self._rec = rec          # 识别器（模型），可跨会话共享
        self._stream = None      # 识别流，每会话独立

    def _path(self, key: str) -> str:
        root = self.cfg.get("model_dir", "models/sherpa")
        return os.path.join(root, self.cfg.get(key) or DEFAULT_FILES[key])

    def _load(self):
        if self._rec is None:
            with _LOAD_LOCK:  # warm() 与首个会话可能并发，双重检查保证只加载一次
                if self._rec is None:
                    import sherpa_onnx

                    self._rec = sherpa_onnx.OnlineRecognizer.from_transducer(
                        tokens=self._path("tokens"),
                        encoder=self._path("encoder"),
                        decoder=self._path("decoder"),
                        joiner=self._path("joiner"),
                        num_threads=int(self.cfg.get("num_threads", 2)),
                        sample_rate=16000,
                        feature_dim=80,
                        decoding_method="greedy_search",
                        enable_endpoint_detection=True,
                        # 还没有任何字时等 2.4 秒静音才收尾；已有文字后 0.8 秒静音即断句
                        rule1_min_trailing_silence=float(self.cfg.get("rule1_silence", 2.4)),
                        rule2_min_trailing_silence=float(self.cfg.get("rule2_silence", 0.8)),
                        rule3_min_utterance_length=float(self.cfg.get("max_utterance", 15.0)),
                        provider="cpu",
                    )
                    LOG.info("sherpa 流式模型已加载: %s", self.cfg.get("model_dir", "models/sherpa"))
        return self._rec

    def new_session(self):
        """模型共享、识别流独立：多设备同时接入时互不干扰。

        不在这里触发加载：调用方应先 ``await base.warm()``，避免在事件循环里同步加载。
        """
        return SherpaStreamASR(self.cfg, rec=self._rec)

    async def warm(self):
        await asyncio.get_running_loop().run_in_executor(None, self._load)

    def reset(self):
        """丢弃当前上下文（打断、恢复麦克风时调用）。"""
        self._stream = None

    def _ensure_stream(self):
        rec = self._load()
        if self._stream is None:
            self._stream = rec.create_stream()
        return rec, self._stream

    def _decode_ready(self, rec, stream):
        while rec.is_ready(stream):
            rec.decode_stream(stream)

    def _samples(self, pcm: bytes) -> np.ndarray:
        """sherpa 只接受 [-1,1] 的 float32，int16 需要显式归一化。"""
        return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0

    def feed(self, pcm: bytes) -> str | None:
        """喂入 PCM（16 kHz/16 bit/单声道）；命中句末时返回文本。"""
        rec, stream = self._ensure_stream()
        stream.accept_waveform(16000, self._samples(pcm))
        self._decode_ready(rec, stream)
        if rec.is_endpoint(stream):
            text = rec.get_result(stream).strip()
            self._stream = None
            return text or None
        return None

    async def flush(self) -> str:
        """手动结束录音（PTT 松开）：补一段静音取回剩余文字。"""
        if self._stream is None:
            return ""
        rec, stream = self._ensure_stream()
        stream.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
        self._decode_ready(rec, stream)
        text = rec.get_result(stream).strip()
        self._stream = None
        return text

    async def transcribe(self, pcm: bytes) -> str:
        """一次性识别整段音频（仅用于兼容非流式调用）。"""
        rec, stream = self._ensure_stream()
        stream.accept_waveform(16000, self._samples(pcm))
        stream.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
        self._decode_ready(rec, stream)
        text = rec.get_result(stream).strip()
        self._stream = None
        return text
