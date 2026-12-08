# Lab 5 - Qwen3-VL 多模态 AI 交互系统

基于 `TRAE IDE + llama.cpp (Qwen3-VL-2B-Instruct + mmproj) + Flask + OpenAI Whisper` 构建的本地多模态交互系统，支持 JPG/PNG 多尺寸缩放上传、中英文语音转写与文本联合推理，含同步 `/api/query` 与异步 `/generate_async` 双模式。

## 目录结构

```text
Lab5_Project/
├── models/                     # Qwen3VL-2B-Instruct-Q4_K_M.gguf 与 mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf
├── Lab5_picture/               # 实验截图与性能对比图
├── start-vlm-server.bat        # 一键启动 8080 多模态 llama-server（支持传参 cpu 切换纯 CPU 模式）
└── qwen3-vl-demo/
    ├── .venv/                  # Python 3.11 虚拟环境
    ├── app.py                  # Flask 后端（PIL 图片预处理 / Whisper / 同步与异步接口）
    ├── templates/index.html    # 响应式前端交互页
    ├── static/                 # CSS 样式与前端 JS
    ├── test_api.py             # 图片上传接口测试
    ├── test_voice.py           # 5 轮语音识别准确率测试
    ├── test_voice_image_flow.py# 语音+图片联合推理测试
    ├── test_size_options.py    # 4 种尺寸性能对比测试
    ├── test_model_selection.py # GPU (-ngl 99) vs 纯 CPU (-ngl 0) 对比测试
    └── test_report.csv         # 实测数据汇总表
```

## 快速启动

1. 启动本地多模态大模型服务（端口 `8080`）：
   - GPU 加速模式：`.\start-vlm-server.bat`
   - 纯 CPU 对比模式：`.\start-vlm-server.bat cpu`
2. 启动 Flask 后端与前端页面（端口 `5000`）：
   ```powershell
   cd qwen3-vl-demo
   .\.venv\Scripts\python.exe app.py
   ```
3. 浏览器访问：`http://127.0.0.1:5000`
