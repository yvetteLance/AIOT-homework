"""极简能量 VAD：无第三方依赖，便于实验课讲解与调参。"""
from __future__ import annotations

import numpy as np


class EnergyVAD:
    def __init__(self, cfg: dict):
        self.start_threshold = float(cfg.get("start_threshold", 550))
        self.speak_threshold = float(cfg.get("speak_threshold", 1400))
        self.noise = 120.0  # 自适应噪声底

    def rms(self, frame: bytes) -> float:
        if not frame:
            return 0.0
        x = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
        return float(np.sqrt(np.mean(x * x)) + 1e-6)

    def is_speech(self, frame: bytes, during_speaking: bool = False) -> bool:
        level = self.rms(frame)
        threshold = self.speak_threshold if during_speaking else self.start_threshold
        threshold = max(threshold, self.noise * 3.0)
        speech = level >= threshold
        if not speech and not during_speaking:
            # 只在安静段更新噪声底，避免把语音算进噪声
            self.noise = 0.95 * self.noise + 0.05 * level
        return speech
