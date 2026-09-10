/**
 * ═════════════════════════════════════════════════════════════════════
 * OMEGA CORE // SPOTLIGHT COMMAND PALETTE OVERLAY
 * High-Performance Desktop Command Interface & Stream Controller
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';
import { store } from '../state.js';

export function initHudOverlay(showToast) {
  const backdrop = document.getElementById('hud-overlay-backdrop');
  const input = document.getElementById('hud-input');
  const closeBtn = document.getElementById('hud-close-btn');
  const intentChip = document.getElementById('hud-intent-chip');
  const body = document.getElementById('hud-body');
  const streamBox = document.getElementById('hud-stream-box');
  const activeWinEl = document.getElementById('hud-active-win');

  let selectedIndex = 0;
  let currentItems = [];
  let isExecuting = false;

  const defaultActions = [
    { type: 'workspace', title: 'Code Workspace', sub: 'Launch development tools & terminal', command: 'launch workspace code', icon: getSvgIcon('workspace') },
    { type: 'workspace', title: 'Research Workspace', sub: 'Launch browser & documentation notes', command: 'launch workspace research', icon: getSvgIcon('workspace') },
    { type: 'summary', title: 'Summarize Today', sub: 'Generate AI overview of today\'s development work', command: 'summarize today', icon: getSvgIcon('summary') },
    { type: 'search', title: 'Search Activity Memory', sub: 'Vector semantic query over SQLite & FAISS store', command: 'search ', icon: getSvgIcon('search') },
    { type: 'action', title: 'System Diagnostics', sub: 'Query CPU, RAM usage, and active processes', command: 'check system resources', icon: getSvgIcon('system') }
  ];

  function openHUD() {
    backdrop.classList.add('active');
    input.value = '';
    isExecuting = false;
    if (streamBox) {
      streamBox.style.display = 'none';
      streamBox.innerHTML = '';
    }
    if (intentChip) {
      intentChip.style.display = 'none';
    }
    renderDefaultSuggestions();
    setTimeout(() => input.focus(), 40);

    fetchLiveTelemetry();
  }

  function closeHUD() {
    backdrop.classList.remove('active');
    store.set('hudActive', false);
  }

  // Subscribe to reactive store
  store.subscribe('hudActive', (active) => {
    if (active) openHUD();
    else closeHUD();
  });

  if (closeBtn) closeBtn.addEventListener('click', closeHUD);
  if (backdrop) {
    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop) closeHUD();
    });
  }

  async function fetchLiveTelemetry() {
    try {
      const win = store.get('activeWindow');
      if (activeWinEl) {
        if (win && win.app_name) {
          activeWinEl.textContent = `Active: ${win.app_name} — ${win.window_title ? win.window_title.slice(0, 35) : 'Tracking'}`;
        } else {
          activeWinEl.textContent = 'Active: Windows Desktop Operating Layer';
        }
      }
    } catch {
      if (activeWinEl) activeWinEl.textContent = 'Active: Local Intelligence Engine';
    }
  }

  // Render Default Suggestions
  function renderDefaultSuggestions() {
    currentItems = defaultActions;
    selectedIndex = 0;
    body.style.display = 'block';
    body.innerHTML = `
      <div class="hud-section-header">Quick Commands & Workspaces</div>
      ${defaultActions.map((item, idx) => `
        <div class="hud-item ${idx === 0 ? 'selected' : ''}" data-index="${idx}">
          <div class="hud-item-left">
            <div class="hud-item-icon">${item.icon}</div>
            <div style="min-width: 0;">
              <div class="hud-item-title">${escapeHtml(item.title)}</div>
              <div class="hud-item-sub">${escapeHtml(item.sub)}</div>
            </div>
          </div>
          <div class="hud-item-right">
            <kbd>↵ Exec</kbd>
          </div>
        </div>
      `).join('')}
    `;

    attachItemClickListeners();
  }

  function attachItemClickListeners() {
    body.querySelectorAll('.hud-item').forEach(el => {
      el.addEventListener('click', () => {
        const idx = parseInt(el.getAttribute('data-index'), 10);
        executeItem(currentItems[idx]);
      });
    });
  }

  // Smart Intent Detection as user types
  input.addEventListener('input', () => {
    const q = input.value.trim();
    if (!q) {
      intentChip.style.display = 'none';
      renderDefaultSuggestions();
      return;
    }

    intentChip.style.display = 'inline-flex';

    if (q.toLowerCase().startsWith('launch') || q.toLowerCase().startsWith('workspace')) {
      intentChip.className = 'hud-intent-chip intent-workspace';
      intentChip.textContent = 'WORKSPACE';
    } else if (q.toLowerCase().startsWith('open') || q.toLowerCase().startsWith('run') || q.toLowerCase().startsWith('check') || q.toLowerCase().startsWith('kill')) {
      intentChip.className = 'hud-intent-chip intent-action';
      intentChip.textContent = 'ACTION';
    } else if (q.toLowerCase().startsWith('search') || q.toLowerCase().startsWith('find')) {
      intentChip.className = 'hud-intent-chip intent-memory';
      intentChip.textContent = 'MEMORY';
    } else {
      intentChip.className = 'hud-intent-chip';
      intentChip.textContent = 'ASSISTANT';
    }
  });

  // Keyboard navigation
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (input.value) {
        input.value = '';
        renderDefaultSuggestions();
      } else {
        closeHUD();
      }
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      const items = body.querySelectorAll('.hud-item');
      if (items.length > 0) {
        selectedIndex = (selectedIndex + 1) % items.length;
        updateSelection(items);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      const items = body.querySelectorAll('.hud-item');
      if (items.length > 0) {
        selectedIndex = (selectedIndex - 1 + items.length) % items.length;
        updateSelection(items);
      }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const query = input.value.trim();
      if (query) {
        dispatchHUDQuery(query);
      } else if (currentItems[selectedIndex]) {
        executeItem(currentItems[selectedIndex]);
      }
    } else if (e.key === 'Tab') {
      e.preventDefault();
      if (currentItems[selectedIndex]) {
        input.value = currentItems[selectedIndex].command;
        input.dispatchEvent(new Event('input'));
      }
    }
  });

  function updateSelection(items) {
    items.forEach((it, idx) => {
      if (idx === selectedIndex) {
        it.classList.add('selected');
        it.scrollIntoView({ block: 'nearest' });
      } else {
        it.classList.remove('selected');
      }
    });
  }

  function executeItem(item) {
    if (!item) return;
    input.value = item.command;
    dispatchHUDQuery(item.command);
  }

  // Execute or Stream in HUD
  async function dispatchHUDQuery(query) {
    if (isExecuting) return;
    isExecuting = true;
    body.style.display = 'none';
    streamBox.style.display = 'block';

    // State: Thinking / Loading Shimmer
    streamBox.innerHTML = `
      <div class="hud-loading-state">
        <div class="hud-shimmer-bar"></div>
        <div class="hud-loading-label">Omega is processing query with local context...</div>
      </div>
    `;

    // Fast-path: Check for direct system info or workspace
    if (query.toLowerCase().startsWith('launch workspace')) {
      const wsName = query.replace(/^launch workspace\s*/i, '').trim();
      try {
        const res = await api.launchWorkspace(wsName);
        streamBox.innerHTML = `
          <div class="hud-response-view">
            <div class="hud-query-pill">Command: <strong>${escapeHtml(query)}</strong></div>
            <div class="hud-workspace-card">
              <div class="hud-ws-title-row">
                <span class="hud-ws-name">Workspace Launched: ${escapeHtml(res.workspace || wsName)}</span>
                <span style="font-size: 11px; color: var(--status-online); font-family: var(--font-mono);">✓ Active</span>
              </div>
              <p style="font-size: 12.5px; color: var(--text-secondary);">Successfully launched ${res.apps_launched || 0} application(s).</p>
            </div>
          </div>
        `;
        if (showToast) showToast(`Launched workspace: ${wsName}`, 'success');
        isExecuting = false;
        return;
      } catch (e) {
        // Fallback to normal dispatch
      }
    }

    if (query.toLowerCase() === 'check system resources' || query.toLowerCase() === 'system info') {
      try {
        const info = await api.getSystemInfo();
        streamBox.innerHTML = `
          <div class="hud-response-view">
            <div class="hud-query-pill">Command: <strong>${escapeHtml(query)}</strong></div>
            <div class="hud-action-card hud-action-success">
              <div>
                <div style="font-weight: 600; color: var(--text-heading); font-size: 13.5px;">System Resource Telemetry</div>
                <div style="font-size: 12px; color: var(--text-secondary); margin-top: 4px; font-family: var(--font-mono);">
                  CPU: ${info.cpu_percent}%  •  RAM: ${info.ram_used_gb} / ${info.ram_total_gb} GB (${info.ram_percent}%)  •  Disk: ${info.disk_percent}%
                </div>
              </div>
            </div>
          </div>
        `;
        isExecuting = false;
        return;
      } catch (e) {
        // Fallback to chat stream
      }
    }

    // Default: Conversational RAG Stream with Markdown Rendering
    let fullText = '';
    await api.streamChat(
      query,
      true,
      (token) => {
        fullText += token;
        renderStreamResponse(query, fullText, true);
        streamBox.scrollTop = streamBox.scrollHeight;
      },
      () => {
        renderStreamResponse(query, fullText, false);
        attachCodeCopyListeners();
        isExecuting = false;
      },
      (err) => {
        streamBox.innerHTML = `
          <div class="hud-response-view">
            <div class="hud-query-pill">Query: <strong>${escapeHtml(query)}</strong></div>
            <div class="hud-action-card hud-action-error">
              <span style="color: var(--status-error); font-size: 12.5px;">Error: ${escapeHtml(err)}</span>
            </div>
          </div>
        `;
        isExecuting = false;
      }
    );
  }

  function renderStreamResponse(query, text, isStreaming) {
    const renderedHtml = formatMarkdown(text);
    streamBox.innerHTML = `
      <div class="hud-response-view">
        <div class="hud-query-pill">
          <span>Query:</span>
          <strong>${escapeHtml(query)}</strong>
        </div>
        <div class="hud-markdown-content">
          ${renderedHtml}
          ${isStreaming ? '<span class="hud-cursor"></span>' : ''}
        </div>
      </div>
    `;
  }

  function attachCodeCopyListeners() {
    streamBox.querySelectorAll('.hud-code-copy').forEach(btn => {
      btn.addEventListener('click', () => {
        const code = btn.getAttribute('data-code');
        if (code) {
          navigator.clipboard.writeText(decodeURIComponent(code)).then(() => {
            btn.textContent = 'Copied!';
            setTimeout(() => { btn.textContent = 'Copy'; }, 1800);
          });
        }
      });
    });
  }
}

function formatMarkdown(text) {
  if (!text) return '';
  let str = escapeHtml(text);

  // Fenced Code Blocks
  str = str.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (match, lang, code) => {
    const rawCode = encodeURIComponent(code.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>'));
    return `
      <div class="hud-code-block">
        <div class="hud-code-header">
          <span>${lang || 'text'}</span>
          <button class="hud-code-copy" data-code="${rawCode}">Copy</button>
        </div>
        <pre class="hud-code-content"><code>${code.trim()}</code></pre>
      </div>
    `;
  });

  // Inline Code
  str = str.replace(/`([^`]+)`/g, '<code>$1</code>');

  // Bold
  str = str.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

  // Line breaks to paragraphs
  const paragraphs = str.split('\n\n').map(p => `<p>${p.replace(/\n/g, '<br/>')}</p>`).join('');
  return paragraphs || str;
}

function getSvgIcon(name) {
  switch (name) {
    case 'workspace':
      return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18"/><path d="M9 21V9"/></svg>`;
    case 'summary':
      return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>`;
    case 'search':
      return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>`;
    case 'system':
      return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/></svg>`;
    default:
      return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>`;
  }
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

