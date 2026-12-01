const path = require('path');
const express = require('express');
const cors = require('cors');
const axios = require('axios');

const app = express();
const PORT = process.env.PORT || 3001;
const LLAMA_SERVER_BASE = process.env.LLAMA_SERVER_URL || 'http://localhost:8080';

// 跨域配置（允许前端页面访问代理服务）
app.use(cors({ origin: '*' }));
app.use(express.json({ limit: '2mb' }));
// 托管前端静态页面，方便通过 http://localhost:3001 直接访问
app.use(express.static(path.join(__dirname, '../frontend')));

// 健康检查与模型列表代理（便于验证服务状态）
app.get('/api/health', async (req, res) => {
  try {
    const resp = await axios.get(`${LLAMA_SERVER_BASE}/v1/models`, { timeout: 3000 });
    res.json({ ok: true, llamaServer: LLAMA_SERVER_BASE, models: resp.data });
  } catch (error) {
    res.status(503).json({
      ok: false,
      error: '模型服务未连接',
      detail: error.message
    });
  }
});

// 转发前端聊天请求到 llama.cpp 服务器（llama-server）
app.post('/api/chat', async (req, res) => {
  const { messages, temperature, max_tokens, model } = req.body || {};

  if (!Array.isArray(messages) || messages.length === 0) {
    return res.status(400).json({ error: '请求缺少有效的 messages 数组' });
  }

  const parsedTemp = Number.isFinite(Number(temperature)) ? Number(temperature) : 0.7;
  const parsedMaxTokens = Number.isFinite(Number(max_tokens)) ? parseInt(max_tokens, 10) : 2048;

  try {
    // 调用 llama-server 的 OpenAI 兼容接口（Qwen3.5-0.8B）
    const response = await axios.post(
      `${LLAMA_SERVER_BASE}/v1/chat/completions`,
      {
        model: model || 'qwen3.5-0.8b', // llama-server 默认接受任意模型名
        messages,                       // 完整多轮对话上下文
        stream: true,                   // 启用 SSE 流式输出
        temperature: parsedTemp,
        max_tokens: parsedMaxTokens
      },
      {
        responseType: 'stream',
        headers: { 'Content-Type': 'application/json' },
        timeout: 120000
      }
    );

    // 流式转发响应头
    res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');

    response.data.on('data', (chunk) => {
      res.write(chunk);
    });

    response.data.on('end', () => {
      res.end();
    });

    response.data.on('error', (err) => {
      console.error('[SSE 流错误]', err.message);
      if (!res.writableEnded) {
        res.write(`data: ${JSON.stringify({ error: err.message })}\n\n`);
        res.write('data: [DONE]\n\n');
        res.end();
      }
    });

    // 若前端提前断开连接，销毁上游流
    req.on('close', () => {
      if (response.data && typeof response.data.destroy === 'function') {
        response.data.destroy();
      }
    });
  } catch (error) {
    const isConnErr =
      error.code === 'ECONNREFUSED' ||
      error.code === 'ENOTFOUND' ||
      error.code === 'ETIMEDOUT';

    const message = isConnErr
      ? '模型服务未连接，请检查 llama-server (8080 端口) 是否已启动'
      : `模型请求失败: ${error.message}`;

    console.error('[代理转发错误]', message);

    if (!res.headersSent) {
      res.status(isConnErr ? 502 : 500).json({
        error: message,
        detail: error.message
      });
    } else if (!res.writableEnded) {
      res.end();
    }
  }
});

app.listen(PORT, () => {
  console.log(`代理服务运行在 http://localhost:${PORT}`);
  console.log(`目标推理服务: ${LLAMA_SERVER_BASE}`);
});
