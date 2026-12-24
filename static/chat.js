// 全局变量
let currentSessionId = null; // 当前会话 ID
let isResponseInProgress = false; // 是否正在处理响应
let socket = null; // WebSocket 连接

// DOM 元素
const chatHistory = document.getElementById('chatHistory'); // 聊天历史容器
const chatInput = document.getElementById('chatInput'); // 输入框
const sendBtn = document.getElementById('sendBtn'); // 发送按钮
const sourceFilter = document.getElementById('sourceFilter'); // 学科过滤器
const historyList = document.getElementById('historyList'); // 历史列表
const sessionInfo = document.getElementById('sessionInfo'); // 会话信息
const newSessionBtn = document.getElementById('newSessionBtn'); // 新会话按钮
const clearHistoryBtn = document.getElementById('clearHistoryBtn'); // 清除历史按钮
const loadingOverlay = document.getElementById('loadingOverlay'); // 加载遮罩

// API URL 前缀，根据部署环境调整
const API_BASE_URL = ''; // 如果 API 和前端在同一域，可以留空

// 将 API 返回值统一转为 Markdown 可解析的字符串
function toMarkdownHtml(content) {
    if (content == null) return '';
    if (Array.isArray(content)) {
        content = content.join('');
    } else if (typeof content !== 'string') {
        content = String(content);
    }
    return marked.parse(content);
}

let sessionBusy = false;
let storage;
try { storage = window.localStorage; } catch (_) { storage = null; }
const sessions = new SessionStore(storage);
const historyStatus = document.getElementById('historyStatus');

function renderSessions() {
    historyList.replaceChildren();
    for (const session of sessions.sessions) {
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'history-item' + (session.id === currentSessionId ? ' active' : '');
        item.setAttribute('aria-current', session.id === currentSessionId ? 'true' : 'false');
        item.disabled = sessionBusy || isResponseInProgress;
        const title = document.createElement('div');
        title.className = 'history-question';
        title.textContent = session.title || `新会话 ${session.id.slice(0, 8)}`;
        title.title = title.textContent;
        const count = document.createElement('div');
        count.className = 'history-answer';
        count.textContent = `最近 ${session.count || 0} 轮对话`;
        item.append(title, count);
        item.addEventListener('click', () => switchSession(session.id));
        historyList.appendChild(item);
    }
    if (sessions.unavailable) {
        historyStatus.textContent = '浏览器存储不可用，会话入口暂存于本页，刷新可能丢失。';
    }
}

function updateControls() {
    const busy = sessionBusy || isResponseInProgress;
    newSessionBtn.disabled = busy;
    clearHistoryBtn.disabled = busy || !currentSessionId;
    sendBtn.disabled = busy || !currentSessionId;
    chatInput.disabled = busy || !currentSessionId;
    renderSessions();
}

function activateSession(id) {
    currentSessionId = id;
    sessions.select(id);
    sessionInfo.textContent = `会话ID: ${id.slice(0, 8)}...`;
    chatInput.value = '';
    clearChatHistory();
}

document.addEventListener('DOMContentLoaded', async () => {
    clearChatHistory();
    chatHistory.addEventListener('click', event => {
        const starter = event.target.closest('[data-prompt]');
        if (!starter || sessionBusy || isResponseInProgress) return;
        chatInput.value = starter.dataset.prompt;
        chatInput.focus();
    });
    sendBtn.addEventListener('click', sendMessage);
    chatInput.addEventListener('keydown', e => {
        if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
            e.preventDefault();
            sendMessage();
        }
    });
    newSessionBtn.addEventListener('click', createNewSession);
    clearHistoryBtn.addEventListener('click', clearHistory);
    updateControls();
    await Promise.all([
        loadSources(),
        sessions.active ? switchSession(sessions.active) : createNewSession()
    ]);
});

async function switchSession(id) {
    if (sessionBusy || isResponseInProgress) return;
    sessionBusy = true;
    historyStatus.textContent = '';
    activateSession(id);
    updateControls();
    try { await loadHistory(true); }
    finally { sessionBusy = false; updateControls(); }
}

async function createNewSession() {
    if (sessionBusy || isResponseInProgress) return;
    sessionBusy = true;
    historyStatus.textContent = '';
    updateControls();
    try {
        const response = await fetch(`${API_BASE_URL}/api/create_session`, {method: 'POST'});
        if (!response.ok) throw new Error('创建会话失败');
        const data = await response.json();
        if (typeof data.session_id !== 'string' || !/^[\w-]{1,36}$/.test(data.session_id)) {
            throw new Error('服务器返回的会话 ID 无效');
        }
        sessions.add(data.session_id);
        activateSession(data.session_id);
    } catch (error) {
        historyStatus.textContent = '创建会话失败，请重试；已有会话仍保留。';
    } finally { sessionBusy = false; updateControls(); }
}

