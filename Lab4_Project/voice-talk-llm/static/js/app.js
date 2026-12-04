// Lab 4 语音大模型交互系统前端逻辑
const socket = io();

const chatContainer = document.getElementById('chatContainer');
const textInput = document.getElementById('textInput');
const sendBtn = document.getElementById('sendBtn');
const voiceBtn = document.getElementById('voiceBtn');
const voiceStatus = document.getElementById('voiceStatus');
const connectionStatus = document.getElementById('connectionStatus');
const modelSelect = document.getElementById('modelSelect');
const ttsSelect = document.getElementById('ttsSelect');
const rateRange = document.getElementById('rateRange');
const rateVal = document.getElementById('rateVal');
const volRange = document.getElementById('volRange');
const volVal = document.getElementById('volVal');
const vadToggle = document.getElementById('vadToggle');
const autoplayToggle = document.getElementById('autoplayToggle');
const clearBtn = document.getElementById('clearBtn');
const audioFileInput = document.getElementById('audioFileInput');
const uploadAudioBtn = document.getElementById('uploadAudioBtn');

const HISTORY_KEY = 'voiceTalkChatHistory';
let isRecording = false;
let mediaRecorder = null;
let activeStream = null;
let audioChunks = [];
let pendingVoiceUserEl = null;

// 初始化默认设置
(function initDefaults() {
    const defTts = document.body.dataset.defaultTts;
    const defModel = document.body.dataset.defaultModel;
    if (defTts && [...ttsSelect.options].some(o => o.value === defTts)) {
        ttsSelect.value = defTts;
    }
    if (defModel && [...modelSelect.options].some(o => o.value === defModel)) {
        modelSelect.value = defModel;
    }
})();

rateRange.addEventListener('input', () => { rateVal.textContent = rateRange.value; });
volRange.addEventListener('input', () => { volVal.textContent = volRange.value; });

// -------------------------- WebSocket 事件处理 --------------------------
socket.on('connection_status', (data) => {
    if (data.status === 'connected') {
        connectionStatus.innerHTML = '<span class="status-dot online"></span> 已连接';
        addSystemMessage('已成功连接到服务器，可以开始对话！');
    }
});

socket.on('system_notice', (data) => {
    if (data && data.message) {
        addSystemMessage(data.message);
    }
});

socket.on('ai_response', (data) => {
    const { text, audio_base64, mime, recognized_text, asr_engine, timings } = data || {};

    if (recognized_text && pendingVoiceUserEl) {
        const recognizedEl = document.createElement('div');
        recognizedEl.className = 'recognized-text';
        recognizedEl.textContent = `识别结果 (${asr_engine || 'asr'})：${recognized_text}`;
        pendingVoiceUserEl.appendChild(recognizedEl);
        pendingVoiceUserEl = null;
    }

    const aiEl = addAIMessage(text || '（无响应内容）', timings);
    saveChatHistory({ type: 'ai', content: text || '', recognized_text });

    voiceStatus.textContent = '点击开始录音';

    if (audio_base64 && autoplayToggle.checked) {
        playAudio(audio_base64, mime || 'audio/wav', aiEl);
    } else if (audio_base64) {
        appendManualPlayBtn(aiEl, audio_base64, mime || 'audio/wav');
    }
});

socket.on('connect_error', (err) => {
    connectionStatus.innerHTML = '<span class="status-dot offline"></span> 连接错误';
    addSystemMessage(`连接错误：${err.message}`);
});

socket.on('disconnect', () => {
    connectionStatus.innerHTML = '<span class="status-dot offline"></span> 连接断开';
    addSystemMessage('与服务器的连接已断开，请检查后端服务是否运行');
});

// -------------------------- 文本消息处理 --------------------------
sendBtn.addEventListener('click', sendTextMessage);
textInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') sendTextMessage();
});

function sendTextMessage() {
    const text = textInput.value.trim();
    if (!text) return;

    addUserMessage(text);
    saveChatHistory({ type: 'user', content: text });
    textInput.value = '';

    socket.emit('text_message', {
        text,
        model: modelSelect.value,
        tts_engine: ttsSelect.value,
        rate: Number(rateRange.value),
        volume: Number(volRange.value),
    });
}

// -------------------------- 语音消息处理 --------------------------
voiceBtn.addEventListener('click', toggleRecording);

if (uploadAudioBtn && audioFileInput) {
    uploadAudioBtn.addEventListener('click', () => audioFileInput.click());
    audioFileInput.addEventListener('change', (e) => {
        const file = e.target.files && e.target.files[0];
        if (file) {
            sendAudioPayload(file, file.type);
            audioFileInput.value = '';
        }
    });
}

function sendAudioPayload(audioBlob, mimeType) {
    if (!socket.connected) {
        addSystemMessage('尚未连接到语音服务后端，请确认服务已启动后重试');
        voiceStatus.textContent = '点击开始录音';
        return;
    }
    if (!audioBlob || audioBlob.size < 100) {
        addSystemMessage('未录到有效音频，请点击后稍微说话再结束');
        voiceStatus.textContent = '点击开始录音';
        return;
    }
    const reader = new FileReader();
    reader.onload = (e) => {
        const base64 = e.target.result.split(',')[1];
        pendingVoiceUserEl = addUserMessage('[语音消息]');
        saveChatHistory({ type: 'user', content: '[语音消息]' });
        voiceStatus.textContent = '正在识别与生成...';
        socket.emit('voice_message', {
            voice_base64: base64,
            mime_type: mimeType || audioBlob.type || 'audio/webm',
            model: modelSelect.value,
            tts_engine: ttsSelect.value,
            rate: Number(rateRange.value),
            volume: Number(volRange.value),
            vad_enabled: vadToggle.checked,
        });
    };
    reader.readAsDataURL(audioBlob);
}

