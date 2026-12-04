# -*- coding: utf-8 -*-
"""Lab4 语音大模型交互系统：Flask + WebSocket + llama.cpp(llama-server) + Vosk/SR + SAPI/edge-tts.

说明：
1. Flask-SocketIO 使用 threading 异步模式（配合 simple-websocket 提供 WebSocket 通道），
   不采用 eventlet，避免 Windows 下 greendns 解析失败与出站请求挂起等兼容问题。
2. 集成步骤 7 优化项：webrtcvad 静音过滤、多模型切换、语速/音量调节、分阶段时延统计。
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
import wave
from pathlib import Path

import edge_tts
import requests
import speech_recognition as sr
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask_socketio import SocketIO, emit
from vosk import KaldiRecognizer, Model as VoskModel

try:
    import webrtcvad
except ImportError:
    webrtcvad = None

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _configure_ffmpeg() -> str | None:
    """定位完整音频版 ffmpeg 可执行文件（优先系统 PATH，其次 imageio-ffmpeg 内置完整版）。"""
    candidates = [
        os.getenv("FFMPEG_PATH"),
        shutil.which("ffmpeg"),
    ]
    for path in candidates:
        if path and Path(path).is_file():
            ffmpeg_dir = str(Path(path).parent)
            if ffmpeg_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
            return str(path)
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            ffmpeg_dir = str(Path(exe).parent)
            if ffmpeg_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
            return exe
    except Exception:
        pass
    return None


FFMPEG_EXE = _configure_ffmpeg()
from pydub import AudioSegment  # noqa: E402
if FFMPEG_EXE:
    AudioSegment.converter = FFMPEG_EXE
print(f"[音频] ffmpeg 路径: {FFMPEG_EXE or '未检测到（请安装 ffmpeg）'}")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "voice_llm_secret_2024")
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")


class LlamaServerClient:
    """llama.cpp llama-server 客户端（OpenAI 兼容接口 + 上下文管理）。"""

    def __init__(self) -> None:
        self.api_base = os.getenv("LLAMA_API_BASE", "http://127.0.0.1:8080/v1").rstrip("/")
        self.model = os.getenv("LLAMA_MODEL", "qwen3.5-2b")
        self.conversation_history: list[dict[str, str]] = []

    def chat(self, user_input: str) -> str:
        """发送对话请求并维护最近 10 条上下文历史。"""
        self.conversation_history.append({"role": "user", "content": user_input})
        try:
            response = requests.post(
                f"{self.api_base}/chat/completions",
                json={
                    "model": self.model,
                    "messages": self.conversation_history,
                    "stream": False,
                },
                timeout=120,
            )
            response.raise_for_status()
            ai_response = response.json()["choices"][0]["message"]["content"].strip()
            self.conversation_history.append({"role": "assistant", "content": ai_response})
            if len(self.conversation_history) > 10:
                self.conversation_history = self.conversation_history[-10:]
            return ai_response
        except Exception as exc:
            # 请求失败时回退刚加入的用户消息，防止历史残留脏数据
            if self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            print(f"[LLM] 对话错误: {exc}")
            return f"大模型交互失败：{exc}"

    def set_model(self, model_name: str | None) -> bool:
        """切换模型；切换后清空历史上下文，返回是否发生了切换。"""
        if model_name and model_name != self.model:
            self.model = model_name
            self.conversation_history = []
            return True
        return False

    def clear_history(self) -> None:
        self.conversation_history = []


class TextToSpeechService:
    """TTS 引擎抽象：支持 sapi（本地离线）与 edge（微软在线神经音色）。"""

    def __init__(self) -> None:
        engine = os.getenv("TTS_ENGINE", "sapi").strip().lower()
        self.default_engine = engine if engine in ("sapi", "edge") else "sapi"
        self._sapi_voice = None

    def generate_audio(
        self,
        text: str,
        engine: str | None = None,
        voice: str = "zh-CN-XiaoxiaoNeural",
        rate: int = 0,
        volume: int = 100,
    ) -> tuple[str | None, str | None]:
        """生成语音并返回 (base64 音频, mime 类型)；失败返回 (None, None)。"""
        chosen = (engine or self.default_engine).strip().lower()
        if chosen not in ("sapi", "edge"):
            chosen = self.default_engine
        rate = max(-100, min(100, int(rate)))
        volume = max(0, min(100, int(volume)))
        if chosen == "sapi":
            return self._gen_sapi(text, rate=rate, volume=volume)
        return self._gen_edge(text, voice=voice, rate=rate, volume=volume)

    def _gen_sapi(self, text: str, rate: int = 0, volume: int = 100) -> tuple[str | None, str | None]:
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

            # SAPI Rate: -10..10, Volume: 0..100
            voice.Rate = max(-10, min(10, int(round(rate / 10))))
            voice.Volume = max(0, min(100, volume))

            audio_dir = BASE_DIR / "static" / "audio"
            audio_dir.mkdir(parents=True, exist_ok=True)
            wav_path = audio_dir / f"_tts_{uuid.uuid4().hex[:8]}.wav"

            stream = comtypes.client.CreateObject("SAPI.SpFileStream")
            stream.Format.Type = 22  # SAFT22kHz16BitMono
            stream.Open(str(wav_path), 3)  # SSFMCreateForWrite
            voice.AudioOutputStream = stream
            voice.Speak(text)
            stream.Close()
            voice.AudioOutputStream = None

            audio_b64 = base64.b64encode(wav_path.read_bytes()).decode("utf-8")
            wav_path.unlink(missing_ok=True)
            return audio_b64, "audio/wav"
        except Exception as exc:
            print(f"[TTS-SAPI] 错误: {exc}")
            return None, None
        finally:
            comtypes.CoUninitialize()

    def _gen_edge(
        self,
        text: str,
        voice: str = "zh-CN-XiaoxiaoNeural",
        rate: int = 0,
        volume: int = 100,
    ) -> tuple[str | None, str | None]:
        rate_str = f"{rate:+d}%"
        vol_delta = volume - 100
        vol_str = f"{vol_delta:+d}%"

        async def _gen() -> bytes:
            communicate = edge_tts.Communicate(text, voice, rate=rate_str, volume=vol_str)
            audio_bytes = b""
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_bytes += chunk["data"]
            return audio_bytes

        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            audio_bytes = loop.run_until_complete(_gen())
            loop.close()
            if not audio_bytes:
                return None, None
            return base64.b64encode(audio_bytes).decode("utf-8"), "audio/mp3"
        except Exception as exc:
            print(f"[TTS-Edge] 错误: {exc}")
            return None, None


llm_client = LlamaServerClient()
tts_service = TextToSpeechService()

# 初始化 Vosk 离线语音识别模型（使用 chdir('.') 规避 Windows C++ 库对中文路径的解析限制）
VOSK_MODEL_DIR = BASE_DIR / "models" / "vosk-model-small-cn-0.22"
vosk_model = None
try:
    if VOSK_MODEL_DIR.is_dir():
        orig_cwd = os.getcwd()
        os.chdir(str(VOSK_MODEL_DIR))
        try:
            vosk_model = VoskModel(".")
        finally:
            os.chdir(orig_cwd)
        print(f"[ASR] Vosk 离线识别模型已加载: {VOSK_MODEL_DIR}")
    else:
        print(f"[ASR] 未找到离线模型 {VOSK_MODEL_DIR}，将回退 Google 在线识别")
except Exception as exc:
    print(f"[ASR] Vosk 加载失败，将回退 Google 在线识别: {exc}")


def check_voice_activity(raw_pcm_16k: bytes) -> bool:
    """使用 webrtcvad 检测 16kHz 16-bit 单声道 PCM 数据中是否包含有效人声。"""
    if webrtcvad is None or not raw_pcm_16k:
        return True
    vad = webrtcvad.Vad(3)  # 灵敏度 0~3（3 最严格过滤静音）
    frame_duration_ms = 30
    frame_bytes = int(16000 * frame_duration_ms / 1000) * 2  # 16-bit = 2 bytes/sample
    for offset in range(0, len(raw_pcm_16k) - frame_bytes + 1, frame_bytes):
        frame = raw_pcm_16k[offset : offset + frame_bytes]
        if vad.is_speech(frame, 16000):
            return True
    return False


def recognize_speech(wav_path: str) -> tuple[str, str]:
    """语音识别：优先 Vosk 本地离线识别，模型缺失/异常时回退 Google Web Speech API。"""
    if vosk_model is not None:
        try:
            with wave.open(wav_path, "rb") as wf:
                rec = KaldiRecognizer(vosk_model, 16000)
                rec.AcceptWaveform(wf.readframes(wf.getnframes()))
            text = (json.loads(rec.FinalResult()).get("text") or "").replace(" ", "")
            if not text:
                raise sr.UnknownValueError()
            return text, "vosk"
        except sr.UnknownValueError:
            raise
        except Exception as exc:
            print(f"[ASR] Vosk 识别异常，回退 Google: {exc}")

    recognizer = sr.Recognizer()
    with sr.AudioFile(wav_path) as source:
        audio_data = recognizer.record(source)
    return recognizer.recognize_google(audio_data, language="zh-CN"), "google"


@app.route("/")
def index():
    """渲染前端页面。"""
    return render_template("index.html", default_tts=tts_service.default_engine, default_model=llm_client.model)


@app.route("/health")
def health():
    """REST 健康检查（含 llama-server、Vosk、ffmpeg 连通与可用状态）。"""
    llm_base = os.getenv("LLAMA_API_BASE", "http://127.0.0.1:8080/v1").rsplit("/v1", 1)[0]
    try:
        r = requests.get(f"{llm_base}/health", timeout=5)
        llm_ok = r.status_code == 200
    except Exception:
        llm_ok = False
    return jsonify(
        {
            "flask": "ok",
            "llama_server": "ok" if llm_ok else "unreachable",
            "vosk": vosk_model is not None,
            "ffmpeg": FFMPEG_EXE is not None,
            "vad": webrtcvad is not None,
            "tts_engine": tts_service.default_engine,
            "model": llm_client.model,
        }
    )


@socketio.on("connect")
def handle_connect():
    print(f"[WS] 客户端 {request.sid} 已连接")
    emit("connection_status", {"status": "connected", "message": "已成功连接到语音助手服务"})


@socketio.on("disconnect")
def handle_disconnect():
    print(f"[WS] 客户端 {request.sid} 已断开")


@socketio.on("clear_history")
def handle_clear_history():
    llm_client.clear_history()
    emit("system_notice", {"message": "已清空后端对话上下文"})


@socketio.on("text_message")
def handle_text_message(data):
    """处理文本消息（前端输入文字）。"""
    data = data or {}
    user_text = (data.get("text") or "").strip()
    if not user_text:
        emit("ai_response", {"text": "请输入有效内容", "audio_base64": None})
        return

    t0 = time.perf_counter()
    switched = llm_client.set_model(data.get("model"))
    if switched:
        emit("system_notice", {"message": f"模型已切换为 {llm_client.model}（上下文已重置）"})

    t_llm_0 = time.perf_counter()
    ai_text = llm_client.chat(user_text)
    llm_ms = round((time.perf_counter() - t_llm_0) * 1000, 1)

    t_tts_0 = time.perf_counter()
    audio_b64, mime = tts_service.generate_audio(
        ai_text,
        engine=data.get("tts_engine"),
        rate=data.get("rate", 0),
        volume=data.get("volume", 100),
    )
    tts_ms = round((time.perf_counter() - t_tts_0) * 1000, 1)
    total_ms = round((time.perf_counter() - t0) * 1000, 1)

    emit(
        "ai_response",
        {
            "text": ai_text,
            "audio_base64": audio_b64,
            "mime": mime,
            "timings": {"asr_ms": 0, "llm_ms": llm_ms, "tts_ms": tts_ms, "total_ms": total_ms},
        },
    )


def _detect_audio_ext(raw_bytes: bytes, mime_type: str | None = None) -> str:
    """根据魔数或 MIME 类型识别音频封装后缀，避免扩展名误导 ffmpeg 解码。"""
    if raw_bytes.startswith(b"RIFF") and b"WAVE" in raw_bytes[:16]:
        return "wav"
    if raw_bytes.startswith(b"OggS"):
        return "ogg"
    if raw_bytes.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if mime_type:
        low = mime_type.lower()
        if "ogg" in low:
            return "ogg"
        if "mp4" in low or "m4a" in low:
            return "mp4"
        if "wav" in low:
            return "wav"
    return "webm"


@socketio.on("voice_message")
def handle_voice_message(data):
    """处理语音消息（base64 解码 → 16kHz 单声道 WAV → VAD → ASR → LLM → TTS）。"""
    data = data or {}
    voice_base64 = data.get("voice_base64", "")
    if not voice_base64:
        emit("ai_response", {"text": "语音数据为空", "audio_base64": None})
        return

    t0 = time.perf_counter()
    raw_bytes = base64.b64decode(voice_base64)
    ext = _detect_audio_ext(raw_bytes, data.get("mime_type"))
    audio_dir = BASE_DIR / "static" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    raw_path = audio_dir / f"raw_{uuid.uuid4().hex[:8]}.{ext}"
    wav_path = audio_dir / f"rec_{uuid.uuid4().hex[:8]}.wav"

    try:
        switched = llm_client.set_model(data.get("model"))
        if switched:
            emit("system_notice", {"message": f"模型已切换为 {llm_client.model}（上下文已重置）"})

        # 1. 解码并转码为 16kHz 16-bit 单声道 WAV（直接调用 ffmpeg 避免 pydub 依赖 ffprobe）
        t_trans_0 = time.perf_counter()
        raw_path.write_bytes(raw_bytes)
        if FFMPEG_EXE:
            proc = subprocess.run(
                [FFMPEG_EXE, "-y", "-i", str(raw_path), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0:
                raise RuntimeError(f"ffmpeg 转码失败: {proc.stderr[-300:]}")
        else:
            audio = AudioSegment.from_file(str(raw_path), format=ext)
            audio = audio.set_channels(1).set_frame_rate(16000).set_sample_width(2)
            audio.export(str(wav_path), format="wav")
        transcode_ms = round((time.perf_counter() - t_trans_0) * 1000, 1)

        # 2. VAD 静音过滤（步骤 7 优化）
        if data.get("vad_enabled", True):
            with wave.open(str(wav_path), "rb") as wf:
                raw_pcm = wf.readframes(wf.getnframes())
            if not check_voice_activity(raw_pcm):
                emit("ai_response", {"text": "未检测到有效语音，请靠近麦克风后重试", "audio_base64": None})
                return

        # 3. 语音识别（Vosk 优先，Google 回退）
        t_asr_0 = time.perf_counter()
        user_text, asr_engine = recognize_speech(str(wav_path))
        asr_ms = round((time.perf_counter() - t_asr_0) * 1000, 1)
        print(f"[ASR/{asr_engine}] 识别结果: {user_text} ({asr_ms}ms)")

        if not user_text.strip():
            emit("ai_response", {"text": "未能识别语音内容，请重试", "audio_base64": None})
            return

        # 4. 大模型对话
        t_llm_0 = time.perf_counter()
        ai_text = llm_client.chat(user_text)
        llm_ms = round((time.perf_counter() - t_llm_0) * 1000, 1)

        # 5. TTS 语音合成
        t_tts_0 = time.perf_counter()
        audio_b64, mime = tts_service.generate_audio(
            ai_text,
            engine=data.get("tts_engine"),
            rate=data.get("rate", 0),
            volume=data.get("volume", 100),
        )
        tts_ms = round((time.perf_counter() - t_tts_0) * 1000, 1)
        total_ms = round((time.perf_counter() - t0) * 1000, 1)

        emit(
            "ai_response",
            {
                "text": ai_text,
                "audio_base64": audio_b64,
                "mime": mime,
                "recognized_text": user_text,
                "asr_engine": asr_engine,
                "timings": {
                    "transcode_ms": transcode_ms,
                    "asr_ms": asr_ms,
                    "llm_ms": llm_ms,
                    "tts_ms": tts_ms,
                    "total_ms": total_ms,
                },
            },
        )
    except sr.UnknownValueError:
        emit("ai_response", {"text": "未能识别语音，请重试", "audio_base64": None})
    except sr.RequestError as exc:
        emit("ai_response", {"text": f"语音识别服务异常：{exc}", "audio_base64": None})
    except Exception as exc:
        print(f"[Voice] 处理失败: {exc}")
        emit("ai_response", {"text": f"语音处理失败：{exc}", "audio_base64": None})
    finally:
        raw_path.unlink(missing_ok=True)
        wav_path.unlink(missing_ok=True)


if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "0.0.0.0")
    port = int(os.getenv("FLASK_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    print(f"启动服务: http://{host}:{port}")
    socketio.run(app, host=host, port=port, debug=debug, use_reloader=False, allow_unsafe_werkzeug=True)
