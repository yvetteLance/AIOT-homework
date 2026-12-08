"""Whisper 语音转文字 5 轮准确率测试（支持真实麦克风录音或本地 WAV 测试集）。"""
import argparse
import os
import wave
from pathlib import Path
import requests

API_URL = "http://127.0.0.1:5000/api/voice-to-text"
TEST_PROMPTS = [
    "这张图片里有什么",
    "请描述图片右下角的数字",
    "图片中的主色调是什么颜色",
    "图中有几个蓝色方块",
    "把图片里的英文标题翻译成中文",
]


def _normalize(text: str) -> str:
    for ch in " ，。！？、,.!?：:“”\"'（）()":
        text = text.replace(ch, "")
    return text.strip().lower()


def _char_similarity(expected: str, actual: str) -> float:
    a, b = _normalize(expected), _normalize(actual)
    if not a:
        return 0.0
    matched = sum(1 for c in a if c in b)
    return round(matched / len(a) * 100.0, 1)


def _record_mic_wav(out_path: Path, seconds: int = 3) -> None:
    import pyaudio

    p = pyaudio.PyAudio()
    stream = p.open(format=pyaudio.paInt16, channels=1, rate=16000, input=True, frames_per_buffer=1024)
    print(f"开始录音（{seconds} 秒）...")
    frames = [stream.read(1024) for _ in range(int(16000 / 1024 * seconds))]
    stream.stop_stream()
    stream.close()
    p.terminate()
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"".join(frames))


def _synthesize_wav(text: str, out_path: Path) -> None:
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    try:
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        for i in range(voice.GetVoices().Count):
            v = voice.GetVoices().Item(i)
            if "huihui" in v.GetDescription().lower():
                voice.Voice = v
                break
        stream = comtypes.client.CreateObject("SAPI.SpFileStream")
        stream.Format.Type = 22
        stream.Open(str(out_path), 3)
        voice.AudioOutputStream = stream
        voice.Speak(text)
        stream.Close()
    finally:
        comtypes.CoUninitialize()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mic", action="store_true", help="使用麦克风现场录音（默认使用中文测试语音样本）")
    args = parser.parse_args()

    scores = []
    for idx, expected in enumerate(TEST_PROMPTS, 1):
        wav_path = Path(f"_tmp_voice_{idx}.wav")
        if args.mic:
            input(f"\n[{idx}/5] 按回车后请说出：「{expected}」...")
            _record_mic_wav(wav_path)
        else:
            _synthesize_wav(expected, wav_path)

        with open(wav_path, "rb") as f:
            r = requests.post(API_URL, files={"audio": (wav_path.name, f, "audio/wav")}, timeout=60)
        wav_path.unlink(missing_ok=True)
        res = r.json()
        recognized = res.get("text", "")
        acc = _char_similarity(expected, recognized)
        scores.append(acc)
        ok = acc >= 80.0
        print(f"轮次 {idx}: 预期=「{expected}」 | 识别=「{recognized}」 | 字符匹配={acc}% | {'正确' if ok else '偏差'} | 耗时={res.get('asr_time')}s")

    print(f"\n平均语音识别准确率: {round(sum(scores) / len(scores), 1)}%")


if __name__ == "__main__":
    main()