function toggleRecording() {
    if (!socket.connected) {
        addSystemMessage('尚未连接到语音服务后端，请确认服务已启动后重试');
        return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
        addSystemMessage('当前浏览器不支持 MediaRecorder 录音接口，请使用 Chrome 或 Edge 访问 localhost');
        return;
    }
    if (isRecording) {
        stopRecording();
    } else {
        startRecording();
    }
}

async function startRecording() {
    try {
        activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const preferredMime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus']
            .find(t => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
        mediaRecorder = preferredMime ? new MediaRecorder(activeStream, { mimeType: preferredMime }) : new MediaRecorder(activeStream);
        audioChunks = [];

        mediaRecorder.ondataavailable = (e) => {
            if (e.data && e.data.size > 0) audioChunks.push(e.data);
        };

        mediaRecorder.onstop = () => {
            if (activeStream) {
                activeStream.getTracks().forEach(track => track.stop());
                activeStream = null;
            }
            const usedMime = mediaRecorder.mimeType || 'audio/webm';
            const audioBlob = new Blob(audioChunks, { type: usedMime });
            sendAudioPayload(audioBlob, usedMime);
        };

        mediaRecorder.start(250);
        isRecording = true;
        voiceBtn.classList.add('recording');
        voiceStatus.textContent = '正在录音...（再次点击停止）';
        addSystemMessage('开始录音，请说话...');
    } catch (error) {
        if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError') {
            addSystemMessage('权限被拒绝：请在浏览器地址栏允许麦克风访问权限（仍可继续使用文本对话）');
        } else {
            addSystemMessage(`录音启动失败：${error.message}`);
        }
    }
}

function stopRecording() {
    if (!mediaRecorder || mediaRecorder.state === 'inactive') return;
    isRecording = false;
    voiceBtn.classList.remove('recording');
    voiceStatus.textContent = '录音已停止，正在识别与生成...';
    mediaRecorder.stop();
}

// -------------------------- 界面渲染与历史记录 --------------------------
function addSystemMessage(text) {
    const el = document.createElement('div');
    el.className = 'message system-message';
    const p = document.createElement('p');
    p.textContent = text;
    el.appendChild(p);
    chatContainer.appendChild(el);
    scrollToBottom();
    return el;
}

function addUserMessage(text) {
    const el = document.createElement('div');
    el.className = 'message user-message';
    const p = document.createElement('p');
    p.textContent = text;
    el.appendChild(p);
    chatContainer.appendChild(el);
    scrollToBottom();
    return el;
}

function addAIMessage(text, timings) {
    const el = document.createElement('div');
    el.className = 'message ai-message';
    const p = document.createElement('p');
    p.textContent = text;
    el.appendChild(p);

    if (timings && typeof timings.total_ms === 'number') {
        const meta = document.createElement('div');
        meta.className = 'latency-meta';
        const parts = [];
        if (timings.transcode_ms) parts.push(`转码 ${timings.transcode_ms}ms`);
        if (timings.asr_ms) parts.push(`ASR ${timings.asr_ms}ms`);
        parts.push(`LLM ${timings.llm_ms}ms`);
        parts.push(`TTS ${timings.tts_ms}ms`);
        parts.push(`总计 ${timings.total_ms}ms`);
        meta.textContent = `耗时：${parts.join(' | ')}`;
        el.appendChild(meta);
    }

    chatContainer.appendChild(el);
    scrollToBottom();
    return el;
}

function scrollToBottom() {
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

function saveChatHistory(message) {
    try {
        const history = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
        history.push({ ...message, time: new Date().toISOString() });
        localStorage.setItem(HISTORY_KEY, JSON.stringify(history.slice(-40)));
    } catch (_) { /* ignore storage errors */ }
}

function loadChatHistory() {
    try {
        const history = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
        if (history.length > 0) {
            history.forEach(msg => {
                if (msg.type === 'user') addUserMessage(msg.content);
                else if (msg.type === 'ai') addAIMessage(msg.content);
            });
            addSystemMessage(`已恢复最近 ${history.length} 条本地聊天记录`);
        }
    } catch (_) { /* ignore */ }
}

clearBtn.addEventListener('click', () => {
    localStorage.removeItem(HISTORY_KEY);
    chatContainer.innerHTML = '';
    addSystemMessage('已清空本地聊天记录');
    socket.emit('clear_history');
});

// -------------------------- 音频播放 --------------------------
function playAudio(audioBase64, mime, targetEl) {
    try {
        const audio = new Audio(`data:${mime};base64,${audioBase64}`);
        audio.play().catch((error) => {
            addSystemMessage(`音频自动播放被拦截：${error.message}（可点击下方手动播放）`);
            if (targetEl) appendManualPlayBtn(targetEl, audioBase64, mime, audio);
        });
    } catch (error) {
        addSystemMessage(`音频处理失败：${error.message}`);
    }
}

function appendManualPlayBtn(targetEl, audioBase64, mime, existingAudio) {
    const audio = existingAudio || new Audio(`data:${mime};base64,${audioBase64}`);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'play-btn';
    btn.innerHTML = '<i class="fas fa-play"></i> 手动播放';
    btn.addEventListener('click', () => audio.play());
    targetEl.appendChild(btn);
}

// -------------------------- 启动检查 --------------------------
document.addEventListener('DOMContentLoaded', () => {
    loadChatHistory();
    if (!window.MediaRecorder) {
        addSystemMessage('提示：您的浏览器不支持 MediaRecorder API，语音功能可能无法使用');
    }
    if (!window.SpeechRecognition && !window.webkitSpeechRecognition) {
        addSystemMessage('提示：浏览器未提供 Web Speech API（当前系统采用后端 Vosk/SpeechRecognition 识别，不受影响）');
    }
});
