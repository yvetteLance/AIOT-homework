// 后端代理服务地址（与 backend/server.js 的 PORT 一致）
const API_URL = 'http://localhost:3001/api/chat';
const DIRECT_LLAMA_URL = 'http://localhost:8080/v1/chat/completions';
const STORAGE_KEY = 'lab2_llm_chat_history';
const THEME_KEY = 'lab2_llm_chat_theme';

// 对话上下文存储（多轮对话关键）
let chatHistory = [];
let isGenerating = false;

const messageListEl = document.getElementById('message-list');
const userInputEl = document.getElementById('user-input');
const sendBtnEl = document.getElementById('send-btn');
const tempEl = document.getElementById('temperature');
const tempValueEl = document.getElementById('temperature-value');
const maxTokensEl = document.getElementById('max-tokens');
const turnCountEl = document.getElementById('turn-count');
const themeToggleEl = document.getElementById('theme-toggle');
const clearBtnEl = document.getElementById('clear-btn');
const apiModeEl = document.getElementById('api-mode');
const checkStatusBtnEl = document.getElementById('check-status-btn');
const statusDotEl = document.getElementById('status-dot');
const statusTextEl = document.getElementById('status-text');
const errorBannerEl = document.getElementById('error-banner');
const errorTextEl = document.getElementById('error-text');
const errorCloseEl = document.getElementById('error-close');

function getActiveEndpoint() {
  return apiModeEl.value === 'direct' ? DIRECT_LLAMA_URL : API_URL;
}

function showError(msg) {
  errorTextEl.textContent = msg;
  errorBannerEl.classList.remove('hidden');
}

function hideError() {
  errorBannerEl.classList.add('hidden');
  errorTextEl.textContent = '';
}

function updateTurnCount() {
  const turns = chatHistory.filter((m) => m.role === 'user').length;
  turnCountEl.textContent = String(turns);
}

function removeEmptyHint() {
  const hint = document.getElementById('empty-hint');
  if (hint) hint.remove();
}

function saveHistory() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(chatHistory));
  } catch (_) {
    // 忽略本地存储空间限制
  }
}

function loadHistory() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed) || parsed.length === 0) return;
    chatHistory = parsed;
    for (const item of chatHistory) {
      renderMessage(item.role, item.content);
    }
    updateTurnCount();
  } catch (_) {
    chatHistory = [];
  }
}

// 渲染消息到界面（辅助函数）
function renderMessage(role, content) {
  removeEmptyHint();
  const messageElement = document.createElement('div');
  messageElement.className = `message ${role}`;
  messageElement.textContent = content;
  messageListEl.appendChild(messageElement);
  messageListEl.scrollTop = messageListEl.scrollHeight;
  return messageElement;
}

function setSendingState(sending) {
  isGenerating = sending;
  sendBtnEl.disabled = sending;
  sendBtnEl.textContent = sending ? '生成中...' : '发送';
}

