import base64
import io
import os
import shutil
import time
import uuid
from pathlib import Path
from threading import Thread

import imageio_ffmpeg
import requests
import whisper
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _ensure_ffmpeg_on_path() -> str:
    """确保 openai-whisper 可直接调用完整版 ffmpeg.exe（提供音频解码器）。"""
    exe_src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    bin_dir = BASE_DIR / ".ffmpeg_bin"
    bin_dir.mkdir(exist_ok=True)
    target = bin_dir / "ffmpeg.exe"
    if not target.exists():
        shutil.copy2(exe_src, target)
    os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    return str(target)


FFMPEG_EXE = _ensure_ffmpeg_on_path()
print(f"[音频] Whisper ffmpeg 路径: {FFMPEG_EXE}")

app = Flask(__name__)
CORS(app)

LLAMA_API = os.getenv("LLAMA_API_BASE", "http://127.0.0.1:8080/v1").rstrip("/")
MODEL_NAME = os.getenv("MODEL_NAME", "qwen3-vl-2b")
WHISPER_MODEL_NAME = os.getenv("WHISPER_MODEL", "base")

print(f"[ASR] 正在加载 Whisper ({WHISPER_MODEL_NAME}) 模型...")
VOICE_MODEL = whisper.load_model(WHISPER_MODEL_NAME)
print("[ASR] Whisper 模型加载完成")

SIZE_MAP: dict[str, tuple[int, int]] = {
    "tiny": (250, 250),
    "small": (512, 512),
    "medium": (768, 768),
    "large": (1024, 1024),
}