async function loadSources() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/sources`);

        if (!response.ok) {
            throw new Error('获取学科类别失败');
        }

        const data = await response.json();

        // 清空现有选项
        sourceFilter.innerHTML = '<option value="">全部学科</option>';

        // 添加学科类别选项
        data.sources.forEach(source => {
            const option = document.createElement('option');
            option.value = source;
            option.textContent = source;
            sourceFilter.appendChild(option);
        });

    } catch (error) {
        console.error('加载学科类别错误:', error);
    }
}

// Fetch only the selected conversation; never replace the session registry.
async function loadHistory(showMessages = false) {
    const id = currentSessionId;
    if (!id) return;
    try {
        const response = await fetch(`${API_BASE_URL}/api/history/${encodeURIComponent(id)}`);
        if (!response.ok) throw new Error('获取历史记录失败');
        const data = await response.json();
        if (!Array.isArray(data.history)) throw new Error('历史记录格式错误');
        const existing = sessions.sessions.find(s => s.id === id);
        sessions.update(id, {
            count: data.history.length,
            title: existing?.title || data.history[0]?.question || ''
        });
        if (showMessages && currentSessionId === id) {
            clearChatHistory();
            data.history.forEach(item => {
                addMessage('user', item.question);
                addMessage('system', item.answer);
            });
        }
        renderSessions();
    } catch (error) {
        historyStatus.textContent = '历史加载失败，会话入口已保留，点击会话可重试。';
    }
}

async function clearHistory() {
    if (!currentSessionId || sessionBusy || isResponseInProgress) return;
    if (!window.confirm('只清空当前会话的对话内容？其他会话将保留。')) return;
    sessionBusy = true;
    updateControls();
    try {
        const response = await fetch(`${API_BASE_URL}/api/history/${encodeURIComponent(currentSessionId)}`, {
            method: 'DELETE'
        });
        if (!response.ok) throw new Error('清除历史记录失败');
        sessions.update(currentSessionId, {title: '', count: 0});
        historyStatus.textContent = '';
        clearChatHistory();
    } catch (error) {
        historyStatus.textContent = '清空失败，请重试。';
    } finally { sessionBusy = false; updateControls(); }
}

function clearChatHistory() {
    chatHistory.innerHTML = `
        <section class="welcome">
            <div class="welcome-kicker"><span></span> LEARN SOMETHING NEW</div>
            <div class="welcome-emblem" aria-hidden="true">✳</div>
            <h1>好问题，<br>是探索的<span>第一步。</span></h1>
            <p>你好，我是 EduRAG。将复杂知识拆解成清晰答案，<br class="desktop-break">陪你从一个疑问，走向一次新的理解。</p>
            <div class="starter-grid">
                <button class="starter" data-prompt="请用通俗的语言解释 RAG 的工作原理"><span class="starter-icon">✧</span><strong>理解一个概念</strong><span>RAG 是如何工作的？</span><b aria-hidden="true">↗</b></button>
                <button class="starter" data-prompt="Ubuntu 中如何安装 Selenium？请给出具体步骤"><span class="starter-icon">⌘</span><strong>解决实际问题</strong><span>在 Ubuntu 中安装 Selenium</span><b aria-hidden="true">↗</b></button>
                <button class="starter" data-prompt="帮我梳理 Java 多线程的核心知识点和学习顺序"><span class="starter-icon">≋</span><strong>梳理学习思路</strong><span>从哪里开始学习 Java 多线程？</span><b aria-hidden="true">↗</b></button>
            </div>
            <div class="welcome-bottom">保持好奇，让知识触手可及 <span>↘</span></div>
        </section>`;
}

// 发送消息
async function sendMessage() {
    const query = chatInput.value.trim();
    const filter = sourceFilter.value;

    if (!query || !currentSessionId || sessionBusy || isResponseInProgress) return;
    const requestSessionId = currentSessionId;

    // 重置输入框
    chatInput.value = '';
    chatInput.style.height = 'auto';

    // 添加用户消息到聊天窗口
    addMessage('user', query);

    // 设置正在响应标志
    isResponseInProgress = true;
    const entry = sessions.sessions.find(s => s.id === requestSessionId);
    if (!entry.title) sessions.update(requestSessionId, {title: query});
    updateControls();

    // 添加正在输入指示器
    const typingIndicator = document.createElement('div');
    typingIndicator.className = 'typing-indicator';
    typingIndicator.innerHTML = '<span></span><span></span><span></span>';
    chatHistory.appendChild(typingIndicator);

    // 滚动到底部
    scrollToBottom();

    try {
        // 发送查询请求
        const response = await fetch(`${API_BASE_URL}/api/query`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                query: query,
                source_filter: filter,
                session_id: requestSessionId
            })
        });

        if (!response.ok) {
            throw new Error('查询失败');
        }

        const data = await response.json();

        // 移除输入指示器
        if (typingIndicator.parentNode) {
            chatHistory.removeChild(typingIndicator);
        }

        // 如果需要流式输出，使用 WebSocket
        if (data.is_streaming) {
            // 创建系统消息容器，但内容为空
            const messageElement = document.createElement('div');
            messageElement.className = 'message system-message';

            const contentElement = document.createElement('div');
            contentElement.className = 'message-content';
            contentElement.innerHTML = ''; // 初始化为空

            messageElement.appendChild(contentElement);
            chatHistory.appendChild(messageElement);

            // 建立 WebSocket 连接进行流式输出
            await handleStreamingResponse(query, filter, contentElement, requestSessionId);
        } else {
            // 直接添加格式化后的答案
            addMessage('system', data.answer);
        }

        // 重新加载历史记录
        await loadHistory();

    } catch (error) {
        console.error('发送消息错误:', error);

        // 移除输入指示器
        if (typingIndicator.parentNode) {
            chatHistory.removeChild(typingIndicator);
        }

        // 添加错误消息
        addMessage('system', `抱歉，发生错误: ${error.message}`);
    } finally {
        // 清除正在响应标志
        isResponseInProgress = false;
        updateControls();

        // 滚动到底部
        scrollToBottom();
    }
}

// 处理流式响应
async function handleStreamingResponse(query, filter, contentElement, requestSessionId) {
    // 关闭现有连接
    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.close();
    }

    return new Promise((resolve, reject) => {
        // WebSocket URL
        const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${wsProtocol}//${window.location.host}${API_BASE_URL}/api/stream`;

        // 创建 WebSocket 连接
        socket = new WebSocket(wsUrl);

        let accumulatedContent = ''; // 累积流式内容
        let completed = false;

        // 连接建立时
        socket.onopen = function() {
            console.log('WebSocket 连接已建立');

            // 发送查询请求
            socket.send(JSON.stringify({
                query: query,
                source_filter: filter,
                session_id: requestSessionId
            }));
        };

        // 接收消息时
        socket.onmessage = function(event) {
            const data = JSON.parse(event.data);

            switch (data.type) {
                case 'start':
                    console.log('流式响应开始');
                    break;

                case 'token':
                    // 追加 token 到内容
                    const token = Array.isArray(data.token) ? data.token.join('') : String(data.token ?? '');
                    accumulatedContent += token;
                    contentElement.innerHTML = toMarkdownHtml(accumulatedContent);
                    scrollToBottom();
                    break;

                case 'end':
                    completed = true;
                    console.log('流式响应结束');
                    socket.close();
                    resolve();
                    break;

                case 'error':
                    console.error('流式响应错误:', data.error);
                    contentElement.innerHTML += `<p>[错误: ${data.error}]</p>`;
                    socket.close();
                    reject(new Error(data.error));
                    break;
            }
        };

        // 发生错误时
        socket.onerror = function(error) {
            console.error('WebSocket 错误:', error);
            contentElement.innerHTML += '<p>[连接错误]</p>';
            reject(error);
        };

        // 连接关闭时
        socket.onclose = function() {
            console.log('WebSocket 连接已关闭');
            if (!completed) reject(new Error('连接中断，回答未完成，请重试'));
        };
    });
}

// 添加消息到聊天窗口（支持 Markdown 格式）
function addMessage(type, content) {
    const messageElement = document.createElement('div');
    messageElement.className = `message ${type === 'user' ? 'user-message' : 'system-message'}`;

    const contentElement = document.createElement('div');
    contentElement.className = 'message-content';
    // 使用 marked.js 解析 Markdown 格式（支持换行和代码块）
    contentElement.innerHTML = toMarkdownHtml(content);

    messageElement.appendChild(contentElement);
    chatHistory.appendChild(messageElement);

    // 滚动到底部
    scrollToBottom();
}

// 滚动到底部
function scrollToBottom() {
    chatHistory.scrollTop = chatHistory.scrollHeight;
}
