# Lab 3 - TRAE IDE 开发 RAG Agent 实验

基于 **Chroma 向量数据库 + 本地 `llama-server`（Qwen3.5-2B-Q4_K_M）** 的检索增强生成（RAG）问答系统。

## 目录结构

```text
Lab3_Project/
├── start-rag-server.bat        # 启动本地 llama-server (端口 8080, 复用 Lab2 模型目录)
├── README.md                   # 本说明文件
└── rag-agent/
    ├── .venv/                  # Python 3.11 虚拟环境
    ├── main.py                 # RAG 主程序 (build / query / chat)
    ├── requirements.txt        # chromadb, pypdf, pymupdf, openai
    ├── prompts/
    │   └── rag_prompt.txt      # 外置提示词模板 ({context} / {query})
    ├── data/                   # 知识库文档 (ESP32-S3 中文手册 + xiaozhi-esp32 文档)
    ├── data_example/           # 课程基础示例知识库备份
    └── chroma_db/              # 向量库持久化目录 (运行 build 后生成，已加入 .gitignore)
```

## 快速启动

1. **启动推理服务**（在 `Lab3_Project/` 目录运行，保持窗口开启）：
   ```bat
   start-rag-server.bat
   ```
   看到监听 `http://127.0.0.1:8080` 即启动成功。

2. **构建向量库**（首次运行或更换 `data/` 文档后必做）：
   ```bat
   cd rag-agent
   .venv\Scripts\python.exe main.py build
   ```

3. **单次检索问答 / 交互模式**：
   ```bat
   .venv\Scripts\python.exe main.py query "什么是 RAG？它的核心流程是什么？"
   .venv\Scripts\python.exe main.py chat
   ```