ALLOWED_FORMATS = {"JPEG", "PNG"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
async_tasks: dict[str, dict] = {}


def _prepare_image_base64(image_file, image_size: str) -> str:
    """校验上传图片体积与真实格式，按尺寸预设缩放并编码为 JPEG base64。"""
    if image_size not in SIZE_MAP:
        raise ValueError(f"不支持的图片尺寸：{image_size}")

    image_file.seek(0, os.SEEK_END)
    size_bytes = image_file.tell()
    image_file.seek(0)
    if size_bytes > MAX_IMAGE_BYTES:
        raise ValueError("图片大小限制10MB")

    try:
        img = Image.open(image_file)
        img.load()
        fmt = (img.format or "").upper()
    except Exception as exc:
        raise ValueError("仅支持JPG/PNG 格式图片") from exc

    if fmt not in ALLOWED_FORMATS:
        raise ValueError("仅支持JPG/PNG 格式图片")

    img = img.convert("RGB").resize(SIZE_MAP[image_size], Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def call_qwen_vl(prompt: str, image_base64: str | None = None) -> str:
    """调用 llama-server OpenAI 兼容多模态对话接口。"""
    text_prompt = prompt.strip() or "请详细描述这张图片的内容。"
    content: list[dict] = [{"type": "text", "text": text_prompt}]
    if image_base64:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"},
            }
        )

    r = requests.post(
        f"{LLAMA_API}/chat/completions",
        json={
            "model": MODEL_NAME,
            "messages": [{"role": "user", "content": content}],
        },
        timeout=300,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    """健康检查：确认 Flask、llama-server、Whisper 与 ffmpeg 状态。"""
    llm_root = LLAMA_API.rsplit("/v1", 1)[0]
    try:
        resp = requests.get(f"{llm_root}/health", timeout=5)
        llm_ok = resp.status_code == 200
    except Exception:
        llm_ok = False
    return jsonify(
        {
            "flask": "ok",
            "llama_server": "ok" if llm_ok else "unreachable",
            "whisper_model": WHISPER_MODEL_NAME,
            "ffmpeg": Path(FFMPEG_EXE).exists(),
            "model": MODEL_NAME,
        }
    )


@app.route("/api/query", methods=["POST"])
def query_ai():
    """同步多模态推理接口（支持纯文本、纯图片或图文联合）。"""
    try:
        prompt = request.form.get("prompt", "")
        image_size = request.form.get("image_size", "tiny")
        image_file = request.files.get("image")

        if not prompt.strip() and not image_file:
            return jsonify({"error": "请输入文本或上传图片"}), 400

        image_base64 = None
        if image_file:
            try:
                image_base64 = _prepare_image_base64(image_file, image_size)
            except ValueError as err:
                return jsonify({"error": str(err)}), 400

        start_time = time.time()
        answer = call_qwen_vl(prompt, image_base64)
        response_time = round(time.time() - start_time, 2)

        return jsonify(
            {
                "response": answer,
                "response_time": response_time,
                "image_size": image_size,
            }
        )
    except requests.exceptions.ConnectionError:
        return jsonify({"error": "AI 服务未启动，请先启动 llama-server（步骤1.4）"}), 500
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/voice-to-text", methods=["POST"])
def voice_to_text():
    """语音转文字接口（支持 wav/webm/ogg/mp3，调用 Whisper 离线识别）。"""
    if "audio" not in request.files:
        return jsonify({"error": "未收到音频数据"}), 400

    audio_file = request.files["audio"]
    raw_bytes = audio_file.read()
    if not raw_bytes:
        return jsonify({"error": "音频数据为空"}), 400

    language = request.form.get("language", "zh")
    suffix = Path(audio_file.filename or "audio.wav").suffix or ".wav"
    temp_audio = BASE_DIR / f"_tmp_{uuid.uuid4().hex[:8]}{suffix}"

    try:
        temp_audio.write_bytes(raw_bytes)
        t0 = time.time()
        result = VOICE_MODEL.transcribe(
            str(temp_audio),
            language=language,
            initial_prompt="以下是普通话简体中文句子。",
            fp16=False,
        )
        asr_time = round(time.time() - t0, 2)
        return jsonify({"text": result["text"].strip(), "asr_time": asr_time})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        temp_audio.unlink(missing_ok=True)


def _async_generate(task_id: str, image_base64: str | None, prompt: str, image_size: str) -> None:
    try:
        t0 = time.time()
        answer = call_qwen_vl(prompt, image_base64)
        async_tasks[task_id] = {
            "status": "completed",
            "result": answer,
            "response_time": round(time.time() - t0, 2),
            "image_size": image_size,
        }
    except requests.exceptions.ConnectionError:
        async_tasks[task_id] = {
            "status": "failed",
            "error": "AI 服务未启动，请先启动 llama-server",
        }
    except Exception as exc:
        async_tasks[task_id] = {"status": "failed", "error": str(exc)}


@app.route("/generate_async", methods=["POST"])
def generate_async():
    """异步多模态推理入口，立即返回 task_id。"""
    prompt = request.form.get("prompt", "")
    image_size = request.form.get("image_size", "small")
    image_file = request.files.get("image")

    if not prompt.strip() and not image_file:
        return jsonify({"error": "请输入文本或上传图片"}), 400

    image_base64 = None
    if image_file:
        try:
            image_base64 = _prepare_image_base64(image_file, image_size)
        except ValueError as err:
            return jsonify({"error": str(err)}), 400

    task_id = str(uuid.uuid4())
    async_tasks[task_id] = {"status": "processing"}
    Thread(target=_async_generate, args=(task_id, image_base64, prompt, image_size), daemon=True).start()
    return jsonify({"task_id": task_id, "status": "processing"})


@app.route("/get_async_result/<task_id>", methods=["GET"])
def get_async_result(task_id: str):
    """查询异步任务状态与结果。"""
    task = async_tasks.get(task_id)
    if not task:
        return jsonify({"error": "任务不存在"}), 404
    return jsonify(task)


if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "0.0.0.0")
    port = int(os.getenv("FLASK_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    print(f"启动服务: http://{host}:{port}")
    app.run(host=host, port=port, debug=debug, use_reloader=False)
