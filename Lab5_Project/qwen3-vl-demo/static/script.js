const imageUpload = document.getElementById('image-upload');
const imageSize = document.getElementById('image-size');
const preview = document.getElementById('preview');
const previewWrap = document.getElementById('preview-wrap');
const imageMeta = document.getElementById('image-meta');
const clearImgBtn = document.getElementById('clear-img-btn');

const startRecordBtn = document.getElementById('start-record');
const stopRecordBtn = document.getElementById('stop-record');
const audioUpload = document.getElementById('audio-upload');
const uploadAudioBtn = document.getElementById('upload-audio-btn');
const voiceTextEl = document.getElementById('voice-text');

const userPrompt = document.getElementById('user-prompt');
const asyncMode = document.getElementById('async-mode');
const sendBtn = document.getElementById('send-btn');
const aiResponse = document.getElementById('ai-response');
const respMeta = document.getElementById('resp-meta');
const healthBadge = document.getElementById('health-badge');

let mediaRecorder = null;
let activeStream = null;
let audioChunks = [];

// 服务健康检查
async function refreshHealth() {
    try {
        const res = await fetch('/health');
        const data = await res.json();
        if (data.flask === 'ok' && data.llama_server === 'ok') {
            healthBadge.textContent = `已连接 (${data.model} · Whisper ${data.whisper_model})`;
            healthBadge.className = 'health-badge ok';
        } else {
            healthBadge.textContent = 'llama-server 未就绪 (8080)';
            healthBadge.className = 'health-badge warn';
        }
    } catch (_) {
        healthBadge.textContent = '后端服务未连接';
        healthBadge.className = 'health-badge warn';
    }
}
refreshHealth();

// 1. 图片选择与本地缩略图预览
imageUpload.addEventListener('change', () => {
    const file = imageUpload.files[0];
    if (!file) {
        resetImagePreview();
        return;
    }
    const url = URL.createObjectURL(file);
    preview.src = url;
    preview.hidden = false;
    previewWrap.hidden = false;
    clearImgBtn.hidden = false;
    const sizeKB = (file.size / 1024).toFixed(1);
    imageMeta.textContent = `文件名：${file.name}（${sizeKB} KB）`;
});

clearImgBtn.addEventListener('click', () => {
    imageUpload.value = '';
    resetImagePreview();
});

function resetImagePreview() {
    preview.src = '';
    preview.hidden = true;
    previewWrap.hidden = true;
    clearImgBtn.hidden = true;
    imageMeta.textContent = '';
}

// 2. 语音转写共享请求（同时服务于实时录音与音频上传）
async function sendAudioToWhisper(blob, filename = 'record.webm') {
    voiceTextEl.textContent = '正在调用 Whisper 识别...';
    const formData = new FormData();
    formData.append('audio', blob, filename);

    try {
        const res = await fetch('/api/voice-to-text', { method: 'POST', body: formData });
        const data = await res.json();
        if (!res.ok || data.error) {
            voiceTextEl.textContent = `识别失败：${data.error || res.status}`;
            return;
        }
        const text = data.text || '';
        voiceTextEl.textContent = text ? `${text}（耗时 ${data.asr_time}s）` : '（未识别到文字）';
        if (text) {
            userPrompt.value = text;
        }
    } catch (_) {
        voiceTextEl.textContent = '网络异常，请检查连接';
    }
}

startRecordBtn.addEventListener('click', async () => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
        voiceTextEl.textContent = '当前浏览器不支持 MediaRecorder，请使用上传音频或 Chrome 访问';
        return;
    }
    try {
        activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        mediaRecorder = new MediaRecorder(activeStream);
        audioChunks = [];
        mediaRecorder.ondataavailable = (e) => {
            if (e.data && e.data.size > 0) audioChunks.push(e.data);
        };
        mediaRecorder.onstop = async () => {
            if (activeStream) {
                activeStream.getTracks().forEach((t) => t.stop());
                activeStream = null;
            }
            const blob = new Blob(audioChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
            await sendAudioToWhisper(blob, 'mic_record.webm');
        };
        mediaRecorder.start(250);
        startRecordBtn.disabled = true;
        stopRecordBtn.disabled = false;
        voiceTextEl.textContent = '正在录音...';
    } catch (err) {
        voiceTextEl.textContent = `麦克风开启失败：${err.message}`;
    }
});

stopRecordBtn.addEventListener('click', () => {
    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
        mediaRecorder.stop();
    }
    startRecordBtn.disabled = false;
    stopRecordBtn.disabled = true;
});

uploadAudioBtn.addEventListener('click', () => audioUpload.click());
audioUpload.addEventListener('change', async () => {
    const file = audioUpload.files[0];
    if (file) {
        await sendAudioToWhisper(file, file.name);
        audioUpload.value = '';
    }
});

// 3. 多模态请求发送（同步 /api/query 或 异步 /generate_async）
sendBtn.addEventListener('click', submitQuery);
userPrompt.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') submitQuery();
});

async function submitQuery() {
    const formData = new FormData();
    formData.append('prompt', userPrompt.value);
    formData.append('image_size', imageSize.value);
    if (imageUpload.files.length > 0) {
        formData.append('image', imageUpload.files[0]);
    }

    sendBtn.disabled = true;
    aiResponse.className = 'response-box';
    aiResponse.textContent = asyncMode.checked ? '已提交异步任务，正在轮询结果...' : '正在推理中，请稍候...';
    respMeta.textContent = '';

    try {
        if (!asyncMode.checked) {
            const res = await fetch('/api/query', { method: 'POST', body: formData });
            const data = await res.json();
            if (!res.ok || data.error) {
                showError(data.error || `请求失败 (${res.status})`);
                return;
            }
            aiResponse.textContent = data.response;
            respMeta.textContent = `尺寸：${data.image_size} | 耗时：${data.response_time} 秒`;
        } else {
            const res = await fetch('/generate_async', { method: 'POST', body: formData });
            const initData = await res.json();
            if (!res.ok || initData.error) {
                showError(initData.error || `异步提交失败 (${res.status})`);
                return;
            }
            const taskId = initData.task_id;
            respMeta.textContent = `task_id: ${taskId} (processing)`;

            for (let i = 0; i < 120; i++) {
                await new Promise((r) => setTimeout(r, 800));
                const poll = await fetch(`/get_async_result/${taskId}`);
                const statusData = await poll.json();
                if (statusData.status === 'completed') {
                    aiResponse.textContent = statusData.result;
                    respMeta.textContent = `异步完成 | 尺寸：${statusData.image_size} | 耗时：${statusData.response_time} 秒`;
                    return;
                }
                if (statusData.status === 'failed') {
                    showError(statusData.error || '异步推理失败');
                    return;
                }
            }
            showError('异步任务轮询超时');
        }
    } catch (_) {
        showError('网络异常，请检查连接');
    } finally {
        sendBtn.disabled = false;
    }
}

function showError(msg) {
    aiResponse.className = 'response-box error';
    aiResponse.textContent = msg;
}
