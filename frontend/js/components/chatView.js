/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // CHAT & RAG CONVERSATION VIEW
 * Real-time SSE streaming, Markdown parser, Context Inspector Drawer
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';
import { store } from '../state.js';

export function initChatView(container, showToast) {
  container.innerHTML = `
    <div class="chat-container">
      <!-- Main Chat Area -->
      <div class="chat-main">
        
        <!-- Chat Header -->
        <div class="chat-header">
          <div class="chat-model-info">
            <div class="msg-avatar avatar-ai" style="width: 28px; height: 28px; font-size: 12px;">V</div>
            <div>
              <div class="chat-model-name">Ollama LLM (llama3.2)</div>
              <div style="font-size: 11px; color: var(--text-muted); display: flex; align-items: center; gap: 6px;">
                <span style="width: 6px; height: 6px; border-radius: 50%; background: var(--status-online); display: inline-block;"></span>
                <span>RAG Active Memory Injected</span>
              </div>
            </div>
          </div>

          <div style="display: flex; align-items: center; gap: 10px;">
            <button class="vs-btn vs-btn-secondary vs-btn-sm" id="chat-clear-btn" title="Clear conversation history">
              <span>🗑️ Clear</span>
            </button>
            <button class="vs-btn vs-btn-secondary vs-btn-sm" id="chat-toggle-context-btn" title="Toggle Context Drawer">
              <span>🧠 Inspector</span>
            </button>
          </div>
        </div>

        <!-- Messages Feed -->
        <div class="chat-messages" id="chat-messages-feed">
          <!-- Initial Welcome Message -->
          <div class="msg-row msg-ai">
            <div class="msg-avatar avatar-ai">V</div>
            <div class="msg-body">
              <div class="msg-bubble">
                <p><strong>VoidShare AI Engine initialized.</strong></p>
                <p style="margin-top: 6px; color: var(--text-secondary);">
                  I have continuous awareness of your Windows workspace, recent activity logs, and semantic FAISS vector memories. Ask me anything, or instruct me to launch workspaces, summarize tasks, or search history.
                </p>
              </div>
              <div class="msg-meta">
                <span>RAG Ready</span> • <span>0 context tokens</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Input Bar -->
        <div class="chat-input-wrapper">
          <form id="chat-input-form" class="chat-input-bar">
            <textarea 
              id="chat-textarea"
              class="chat-input-field" 
              placeholder="Ask VoidShare anything or give a command... (Shift+Enter for new line)"
              rows="1"
            ></textarea>
            
            <div class="chat-controls">
              <label style="display: flex; align-items: center; gap: 6px; font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); cursor: pointer; user-select: none;">
                <input type="checkbox" id="chat-use-context-chk" checked style="accent-color: var(--accent-cyan);" />
                <span>Context</span>
              </label>

              <button type="submit" class="vs-btn vs-btn-primary vs-btn-sm" id="chat-send-btn">
                <span>Send</span>
                <kbd>↵</kbd>
              </button>
            </div>
          </form>
        </div>

      </div>

      <!-- Context Inspector Drawer -->
      <div class="context-drawer" id="chat-context-drawer">
        <div class="context-drawer-header">
          <div style="font-weight: 600; font-size: 13px; color: var(--text-heading); display: flex; align-items: center; gap: 6px;">
            <span>🧠 RAG Context Inspector</span>
          </div>
          <button class="vs-btn vs-btn-ghost vs-btn-sm" id="context-close-btn" style="padding: 2px 6px;">✕</button>
        </div>

        <div class="context-drawer-content" id="context-drawer-body">
          <!-- Token Meter -->
          <div class="context-item-card">
            <div style="display: flex; justify-content: space-between; font-size: 11px; font-family: var(--font-mono);">
              <span style="color: var(--text-muted);">TOKEN BUDGET</span>
              <span id="drawer-token-count" style="color: var(--accent-cyan); font-weight: 600;">1,280 / 2,048</span>
            </div>
            <div class="context-token-meter">
              <div class="context-token-bar" id="drawer-token-bar" style="width: 62%;"></div>
            </div>
          </div>

          <!-- Active Project Context -->
          <div>
            <div class="context-section-title">📁 Active Project Workspace</div>
            <div class="context-item-card" id="drawer-project-info">
              <div style="font-weight: 600; color: var(--text-heading);" id="drawer-proj-name">jarvis-core</div>
              <div style="font-size: 11.5px; color: var(--text-muted); margin-top: 4px;" id="drawer-proj-files">Active file: api/routes/actions.py</div>
            </div>
          </div>

          <!-- Semantic Vector Matches -->
          <div>
            <div class="context-section-title">⚡ Top FAISS Vector Matches</div>
            <div id="drawer-vector-matches" style="display: flex; flex-direction: column; gap: 8px;">
              <div class="context-item-card" style="font-size: 11.5px;">
                <div style="display: flex; justify-content: space-between; color: var(--accent-teal); font-family: var(--font-mono); font-size: 10px; margin-bottom: 3px;">
                  <span>MATCH 1</span>
                  <span>96% SIMILARITY</span>
                </div>
                <div style="color: var(--text-primary);">Working on FastAPI routes in api/routes/actions.py</div>
              </div>
            </div>
          </div>

          <!-- Raw Context Block -->
          <div>
            <div class="context-section-title">📄 Compiled RAG Prompt Block</div>
            <div id="drawer-raw-context" style="font-size: 10.5px; font-family: var(--font-mono); color: var(--text-muted); background: #06070A; padding: 8px; border-radius: var(--radius-sm); max-height: 160px; overflow-y: auto; white-space: pre-wrap; border: 1px solid var(--border-subtle);">
              Loading compiled context...
            </div>
          </div>

        </div>
      </div>
    </div>
  `;

  // DOM Elements
  const feed = document.getElementById('chat-messages-feed');
  const form = document.getElementById('chat-input-form');
  const textarea = document.getElementById('chat-textarea');
  const useContextChk = document.getElementById('chat-use-context-chk');
  const sendBtn = document.getElementById('chat-send-btn');
  const clearBtn = document.getElementById('chat-clear-btn');
  const toggleContextBtn = document.getElementById('chat-toggle-context-btn');
  const contextDrawer = document.getElementById('chat-context-drawer');
  const contextCloseBtn = document.getElementById('context-close-btn');

  const drawerTokenCount = document.getElementById('drawer-token-count');
  const drawerTokenBar = document.getElementById('drawer-token-bar');
  const drawerProjName = document.getElementById('drawer-proj-name');
  const drawerProjFiles = document.getElementById('drawer-proj-files');
  const drawerVectorMatches = document.getElementById('drawer-vector-matches');
  const drawerRawContext = document.getElementById('drawer-raw-context');

  let isStreaming = false;

  // Toggle Context Drawer
  function toggleDrawer() {
    contextDrawer.classList.toggle('collapsed');
  }

  toggleContextBtn.addEventListener('click', toggleDrawer);
  contextCloseBtn.addEventListener('click', toggleDrawer);

  // Auto-resize textarea
  textarea.addEventListener('input', () => {
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, 120) + 'px';
  });

  textarea.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      form.dispatchEvent(new Event('submit'));
    }
  });

  // Clear Chat
  clearBtn.addEventListener('click', async () => {
    try {
      await api.clearChatHistory();
      feed.innerHTML = `
        <div class="msg-row msg-ai">
          <div class="msg-avatar avatar-ai">V</div>
          <div class="msg-body">
            <div class="msg-bubble"><p>Conversation history cleared.</p></div>
          </div>
        </div>
      `;
      showToast('Chat history cleared', 'info');
    } catch (e) {
      showToast('Failed to clear history: ' + e.message, 'error');
    }
  });

  // Fetch Live Context for Inspector
  async function refreshContextInspector() {
    try {
      const ctx = await api.getContextBlock();
      if (ctx) {
        if (drawerRawContext) drawerRawContext.textContent = ctx.context || 'No active context block.';
        if (drawerTokenCount) {
          const tokens = ctx.tokens || ctx.token_estimate || 0;
          drawerTokenCount.textContent = `${tokens} / 2,048`;
          const pct = Math.min(Math.round((tokens / 2048) * 100), 100);
          drawerTokenBar.style.width = `${pct}%`;
        }
        if (ctx.project && drawerProjName) {
          drawerProjName.textContent = ctx.project;
          drawerProjFiles.textContent = `Active development workspace`;
        }
        if (ctx.semantic_matches && drawerVectorMatches) {
          drawerVectorMatches.innerHTML = ctx.semantic_matches.map((m, i) => `
            <div class="context-item-card" style="font-size: 11.5px;">
              <div style="display: flex; justify-content: space-between; color: var(--accent-teal-bright); font-family: var(--font-mono); font-size: 10px; margin-bottom: 3px;">
                <span>MATCH ${i + 1}</span>
                <span>${Math.round((1 - (m.score || 0)) * 100)}% SIMILARITY</span>
              </div>
              <div style="color: var(--text-primary);">${escapeHtml(m.text || '')}</div>
            </div>
          `).join('');
        }
      }
    } catch {
      // Background context fetch
    }
  }

  // Handle Submit
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const query = textarea.value.trim();
    if (!query || isStreaming) return;

    textarea.value = '';
    textarea.style.height = '24px';
    isStreaming = true;
    sendBtn.disabled = true;

    // Append User Message
    appendUserMessage(query);

    // Append Assistant Placeholder Bubble
    const aiBubble = appendAssistantPlaceholder();

    let fullText = '';

    await api.streamChat(
      query,
      useContextChk.checked,
      (token) => {
        fullText += token;
        renderMarkdownChunk(aiBubble, fullText, true);
        feed.scrollTop = feed.scrollHeight;
      },
      () => {
        isStreaming = false;
        sendBtn.disabled = false;
        renderMarkdownChunk(aiBubble, fullText, false);
        feed.scrollTop = feed.scrollHeight;
        refreshContextInspector();
      },
      (error) => {
        isStreaming = false;
        sendBtn.disabled = false;
        aiBubble.innerHTML = `<span style="color: var(--status-error);">Error: ${escapeHtml(error)}</span>`;
      }
    );
  });

  function appendUserMessage(text) {
    const row = document.createElement('div');
    row.className = 'msg-row msg-user';
    row.innerHTML = `
      <div class="msg-avatar avatar-user">You</div>
      <div class="msg-body">
        <div class="msg-bubble">${escapeHtml(text)}</div>
        <div class="msg-meta"><span>${new Date().toLocaleTimeString()}</span></div>
      </div>
    `;
    feed.appendChild(row);
    feed.scrollTop = feed.scrollHeight;
  }

  function appendAssistantPlaceholder() {
    const row = document.createElement('div');
    row.className = 'msg-row msg-ai';
    row.innerHTML = `
      <div class="msg-avatar avatar-ai">V</div>
      <div class="msg-body">
        <div class="msg-bubble"><span class="streaming-cursor"></span></div>
        <div class="msg-meta">
          <span>RAG Injected</span> • <span>Streaming...</span>
        </div>
      </div>
    `;
    feed.appendChild(row);
    feed.scrollTop = feed.scrollHeight;
    return row.querySelector('.msg-bubble');
  }

  function renderMarkdownChunk(bubbleEl, text, isLive) {
    let parsed = simpleMarkdown(text);
    if (isLive) {
      parsed += '<span class="streaming-cursor"></span>';
    }
    bubbleEl.innerHTML = parsed;
    setupCodeCopyButtons(bubbleEl);
  }

  refreshContextInspector();
}

function setupCodeCopyButtons(container) {
  container.querySelectorAll('pre').forEach(pre => {
    if (!pre.querySelector('.code-copy-btn')) {
      const btn = document.createElement('button');
      btn.className = 'code-copy-btn';
      btn.textContent = 'Copy';
      btn.addEventListener('click', () => {
        const code = pre.querySelector('code')?.textContent || pre.textContent;
        navigator.clipboard.writeText(code);
        btn.textContent = 'Copied!';
        setTimeout(() => { btn.textContent = 'Copy'; }, 2000);
      });
      pre.appendChild(btn);
    }
  });
}

function simpleMarkdown(text) {
  if (!text) return '';
  let md = text
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/```([a-zA-Z]*)\n([\s\S]*?)```/g, '<pre><code>$2</code></pre>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>')
    .replace(/\n\n/g, '<p style="margin: 8px 0;"></p>')
    .replace(/\n/g, '<br/>');
  return md;
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
