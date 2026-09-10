/**
 * Omega command palette — keyboard-first desktop overlay.
 */

import { api } from '../api.js';
import { store } from '../state.js';

const ASK_HINTS = /^(what|who|why|how|when|where|tell|summarize|find|search|did i|was i|explain)\b/i;

export function initHudOverlay(showToast) {
  const backdrop = document.getElementById('hud-overlay-backdrop');
  const input = document.getElementById('hud-input');
  const body = document.getElementById('hud-body');
  const streamBox = document.getElementById('hud-stream-box');
  const activeWinEl = document.getElementById('hud-active-win');
  const modeEl = document.getElementById('hud-mode');
  const spinnerEl = document.getElementById('hud-spinner');
  const overlayShell = document.documentElement.classList.contains('overlay-shell');

  let selectedIndex = 0;
  let flatItems = [];
  let isDetailMode = false;
  let isExecuting = false;
  let cachedWorkspaces = [];
  let memoryHits = [];
  let searchTimer = null;
  let contextApps = [];

  const staticCommands = [
    {
      section: 'Applications',
      type: 'app',
      title: 'Visual Studio Code',
      sub: 'Application',
      command: 'open code',
      icon: 'app',
      actionText: 'Open'
    },
    {
      section: 'Applications',
      type: 'app',
      title: 'Terminal',
      sub: 'Windows Terminal',
      command: 'open wt',
      icon: 'app',
      actionText: 'Open'
    },
    {
      section: 'Actions',
      type: 'system',
      title: 'System Diagnostics',
      sub: 'CPU, RAM, and disk',
      command: 'check system resources',
      icon: 'system',
      actionText: 'Check'
    },
    {
      section: 'Memory',
      type: 'memory',
      title: 'Summarize Today',
      sub: 'Activity synthesis',
      command: 'summarize today',
      icon: 'memory',
      actionText: 'Summarize'
    },
    {
      section: 'Memory',
      type: 'memory',
      title: 'Search Memory',
      sub: 'Semantic search across local activity',
      command: 'search memory',
      icon: 'memory',
      actionText: 'Search'
    }
  ];

  function openHUD() {
    backdrop.classList.add('active');
    input.value = '';
    isDetailMode = false;
    isExecuting = false;
    memoryHits = [];
    showList();
    loadLiveWorkspaces();
    renderFilteredItems('');
    setProcessing(false);
    setTimeout(() => input.focus(), 20);
    fetchLiveContext();
    publishShell('show');
  }

  function closeHUD() {
    if (overlayShell) {
      publishShell('hide');
      return;
    }
    backdrop.classList.remove('active');
    store.set('hudActive', false);
  }

  function publishShell(kind) {
    if (!overlayShell) return;
    const h = document.getElementById('hud-window')?.offsetHeight || 480;
    document.title = `omega:${kind}:${h}`;
  }

  window.omegaOpen = () => {
    store.set('hudActive', true);
    openHUD();
  };

  store.subscribe('hudActive', (active) => {
    if (active) openHUD();
    else if (!overlayShell) {
      backdrop.classList.remove('active');
    }
  });

  if (overlayShell) {
    backdrop.classList.add('active');
  }

  if (backdrop) {
    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop && !overlayShell) closeHUD();
    });
  }

  function showList() {
    isDetailMode = false;
    body.hidden = false;
    streamBox.hidden = true;
    streamBox.innerHTML = '';
  }

  function showDetail() {
    isDetailMode = true;
    body.hidden = true;
    streamBox.hidden = false;
  }

  function setProcessing(on) {
    if (spinnerEl) spinnerEl.hidden = !on;
  }

  function setMode(label) {
    if (modeEl) modeEl.textContent = label;
  }

  function detectMode(query) {
    const q = query.trim();
    if (isExecuting) return 'Thinking';
    if (!q) return 'Command';
    if (ASK_HINTS.test(q) || q.endsWith('?')) return 'Ask';
    if (/^(open|launch|close|start|resume)\b/i.test(q)) return 'Action';
    if (/^search\b/i.test(q)) return 'Memory';
    return 'Search';
  }

  async function fetchLiveContext() {
    try {
      const status = await api.getContextStatus();
      const tracker = status?.tracker || {};
      const win = store.get('activeWindow') || {};
      const app = tracker.current_app || win.app_name;
      const names = [];
      if (app && app !== 'Idle') names.push(formatAppName(app));

      try {
        const windows = await api.getOpenWindows();
        const apps = (windows?.windows || [])
          .map((w) => formatAppName(w.app))
          .filter(Boolean);
        contextApps = unique(apps).slice(0, 6);
        contextApps.forEach((a) => {
          if (!names.includes(a) && names.length < 3) names.push(a);
        });
      } catch {
        /* optional */
      }

      const stats = store.get('stats') || {};
      const memCount = stats.total_entries || 0;
      const bits = [];
      if (names.length) bits.push(names.join(' · '));
      else bits.push('Local context');
      if (memCount) bits.push(`${memCount} memories`);
      if (activeWinEl) activeWinEl.textContent = bits.join('  ·  ');
    } catch {
      if (activeWinEl) activeWinEl.textContent = 'Local context';
    }
  }

  async function loadLiveWorkspaces() {
    try {
      const res = await api.getWorkspaces();
      const list = res?.workspaces || [];
      cachedWorkspaces = list.map((w) => ({
        section: 'Workspaces',
        type: 'workspace',
        title: `${capitalize(w.name)} Workspace`,
        sub: (w.apps && w.apps.length) ? w.apps.join(' · ') : (w.description || 'Workspace'),
        command: `launch workspace ${w.name}`,
        icon: 'workspace',
        actionText: 'Launch',
        apps: w.apps || [],
        name: w.name
      }));
      if (!input.value.trim() && !isDetailMode) renderFilteredItems('');
    } catch {
      cachedWorkspaces = [];
    }
  }

  function catalog() {
    return [...cachedWorkspaces, ...staticCommands];
  }

  function renderFilteredItems(query) {
    const q = query.toLowerCase().trim();
    let allItems = catalog();
    const seen = new Set();
    allItems = allItems.filter((it) => {
      if (seen.has(it.command)) return false;
      seen.add(it.command);
      return true;
    });

    if (q) {
      const matched = allItems.filter((it) =>
        it.title.toLowerCase().includes(q) ||
        it.sub.toLowerCase().includes(q) ||
        it.command.toLowerCase().includes(q)
      );

      const ask = {
        section: 'Omega',
        type: 'ai',
        title: query.trim(),
        sub: 'Ask with local context and memory',
        command: query.trim(),
        icon: 'ai',
        actionText: 'Ask'
      };

      const hits = memoryHits.map((hit) => ({
        section: 'Memory',
        type: 'memory-hit',
        title: truncate(hit.text, 72),
        sub: `Memory  ·  ${Math.round((hit.score || 0) * 100)}% match`,
        command: hit.text,
        icon: 'memory',
        actionText: 'Open',
        payload: hit
      }));

      const preferAsk = ASK_HINTS.test(query.trim()) || query.trim().endsWith('?') || query.trim().split(/\s+/).length >= 3;
      flatItems = preferAsk ? [ask, ...matched, ...hits] : [...matched, ask, ...hits];
    } else {
      flatItems = allItems;
    }

    selectedIndex = 0;
    setMode(detectMode(query));
    paintList();
    publishShell('h');
  }

  function paintList() {
    if (!flatItems.length) {
      body.innerHTML = `
        <div class="hud-empty">
          No matching commands
          <div class="hud-empty-hint">Ask a question or type an app name</div>
        </div>`;
      updateFooterAction();
      return;
    }

    const grouped = [];
    let current = null;
    flatItems.forEach((item, idx) => {
      const sec = item.section || 'Commands';
      if (!current || current.name !== sec) {
        current = { name: sec, items: [] };
        grouped.push(current);
      }
      current.items.push({ item, idx });
    });

    body.innerHTML = grouped.map((group) => `
      <div class="hud-section">${escapeHtml(group.name)}</div>
      ${group.items.map(({ item, idx }) => rowHtml(item, idx === selectedIndex, idx)).join('')}
    `).join('');

    attachRowListeners();
    updateFooterAction();
  }

  function rowHtml(item, selected, idx) {
    return `
      <div class="hud-row ${selected ? 'selected' : ''}" data-index="${idx}" role="option" aria-selected="${selected}">
        <div class="hud-row-icon hud-icon-${item.icon || 'action'}">${getSvgIcon(item.icon)}</div>
        <div class="hud-row-text">
          <div class="hud-row-title">${escapeHtml(item.title)}</div>
          <div class="hud-row-sub">${escapeHtml(item.sub)}</div>
        </div>
        <div class="hud-row-accessory">
          <span>${escapeHtml(item.actionText)}</span>
          <kbd>↵</kbd>
        </div>
      </div>`;
  }

  function attachRowListeners() {
    body.querySelectorAll('.hud-row').forEach((el) => {
      el.addEventListener('click', () => {
        const idx = parseInt(el.getAttribute('data-index'), 10);
        executeItem(flatItems[idx]);
      });
      el.addEventListener('mouseenter', () => {
        selectedIndex = parseInt(el.getAttribute('data-index'), 10);
        updateSelectionHighlight();
      });
    });
  }

  function updateSelectionHighlight() {
    body.querySelectorAll('.hud-row').forEach((it) => {
      const idx = parseInt(it.getAttribute('data-index'), 10);
      const on = idx === selectedIndex;
      it.classList.toggle('selected', on);
      it.setAttribute('aria-selected', on ? 'true' : 'false');
      if (on) it.scrollIntoView({ block: 'nearest' });
    });
    updateFooterAction();
  }

  function updateFooterAction() {
    const el = document.getElementById('hud-footer-action-text');
    if (!el) return;
    el.textContent = flatItems[selectedIndex]?.actionText || 'Open';
  }

  input.addEventListener('input', () => {
    if (isDetailMode) showList();
    renderFilteredItems(input.value);
    clearTimeout(searchTimer);
    const q = input.value.trim();
    memoryHits = [];
    if (q.length >= 3) {
      searchTimer = setTimeout(() => fetchMemoryResults(q), 280);
    }
  });

  async function fetchMemoryResults(q) {
    try {
      const res = await api.searchMemory(q, 4);
      if (input.value.trim() !== q) return;
      memoryHits = res?.results || [];
      renderFilteredItems(input.value);
    } catch {
      memoryHits = [];
    }
  }

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      if (isDetailMode || input.value) {
        isDetailMode = false;
        input.value = '';
        memoryHits = [];
        showList();
        setProcessing(false);
        renderFilteredItems('');
      } else {
        closeHUD();
      }
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (!isDetailMode && flatItems.length) {
        selectedIndex = (selectedIndex + 1) % flatItems.length;
        updateSelectionHighlight();
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (!isDetailMode && flatItems.length) {
        selectedIndex = (selectedIndex - 1 + flatItems.length) % flatItems.length;
        updateSelectionHighlight();
      }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (isExecuting) return;
      if (!isDetailMode && flatItems[selectedIndex]) {
        executeItem(flatItems[selectedIndex]);
      } else if (input.value.trim()) {
        executeItem({ type: 'ai', command: input.value.trim(), actionText: 'Ask', title: input.value.trim() });
      }
    } else if (e.key === 'Tab') {
      e.preventDefault();
      if (!isDetailMode && flatItems[selectedIndex]) {
        input.value = flatItems[selectedIndex].command;
        renderFilteredItems(input.value);
      }
    }
  });

  function executeItem(item) {
    if (!item || isExecuting) return;
    const cmd = (item.command || '').trim();
    const type = item.type;

    if (type === 'workspace' || cmd.toLowerCase().startsWith('launch workspace')) {
      const name = item.name || cmd.replace(/^launch workspace\s*/i, '').trim();
      executeWorkspaceLaunch(name, item.apps);
      return;
    }
    if (type === 'app' || /^open\s+/i.test(cmd)) {
      const app = cmd.replace(/^open\s+/i, '').trim();
      executeOpenApp(app, item.title || app);
      return;
    }
    if (cmd.toLowerCase() === 'check system resources' || cmd.toLowerCase() === 'system info') {
      executeSystemInfo();
      return;
    }
    if (cmd.toLowerCase() === 'summarize today') {
      executeSummarize();
      return;
    }
    if (type === 'memory-hit') {
      showMemoryHit(item);
      return;
    }
    if (cmd.toLowerCase() === 'search memory') {
      input.value = '';
      input.placeholder = 'Search memory…';
      setMode('Memory');
      renderFilteredItems('');
      return;
    }

    executeNatural(cmd);
  }

  function renderDetail({ status, statusClass, query, bodyHtml, actions }) {
    showDetail();
    const chips = (actions || []).map((a) =>
      `<button type="button" class="hud-chip" data-run="${escapeHtml(a.run)}">${escapeHtml(a.label)}</button>`
    ).join('');
    streamBox.innerHTML = `
      <div class="hud-detail-status">
        <span class="hud-status-dot ${statusClass || ''}"></span>
        ${escapeHtml(status)}
      </div>
      ${query ? `<div class="hud-detail-query">${escapeHtml(query)}</div>` : ''}
      <div class="hud-markdown-content">${bodyHtml}</div>
      ${chips ? `<div class="hud-detail-actions">${chips}</div>` : ''}
    `;
    streamBox.querySelectorAll('.hud-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        const run = btn.getAttribute('data-run');
        if (run === 'activity') executeTodayActivity();
        else if (run === 'memory') {
          showList();
          input.value = 'search ';
          input.focus();
          renderFilteredItems(input.value);
        } else if (run) executeNatural(run);
      });
    });
    publishShell('h');
  }

  async function executeWorkspaceLaunch(name, knownApps) {
    isExecuting = true;
    setProcessing(true);
    setMode('Action');
    const pending = (knownApps && knownApps.length) ? knownApps : ['Applications'];
    renderDetail({
      status: 'Launching workspace',
      statusClass: 'thinking',
      query: name,
      bodyHtml: `<div class="hud-progress">${pending.map((a) =>
        `<div class="hud-progress-row"><span class="hud-progress-mark">·</span>${escapeHtml(a)}</div>`
      ).join('')}</div>`
    });

    try {
      const res = await api.launchWorkspace(name);
      const results = res.results || [];
      const rows = results.length
        ? results.map((r) => {
          const ok = r.success !== false;
          return `<div class="hud-progress-row ${ok ? 'done' : 'fail'}"><span class="hud-progress-mark">${ok ? '✓' : '✕'}</span>${escapeHtml(r.app || r.name || 'App')}</div>`;
        }).join('')
        : `<div class="hud-progress-row done"><span class="hud-progress-mark">✓</span>${res.apps_launched || 0} app(s) launched</div>`;
      renderDetail({
        status: 'Launched',
        statusClass: 'ok',
        query: res.workspace || name,
        bodyHtml: `<div class="hud-progress">${rows}</div>`
      });
      if (showToast) showToast(`Workspace launched: ${name}`, 'success');
    } catch (err) {
      renderDetail({
        status: 'Failed',
        statusClass: 'err',
        query: name,
        bodyHtml: `<p>${escapeHtml(err.message || 'Could not launch workspace.')}</p>`
      });
    } finally {
      isExecuting = false;
      setProcessing(false);
    }
  }

  async function executeOpenApp(app, label) {
    isExecuting = true;
    setProcessing(true);
    setMode('Action');
    renderDetail({
      status: 'Opening',
      statusClass: 'thinking',
      query: label,
      bodyHtml: `<p>Launching ${escapeHtml(label)}…</p>`
    });
    try {
      await api.openApp(app);
      renderDetail({
        status: 'Opened',
        statusClass: 'ok',
        query: label,
        bodyHtml: `<p>${escapeHtml(label)} is launching.</p>`
      });
    } catch (err) {
      renderDetail({
        status: 'Failed',
        statusClass: 'err',
        query: label,
        bodyHtml: `<p>${escapeHtml(err.message || 'Could not open application.')}</p>`
      });
    } finally {
      isExecuting = false;
      setProcessing(false);
    }
  }

  async function executeSystemInfo() {
    isExecuting = true;
    setProcessing(true);
    setMode('Action');
    try {
      const info = await api.getSystemInfo();
      renderDetail({
        status: 'Live',
        statusClass: 'ok',
        query: 'System',
        bodyHtml: `
          <div class="hud-metrics">
            <div class="hud-metric"><div class="hud-metric-label">CPU</div><div class="hud-metric-value">${info.cpu_percent}%</div></div>
            <div class="hud-metric"><div class="hud-metric-label">Memory</div><div class="hud-metric-value">${info.ram_used_gb} / ${info.ram_total_gb} GB</div></div>
            <div class="hud-metric"><div class="hud-metric-label">Disk</div><div class="hud-metric-value">${info.disk_percent}%</div></div>
          </div>`
      });
    } catch {
      executeAiStream('check system resources');
    } finally {
      isExecuting = false;
      setProcessing(false);
    }
  }

  async function executeSummarize() {
    isExecuting = true;
    setProcessing(true);
    setMode('Ask');
    renderDetail({
      status: 'Summarizing',
      statusClass: 'thinking',
      query: 'Today',
      bodyHtml: '<p>Reading local activity…</p>'
    });
    try {
      const res = await api.summarizeToday();
      renderDetail({
        status: 'Complete',
        statusClass: 'ok',
        query: res.date || 'Today',
        bodyHtml: formatMarkdown(res.summary || 'No activity to summarize.'),
        actions: [
          { label: 'View Activity', run: 'activity' },
          { label: 'Search Memory', run: 'memory' }
        ]
      });
    } catch {
      isExecuting = false;
      setProcessing(false);
      executeAiStream('summarize today');
      return;
    }
    isExecuting = false;
    setProcessing(false);
  }

  function showMemoryHit(item) {
    const hit = item.payload || {};
    renderDetail({
      status: 'Memory',
      statusClass: 'ok',
      query: 'Local',
      bodyHtml: formatMarkdown(hit.text || item.command),
      actions: [
        { label: 'Ask Omega', run: item.command }
      ]
    });
  }

  async function executeTodayActivity() {
    isExecuting = true;
    setProcessing(true);
    try {
      const today = await api.getTodayActivity();
      const entries = today?.entries || [];
      if (!entries.length) {
        renderDetail({
          status: 'Activity',
          statusClass: 'ok',
          query: today?.date || 'Today',
          bodyHtml: '<p>No activity logged yet today.</p>'
        });
        return;
      }
      const rows = entries.slice(0, 12).map((e) =>
        `<div class="hud-progress-row"><span class="hud-progress-mark">·</span>${escapeHtml(e.app_name || 'App')} — ${escapeHtml(e.window_title || '')}</div>`
      ).join('');
      renderDetail({
        status: 'Activity',
        statusClass: 'ok',
        query: today.date || 'Today',
        bodyHtml: `<div class="hud-progress">${rows}</div>`
      });
    } catch (err) {
      renderDetail({
        status: 'Error',
        statusClass: 'err',
        bodyHtml: `<p>${escapeHtml(err.message)}</p>`
      });
    } finally {
      isExecuting = false;
      setProcessing(false);
    }
  }

  async function executeNatural(query) {
    const looksLikeAction = /^(open|launch|close|start|resume|restore)\b/i.test(query);
    if (looksLikeAction) {
      isExecuting = true;
      setProcessing(true);
      setMode('Action');
      renderDetail({
        status: 'Working',
        statusClass: 'thinking',
        query,
        bodyHtml: '<p>Routing action…</p>'
      });
      try {
        const res = await api.dispatchAction(query);
        if (res && res.action_taken) {
          renderDetail({
            status: 'Done',
            statusClass: 'ok',
            query,
            bodyHtml: formatMarkdown(res.message || 'Action completed.')
          });
          isExecuting = false;
          setProcessing(false);
          return;
        }
      } catch {
        /* fall through to chat */
      }
      isExecuting = false;
      setProcessing(false);
    }
    executeAiStream(query);
  }

  async function executeAiStream(query) {
    isExecuting = true;
    setProcessing(true);
    setMode('Ask');
    renderDetail({
      status: 'Thinking',
      statusClass: 'thinking',
      query,
      bodyHtml: '<p></p>'
    });

    let fullText = '';
    await api.streamChat(
      query,
      true,
      (token) => {
        fullText += token;
        renderStreamView(query, fullText, true);
        streamBox.scrollTop = streamBox.scrollHeight;
      },
      () => {
        renderStreamView(query, fullText, false);
        attachCodeCopy();
        isExecuting = false;
        setProcessing(false);
        setMode('Ask');
      },
      (err) => {
        renderDetail({
          status: 'Error',
          statusClass: 'err',
          query,
          bodyHtml: `<p>${escapeHtml(err)}</p>`
        });
        isExecuting = false;
        setProcessing(false);
      }
    );
  }

  function renderStreamView(query, text, isStreaming) {
    renderDetail({
      status: isStreaming ? 'Generating' : 'Complete',
      statusClass: isStreaming ? 'thinking' : 'ok',
      query,
      bodyHtml: formatMarkdown(text) || '<p></p>',
      actions: isStreaming ? [] : [
        { label: 'View Activity', run: 'activity' },
        { label: 'Search Memory', run: 'memory' }
      ]
    });
  }

  function attachCodeCopy() {
    streamBox.querySelectorAll('.hud-code-copy').forEach((btn) => {
      btn.addEventListener('click', () => {
        const code = btn.getAttribute('data-code');
        if (code) {
          navigator.clipboard.writeText(decodeURIComponent(code)).then(() => {
            btn.textContent = 'Copied';
            setTimeout(() => { btn.textContent = 'Copy'; }, 1400);
          });
        }
      });
    });
  }

  if (overlayShell) {
    openHUD();
  }
}

