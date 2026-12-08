"""多模态联合链路测试：语音输入 -> Whisper 转文字 -> 联合图片请求 Qwen3-VL。"""
from pathlib import Path
import requests
from test_voice import _synthesize_wav

BASE_URL = "http://127.0.0.1:5000"
BASE_DIR = Path(__file__).resolve().parent


def main() -> None:
    voice_wav = BASE_DIR / "_tmp_flow.wav"
    _synthesize_wav("图片里的物体是什么颜色，上面写了什么文字？", voice_wav)

    with open(voice_wav, "rb") as af:
        vr = requests.post(f"{BASE_URL}/api/voice-to-text", files={"audio": ("flow.wav", af, "audio/wav")}, timeout=60)
    voice_wav.unlink(missing_ok=True)
    voice_data = vr.json()
    voice_text = voice_data.get("text", "")
    print("1. 语音转文字:", voice_text, f"(asr_time={voice_data.get('asr_time')}s)")

    img_path = BASE_DIR / "test.jpg"
    with open(img_path, "rb") as imf:
        qr = requests.post(
            f"{BASE_URL}/api/query",
            data={"prompt": voice_text, "image_size": "small"},
            files={"image": (img_path.name, imf, "image/jpeg")},
            timeout=180,
        )
    q_data = qr.json()
    print("2. 多模态联合响应:", q_data.get("response"))
    print("3. 推理耗时:", q_data.get("response_time"), "秒 | 尺寸:", q_data.get("image_size"))


if __name__ == "__main__":
    main()
