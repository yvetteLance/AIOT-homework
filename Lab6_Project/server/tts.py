"""TTS 引擎：Piper（离线、推荐）/ Windows SAPI / mock。统一输出 16 kHz s16le 单声道。"""
from __future__ import annotations

import asyncio
import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np


def _resample_to_16k(samples: np.ndarray, orig_rate: int) -> np.ndarray:
    if orig_rate == 16000:
        return samples
    from math import gcd

    from scipy.signal import resample_poly

    g = gcd(16000, orig_rate)
    return resample_poly(samples, 16000 // g, orig_rate // g)


def _wav_to_pcm16k(path: str) -> bytes:
    import soundfile as sf

    data, rate = sf.read(path, dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    data = _resample_to_16k(data, rate)
    data = np.clip(data, -1.0, 1.0)
    return (data * 32767.0).astype(np.int16).tobytes()


class PiperTTS:
    def __init__(self, cfg: dict):
        self.voice = cfg.get("voice", "models/piper/zh_CN-huayan-medium.onnx")
        self.speed = float(cfg.get("speed", 1.0))

    def _piper_exe(self) -> str:
        """优先用 PATH 中的 piper，否则用 tools/piper 下的本地解压版本。"""
        found = shutil.which("piper")
        if found:
            return found
        tools = Path(__file__).resolve().parent.parent / "tools" / "piper"
        for cand in (tools / "piper" / "piper.exe", tools / "piper.exe"):
            if cand.exists():
                return str(cand)
        raise FileNotFoundError(
            "未找到 piper 可执行文件，请运行 scripts/download_models.ps1 或把 piper 加入 PATH"
        )

    def _synthesize_sync(self, text: str) -> bytes:
        if not Path(self.voice).exists():
            raise FileNotFoundError(
                f"未找到 Piper 音色：{self.voice}，请先运行 scripts/download_models.ps1"
            )
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            out = f.name
        try:
            cmd = [self._piper_exe(), "--model", self.voice, "--output_file", out]
            if self.speed != 1.0:
                cmd += ["--length_scale", f"{1.0 / self.speed:.3f}"]
            proc = subprocess.run(
                cmd,
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=60,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"piper 失败: {proc.stderr.decode('utf-8', 'ignore')[:300]}")
            return _wav_to_pcm16k(out)
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass

    async def stream(self, text: str):
        pcm = await asyncio.get_running_loop().run_in_executor(None, self._synthesize_sync, text)
        # 以 100 ms 为一块下发，便于客户端低延迟播放
        step = 3200
        for i in range(0, len(pcm), step):
            yield pcm[i:i + step]


class SapiTTS:
    """Windows 自带语音，离线可用，音质一般，作为无需下载模型的兜底。"""

    def __init__(self, cfg: dict):
        self.rate = int(cfg.get("sapi_rate", 180))

    def _synthesize_sync(self, text: str) -> bytes:
        import pyttsx3

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            out = f.name
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", self.rate)
            for v in engine.getProperty("voices"):
                if "Chinese" in (v.name or "") or "zh" in (getattr(v, "id", "") or ""):
                    engine.setProperty("voice", v.id)
                    break
            engine.save_to_file(text, out)
            engine.runAndWait()
            return _wav_to_pcm16k(out)
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass

    async def stream(self, text: str):
        pcm = await asyncio.get_running_loop().run_in_executor(None, self._synthesize_sync, text)
        for i in range(0, len(pcm), 3200):
            yield pcm[i:i + 3200]


class MockTTS:
    """生成一段提示音，模拟每个句子的语音时长。"""

    async def stream(self, text: str):
        duration = min(1.2, max(0.25, len(text) * 0.05))
        rate = 16000
        n = int(rate * duration)
        t = np.arange(n) / rate
        wave = 0.15 * np.sin(2 * math.pi * 620 * t)
        pcm = (wave * 32767).astype(np.int16).tobytes()
        for i in range(0, len(pcm), 3200):
            yield pcm[i:i + 3200]


def build_tts(cfg: dict, mock: bool):
    if mock or cfg.get("engine") == "mock":
        return MockTTS()
    engine = cfg.get("engine", "piper")
    if engine == "sapi":
        return SapiTTS(cfg)
    return PiperTTS(cfg)
