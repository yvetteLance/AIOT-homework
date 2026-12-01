# Lab 2 - TRAE IDE 集成 llama.cpp LLM Chat 网页系统

基于 **llama.cpp (`llama-server`) + Qwen3.5-0.8B + Node.js/Express + HTML/Tailwind CSS/JavaScript** 的本地大模型流式对话网页系统，并包含 **LoRA 参数高效微调延伸实验**。

## 目录结构

```text
Lab2_Project/
├── frontend/
│   ├── index.html                  # 响应式聊天界面（Tailwind CSS、深浅色切换、参数控件）
│   ├── chat.js                     # 多轮上下文管理、SSE 流式解析、错误处理与本地记录
│   └── styles.css                  # 补充气泡样式与动画
├── backend/
│   ├── server.js                   # Express API 代理服务（3001 端口，转发至 llama-server 8080）
│   ├── package.json                # 后端依赖配置（express、cors、axios）
│   └── package-lock.json           # 依赖版本锁文件
├── Lab2_picture/                   # 主实验与延伸实验实测截图
├── lab2-ext-lora-finetune/         # 延伸实验：Qwen3.5-0.8B LoRA 微调与 GGUF 挂载部署
│   ├── data/public_chat.jsonl      # 清洗抽样后的 500 条训练数据
│   ├── output/                     # 训练日志与微调前后 8 题对比结果
│   ├── scripts/                    # step0~step4 全套自动化脚本
│   └── README.md                   # 延伸实验独立说明与资源获取方式
└── README.md
```

> **说明**：按照 Git 规范与作业提交要求，仓库中**不包含** `node_modules/`、`llama.cpp-src/` 以及大体积模型权重（`models/*.gguf`、`*.safetensors`）。克隆本仓库后请按下方关联链接一键还原。

## 关联资源获取与还原方式

1. **后端 Node.js 依赖（还原 `backend/node_modules/`）**：
   ```bash
   cd backend
   npm install
   ```
2. **`llama.cpp` 推理工具链**：
   * GitHub Releases：`https://github.com/ggml-org/llama.cpp/releases`（Windows NVIDIA 显卡下载 CUDA x64 预编译包并加入 `PATH`）
3. **主实验模型权重（放入 `models/` 目录）**：
   * `Qwen3.5-0.8B-Q4_K_M.gguf`（约 508 MB）：
     * ModelScope（国内推荐）：`https://modelscope.cn/models/unsloth/Qwen3.5-0.8B-GGUF`
     * Hugging Face：`https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF`
4. **延伸实验环境、模型与数据集**：见 [lab2-ext-lora-finetune/README.md](./lab2-ext-lora-finetune/README.md)

## 快速启动步骤

### 1. 启动 `llama-server` 推理服务（端口 8080）

在 `Lab2_Project` 根目录执行：

```bash
llama-server -m models/Qwen3.5-0.8B-Q4_K_M.gguf --host 0.0.0.0 --port 8080 -c 4096 --jinja --reasoning off
```

看到 `listening on http://0.0.0.0:8080` 即启动成功。

### 2. 启动 Express 后端代理（端口 3001）

```bash
cd backend
npm install
node server.js
```

终端显示 `代理服务运行在 http://localhost:3001` 即启动成功。

### 3. 打开前端页面

浏览器访问 `http://localhost:3001`（Express 已托管前端静态页面），或直接双击打开 `frontend/index.html`。