// 发送消息函数（核心逻辑）
async function sendMessage() {
  if (isGenerating) return;

  const userInput = userInputEl.value.trim();
  if (!userInput) return;

  hideError();

  // 添加用户消息到历史和界面
  chatHistory.push({ role: 'user', content: userInput });
  renderMessage('user', userInput);
  updateTurnCount();
  saveHistory();
  userInputEl.value = '';

  const temperature = parseFloat(tempEl.value);
  const rawMaxTokens = parseInt(maxTokensEl.value, 10);
  const max_tokens = Number.isFinite(rawMaxTokens)
    ? Math.min(4096, Math.max(512, rawMaxTokens))
    : 2048;

  setSendingState(true);
  const endpoint = getActiveEndpoint();

  try {
    const payloadBody = {
      messages: chatHistory,
      temperature,
      max_tokens
    };
    if (apiModeEl.value === 'direct') {
      payloadBody.model = 'qwen3.5-0.8b';
      payloadBody.stream = true;
    }

    // 发送请求到后端代理（或直连 llama-server）
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payloadBody)
    });

    if (!response.ok) {
      let errMsg = `模型服务未连接或返回异常（HTTP ${response.status}）`;
      try {
        const errJson = await response.json();
        if (errJson && errJson.error) {
          errMsg = errJson.error;
        }
      } catch (_) {
        // 非 JSON 响应沿用默认提示
      }
      throw new Error(errMsg);
    }

    if (!response.body) {
      throw new Error('浏览器未返回流式响应体');
    }

    // 处理 SSE 流式响应
    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let aiResponse = '';
    let sseBuffer = '';
    let streamDone = false;

    const aiMessageElement = renderMessage('assistant', '');
    aiMessageElement.classList.add('typing-cursor');

    while (!streamDone) {
      const { done, value } = await reader.read();
      if (done) break;

      sseBuffer += decoder.decode(value, { stream: true });
      const lines = sseBuffer.split('\n');
      // 保留最后一段可能尚未接收完整的行
      sseBuffer = lines.pop() || '';

      for (const rawLine of lines) {
        const line = rawLine.trim();
        if (!line || !line.startsWith('data:')) continue; // SSE 数据行以 data: 开头

        const payload = line.slice(5).trim();
        if (payload === '[DONE]') {
          streamDone = true;
          break; // 流结束标记
        }

        try {
          const data = JSON.parse(payload);
          if (data.error) {
            throw new Error(data.error);
          }
          const delta = data.choices?.[0]?.delta?.content;
          if (delta) {
            aiResponse += delta;
            aiMessageElement.textContent = aiResponse;
            messageListEl.scrollTop = messageListEl.scrollHeight;
          }
        } catch (e) {
          if (e instanceof SyntaxError) {
            // 忽略分片导致的非完整 JSON
          } else {
            throw e;
          }
        }
      }
    }

    aiMessageElement.classList.remove('typing-cursor');

    if (!aiResponse) {
      aiMessageElement.textContent = '（模型未返回正文内容，请检查 llama-server 状态或参数设置）';
    } else {
      // 添加 AI 回复到历史
      chatHistory.push({ role: 'assistant', content: aiResponse });
      saveHistory();
    }
  } catch (error) {
    // 发生连接失败等异常时回滚本次未成功响应的用户消息或保留清晰错误提示
    const msg = error.message && error.message.includes('Failed to fetch')
      ? `模型服务或后端代理未连接（请确认 ${endpoint} 可访问）`
      : (error.message || '模型服务未连接');

    showError(msg);
    renderMessage('error', `⚠️ 请求失败：${msg}`);
    // 从上下文中移除未能获得回复的当前提问，避免污染后续多轮对话
    if (chatHistory.length > 0 && chatHistory[chatHistory.length - 1].role === 'user') {
      chatHistory.pop();
      updateTurnCount();
      saveHistory();
    }
  } finally {
    setSendingState(false);
  }
}

async function checkServiceStatus() {
  statusDotEl.className = 'inline-block w-2 h-2 rounded-full bg-amber-400 mr-1';
  statusTextEl.textContent = '检测中...';

  const healthUrl =
    apiModeEl.value === 'direct'
      ? 'http://localhost:8080/v1/models'
      : 'http://localhost:3001/api/health';

  try {
    const resp = await fetch(healthUrl, { method: 'GET' });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    statusDotEl.className = 'inline-block w-2 h-2 rounded-full bg-emerald-500 mr-1';
    statusTextEl.textContent = '服务正常';
    hideError();
  } catch (err) {
    statusDotEl.className = 'inline-block w-2 h-2 rounded-full bg-rose-500 mr-1';
    statusTextEl.textContent = '未连接';
    showError(`服务未连接（${healthUrl}）：${err.message}`);
  }
}

function applyTheme(theme) {
  const root = document.documentElement;
  if (theme === 'dark') {
    root.classList.add('dark');
    themeToggleEl.textContent = '☀️ 浅色模式';
  } else {
    root.classList.remove('dark');
    themeToggleEl.textContent = '🌙 深色模式';
  }
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch (_) {}
}

// 绑定界面事件
sendBtnEl.addEventListener('click', sendMessage);
userInputEl.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

tempEl.addEventListener('input', () => {
  tempValueEl.textContent = tempEl.value;
});

themeToggleEl.addEventListener('click', () => {
  const isDark = document.documentElement.classList.contains('dark');
  applyTheme(isDark ? 'light' : 'dark');
});

clearBtnEl.addEventListener('click', () => {
  if (isGenerating) return;
  chatHistory = [];
  saveHistory();
  updateTurnCount();
  hideError();
  messageListEl.innerHTML = `
    <div id="empty-hint" class="h-full flex flex-col items-center justify-center text-center text-slate-400 dark:text-slate-500 px-4">
      <p class="text-base font-medium mb-1">欢迎使用本地 LLM Chat 系统</p>
      <p class="text-xs sm:text-sm">支持多轮上下文记忆、SSE 流式回复与实时参数调节。输入问题后按 Enter 或点击发送。</p>
    </div>
  `;
});

checkStatusBtnEl.addEventListener('click', checkServiceStatus);
apiModeEl.addEventListener('change', checkServiceStatus);
errorCloseEl.addEventListener('click', hideError);

// 初始化主题与历史记录
const savedTheme = localStorage.getItem(THEME_KEY) || 'dark';
applyTheme(savedTheme);
loadHistory();