function formatMarkdown(text) {
  if (!text) return '';
  let str = escapeHtml(text);
  str = str.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (match, lang, code) => {
    const rawCode = encodeURIComponent(code.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>'));
    return `
      <div class="hud-code-block">
        <div class="hud-code-header">
          <span>${lang || 'code'}</span>
          <button class="hud-code-copy" data-code="${rawCode}">Copy</button>
        </div>
        <pre class="hud-code-content"><code>${code.trim()}</code></pre>
      </div>`;
  });
  str = str.replace(/`([^`]+)`/g, '<code>$1</code>');
  str = str.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  str = str.replace(/^\s*[-•]\s+(.+)$/gm, '<li>$1</li>');
  str = str.replace(/(<li>[\s\S]*<\/li>)/, '<ul>$1</ul>');
  return str.split('\n\n').map((p) => {
    if (p.includes('<ul>') || p.includes('<div class="hud-code-block">')) return p;
    return `<p>${p.replace(/\n/g, '<br/>')}</p>`;
  }).join('');
}

function getSvgIcon(name) {
  const icons = {
    workspace: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 21V9"/></svg>',
    memory: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="8"/><path d="M21 21l-4.3-4.3"/></svg>',
    system: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9 9h6v6H9z"/></svg>',
    app: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="5" y="5" width="14" height="14" rx="3"/></svg>',
    ai: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 3v3M12 18v3M4.2 6.2l2.1 2.1M17.7 15.7l2.1 2.1M3 12h3M18 12h3M4.2 17.8l2.1-2.1M17.7 8.3l2.1-2.1"/></svg>',
    action: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polygon points="5 3 19 12 5 21 5 3"/></svg>',
    file: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>'
  };
  return icons[name] || icons.action;
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function capitalize(str) {
  if (!str) return '';
  return str.charAt(0).toUpperCase() + str.slice(1);
}

function formatAppName(name) {
  if (!name) return '';
  return String(name).replace(/\.exe$/i, '').replace(/[-_]/g, ' ');
}

function unique(arr) {
  const seen = new Set();
  const out = [];
  arr.forEach((x) => {
    const k = x.toLowerCase();
    if (!seen.has(k)) {
      seen.add(k);
      out.push(x);
    }
  });
  return out;
}

function truncate(str, n) {
  if (!str) return '';
  const s = String(str).replace(/\s+/g, ' ').trim();
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}
