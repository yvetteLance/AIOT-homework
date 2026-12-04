# Lab 4 - TRAE IDE 开发语音大模型交互项目实验

基于 **Flask + Flask-SocketIO (threading) + llama.cpp (`llama-server`) + Vosk/SpeechRecognition + Windows SAPI/edge-tts** 的浏览器端实时语音大模型交互系统。

## 目录结构

```text
Lab4_Project/
├── start-llm-server.bat           # 启动本地 llama-server (端口 8080, 复用 Lab2 模型)
└── voice-talk-llm/
    ├── .venv/                     # Python 3.11 虚拟环境
    ├── models/                    # Vosk 中文离线识别模型 (vosk-model-small-cn-0.22)
    ├── templates/index.html       # 前端主页面（含模型切换、TTS/语速/音量/VAD 控件）
    ├── static/
    │   ├── css/style.css          # 响应式渐变界面与录音动画样式
    │   ├── js/app.js              # WebSocket 通信、MediaRecorder 录音、localStorage 历史
    │   └── audio/                 # 临时音频缓存目录
    ├── .env                       # 本地运行配置
    ├── .env.example               # 脱敏配置模板
    ├── requirements.txt           # Python 依赖清单
    └── app.py                     # Flask + WebSocket 后端服务
```

## 快速启动

1. **启动大模型推理服务**（在 `Lab4_Project/` 目录运行，保持窗口开启）：
   ```bat
   start-llm-server.bat
   ```
   如需加载更轻量的 0.8B 模型：`start-llm-server.bat 0.8b`。

2. **启动语音交互 Web 服务**（在 `voice-talk-llm/` 目录运行）：
   ```bat
   .venv\Scripts\python.exe app.py
   ```
   浏览器访问 `http://127.0.0.1:5000`（使用 Chrome / Edge，允许麦克风权限），健康检查接口为 `http://127.0.0.1:5000/health`。
