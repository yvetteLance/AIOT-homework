#!/usr/bin/env python3
"""Generate 8 standard 16kHz mono PCM Chinese corpus WAV files + corpus.json for Lab 7."""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CORPUS_DIR = ROOT / "corpus"
CORPUS_DIR.mkdir(parents=True, exist_ok=True)

ITEMS = [
    {"id": "zh-01", "text": "今天的会议主要讨论语音识别和语音合成的联调方案。", "lang": "zh"},
    {"id": "zh-02", "text": "请把会议纪要推送给局域网里的开发板播报。", "lang": "zh"},
    {"id": "zh-03", "text": "端侧系统语音虽然延迟较低但准确率一般。", "lang": "zh"},
    {"id": "zh-04", "text": "今天晚上跑了五公里，心情不错，明天记得复习。", "lang": "zh"},
    {"id": "zh-05", "text": "请把这段话翻译成英文并朗读出来。", "lang": "zh"},
    {"id": "zh-06", "text": "跨平台应用在同一套代码下运行于桌面与手机。", "lang": "zh"},
    {"id": "zh-07", "text": "服务器侧模型运行在本地显卡上，无需接入公网。", "lang": "zh"},
    {"id": "zh-08", "text": "同一段音频分别送入端侧与服务器端才能对比字错率。", "lang": "zh"},
]

ps_lines = [
    "Add-Type -AssemblyName System.Speech",
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
    "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)",
]
for item in ITEMS:
    tmp_wav = CORPUS_DIR / f"_raw_{item['id']}.wav"
    ps_lines.append(f'$s.SetOutputToWaveFile("{tmp_wav}", $f); $s.Speak("{item["text"]}")')
ps_lines.append("$s.Dispose()")

ps_file = CORPUS_DIR / "_gen_corpus.ps1"
ps_file.write_text("\n".join(ps_lines), encoding="utf-8-sig")
subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_file)], check=True)
ps_file.unlink(missing_ok=True)

meta = []
for item in ITEMS:
    raw = CORPUS_DIR / f"_raw_{item['id']}.wav"
    out = CORPUS_DIR / f"{item['id']}.wav"
    with wave.open(str(raw), "rb") as wf:
        pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    idx = np.where(np.abs(pcm) > 120)[0]
    if len(idx):
        pcm = pcm[max(0, idx[0] - 1600) : min(len(pcm), idx[-1] + 4800)]
    pcm = np.concatenate([np.zeros(2400, np.int16), pcm, np.zeros(8000, np.int16)])
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000); wf.writeframes(pcm.tobytes())
    raw.unlink(missing_ok=True)
    dur_ms = round(len(pcm) / 16.0)
    meta.append({**item, "file": f"{item['id']}.wav", "audio_ms": dur_ms})
    print(f"Generated {out.name}: {dur_ms} ms")

(CORPUS_DIR / "corpus.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
print("Wrote corpus/corpus.json (8 items)")
