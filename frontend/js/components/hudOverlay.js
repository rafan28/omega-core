/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // SPOTLIGHT HOTKEY HUD OVERLAY
 * Floating Command Palette & AI Streaming Controller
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

  const defaultActions = [
    { type: 'workspace', title: 'Launch Code Workspace', sub: 'Open VS Code, Terminal, and Git tools', command: 'launch workspace code' },
    { type: 'workspace', title: 'Launch Research Workspace', sub: 'Open Chrome, Obsidian, and PDF notes', command: 'launch workspace research' },
    { type: 'summary', title: 'Summarize Today', sub: 'Generate AI rollup of today\'s development work', command: 'summarize today' },
    { type: 'search', title: 'Search Activity Memory', sub: 'Vector query over FAISS embeddings index', command: 'search ' },
    { type: 'action', title: 'System Diagnostics & RAM', sub: 'Query system resources and metrics', command: 'check system resources' }
  ];

  function openHUD() {
    backdrop.classList.add('active');
    input.value = '';
    streamBox.style.display = 'none';
    streamBox.innerHTML = '';
    intentChip.style.display = 'none';
    renderDefaultSuggestions();
    setTimeout(() => input.focus(), 50);

    const win = store.get('activeWindow');
    if (activeWinEl && win) {
      activeWinEl.textContent = `${win.app_name} (${win.window_title ? win.window_title.slice(0, 30) : 'Active'})`;
    }
  }

  function closeHUD() {
    backdrop.classList.remove('active');
    store.set('hudActive', false);
  }

  // Subscribe to store
  store.subscribe('hudActive', (active) => {
    if (active) openHUD();
    else closeHUD();
  });

  closeBtn.addEventListener('click', closeHUD);
  backdrop.addEventListener('click', (e) => {
    if (e.target === backdrop) closeHUD();
  });

  // Render Default Suggestions
  function renderDefaultSuggestions() {
    currentItems = defaultActions;
    selectedIndex = 0;
    body.style.display = 'block';
    body.innerHTML = `
      <div class="hud-section-header">⚡ QUICK ACTIONS & COMMANDS</div>
      ${defaultActions.map((item, idx) => `
        <div class="hud-item ${idx === 0 ? 'selected' : ''}" data-index="${idx}">
          <div class="hud-item-left">
            <div class="hud-item-icon">${getItemIcon(item.type)}</div>
            <div>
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

  function getItemIcon(type) {
    switch (type) {
      case 'workspace': return '🗂️';
      case 'summary': return '📊';
      case 'search': return '🧠';
      default: return '⚡';
    }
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
      intentChip.textContent = '🗂️ WORKSPACE INTENT';
    } else if (q.toLowerCase().startsWith('open') || q.toLowerCase().startsWith('run')) {
      intentChip.className = 'hud-intent-chip intent-action';
      intentChip.textContent = '⚡ SYSTEM ACTION';
    } else if (q.toLowerCase().startsWith('search') || q.toLowerCase().startsWith('find')) {
      intentChip.className = 'hud-intent-chip';
      intentChip.textContent = '🧠 FAISS VECTOR SEARCH';
    } else {
      intentChip.className = 'hud-intent-chip';
      intentChip.textContent = '💬 RAG CONVERSATION';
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
    body.style.display = 'none';
    streamBox.style.display = 'block';
    streamBox.innerHTML = `<div style="color: var(--accent-cyan); font-family: var(--font-mono); font-size: 12.5px;">⚡ Processing query with local intelligence layer...</div>`;

    // Direct stream
    let fullText = '';
    await api.streamChat(
      query,
      true,
      (token) => {
        fullText += token;
        streamBox.innerHTML = `
          <div style="margin-bottom: 12px; font-weight: 600; color: var(--accent-cyan); font-size: 13px;">${escapeHtml(query)}</div>
          <div style="line-height: 1.6;">${simpleMarkdown(fullText)}<span class="streaming-cursor"></span></div>
        `;
        streamBox.scrollTop = streamBox.scrollHeight;
      },
      () => {
        streamBox.innerHTML = `
          <div style="margin-bottom: 12px; font-weight: 600; color: var(--accent-cyan); font-size: 13px;">${escapeHtml(query)}</div>
          <div style="line-height: 1.6;">${simpleMarkdown(fullText)}</div>
        `;
      },
      (err) => {
        streamBox.innerHTML = `<div style="color: var(--status-error);">Error: ${escapeHtml(err)}</div>`;
      }
    );
  }
}

function simpleMarkdown(text) {
  if (!text) return '';
  return text
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/`([^`]+)`/g, '<code style="background:rgba(255,255,255,0.1);padding:2px 5px;border-radius:4px;color:var(--text-code);font-family:var(--font-mono);">$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\n/g, '<br/>');
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
