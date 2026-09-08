/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // DASHBOARD & COMMAND HUB VIEW
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';
import { store } from '../state.js';

export function initDashboardView(container, showToast) {
  container.innerHTML = `
    <!-- Metrics Row -->
    <div class="metrics-grid">
      <div class="metric-card">
        <div class="metric-label">
          <span>Active Window</span>
          <span class="vs-badge vs-badge-emerald">TRACKING</span>
        </div>
        <div class="metric-val" id="dash-active-app" style="font-size: 20px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">--</div>
        <div class="metric-sub" id="dash-active-sub">Polling Windows foreground</div>
      </div>

      <div class="metric-card">
        <div class="metric-label">
          <span>Total Memory Records</span>
          <span class="vs-badge vs-badge-cyan">SQLITE</span>
        </div>
        <div class="metric-val" id="dash-total-entries">0</div>
        <div class="metric-sub" id="dash-unique-apps">0 unique applications</div>
      </div>

      <div class="metric-card">
        <div class="metric-label">
          <span>Vector Index Size</span>
          <span class="vs-badge vs-badge-cyan">FAISS 384-D</span>
        </div>
        <div class="metric-val" id="dash-vector-size">0</div>
        <div class="metric-sub">Semantic embedding nodes</div>
      </div>

      <div class="metric-card">
        <div class="metric-label">
          <span>Tracked Time (Today)</span>
          <span class="vs-badge vs-badge-amber">TEMPORAL</span>
        </div>
        <div class="metric-val" id="dash-total-time">0h 0m</div>
        <div class="metric-sub" id="dash-active-projects">0 active projects</div>
      </div>
    </div>

    <!-- Quick Action Dispatch Bar -->
    <div class="vs-card" style="margin-bottom: 24px; border-color: var(--border-accent);">
      <div class="vs-card-header">
        <div>
          <div class="vs-card-title">⚡ Natural Language Command Dispatch</div>
          <div class="vs-card-subtitle">Execute system commands, launch workspaces, or query memory directly</div>
        </div>
        <span class="vs-badge vs-badge-cyan">FAST-PATH REGEX + LLM</span>
      </div>
      <form id="dash-action-form" style="display: flex; gap: 12px;">
        <input 
          type="text" 
          id="dash-action-input"
          class="vs-input" 
          placeholder='Try: "Launch workspace code" or "Open Chrome" or "Summarize today"'
          autocomplete="off"
        />
        <button type="submit" class="vs-btn vs-btn-primary" id="dash-action-btn">
          <span>Dispatch</span>
          <kbd>↵</kbd>
        </button>
      </form>
      <div id="dash-action-result" style="margin-top: 12px; display: none;"></div>
    </div>

    <!-- 2 Column Layout: Today's Rollup & Activity Stream -->
    <div style="display: grid; grid-template-columns: 1.2fr 1fr; gap: 24px;">
      
      <!-- AI Daily Summary Card -->
      <div class="vs-card">
        <div class="vs-card-header">
          <div>
            <div class="vs-card-title">🤖 Today's AI Synthesis</div>
            <div class="vs-card-subtitle" id="dash-summary-date">Automated daily developer rollup</div>
          </div>
          <button class="vs-btn vs-btn-secondary vs-btn-sm" id="dash-refresh-summary-btn">
            <span>✨ Summarize Now</span>
          </button>
        </div>
        <div id="dash-summary-content" style="font-size: 13.5px; line-height: 1.6; color: var(--text-primary); max-height: 280px; overflow-y: auto; padding: 12px; background: rgba(0,0,0,0.2); border-radius: var(--radius-md); border: 1px solid var(--border-subtle);">
          <div style="color: var(--text-muted); font-style: italic;">No AI summary generated for today yet. Click "Summarize Now" to synthesize today's activity.</div>
        </div>
      </div>

      <!-- Recent Activity Stream -->
      <div class="vs-card">
        <div class="vs-card-header">
          <div>
            <div class="vs-card-title">⏱️ Today's Activity Stream</div>
            <div class="vs-card-subtitle">Real-time foreground transitions</div>
          </div>
          <span class="vs-badge vs-badge-muted" id="dash-today-count">0 logs</span>
        </div>
        <div id="dash-recent-list" style="display: flex; flex-direction: column; gap: 8px; max-height: 280px; overflow-y: auto;">
          <div style="color: var(--text-muted); padding: 12px; text-align: center;">Loading activity stream...</div>
        </div>
      </div>

    </div>
  `;

  // DOM Elements
  const activeAppEl = document.getElementById('dash-active-app');
  const activeSubEl = document.getElementById('dash-active-sub');
  const totalEntriesEl = document.getElementById('dash-total-entries');
  const uniqueAppsEl = document.getElementById('dash-unique-apps');
  const vectorSizeEl = document.getElementById('dash-vector-size');
  const totalTimeEl = document.getElementById('dash-total-time');
  const activeProjectsEl = document.getElementById('dash-active-projects');
  const summaryContentEl = document.getElementById('dash-summary-content');
  const summaryDateEl = document.getElementById('dash-summary-date');
  const refreshSummaryBtn = document.getElementById('dash-refresh-summary-btn');
  const recentListEl = document.getElementById('dash-recent-list');
  const actionForm = document.getElementById('dash-action-form');
  const actionInput = document.getElementById('dash-action-input');
  const actionResult = document.getElementById('dash-action-result');

  // Subscriptions
  store.subscribe('activeWindow', (win) => {
    if (activeAppEl) activeAppEl.textContent = win.app_name || 'Idle';
    if (activeSubEl) {
      activeSubEl.textContent = win.window_title ? `${win.window_title.slice(0, 45)}...` : 'No foreground window';
    }
  });

  store.subscribe('stats', (stats) => {
    if (!stats) return;
    if (totalEntriesEl) totalEntriesEl.textContent = (stats.total_entries || 0).toLocaleString();
    if (uniqueAppsEl) uniqueAppsEl.textContent = `${stats.unique_apps || 0} unique applications`;
    if (activeProjectsEl) activeProjectsEl.textContent = `${stats.unique_projects || 0} active projects`;

    const sec = stats.total_seconds || 0;
    const hours = Math.floor(sec / 3600);
    const mins = Math.floor((sec % 3600) / 60);
    if (totalTimeEl) totalTimeEl.textContent = `${hours}h ${mins}m`;
  });

  store.subscribe('systemHealth', (health) => {
    if (health?.components?.embedder?.index_size !== undefined) {
      if (vectorSizeEl) vectorSizeEl.textContent = health.components.embedder.index_size.toLocaleString();
    }
  });

  // Load Today's Data
  async function loadDashboardData() {
    try {
      const today = await api.getTodayActivity();
      if (today && today.length > 0) {
        document.getElementById('dash-today-count').textContent = `${today.length} events`;
        recentListEl.innerHTML = today.slice(0, 15).map(item => `
          <div style="display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: rgba(255,255,255,0.03); border: 1px solid var(--border-subtle); border-radius: var(--radius-md);">
            <div style="display: flex; flex-direction: column; overflow: hidden; max-width: 75%;">
              <span style="font-weight: 600; color: var(--text-heading); font-size: 13px;">${escapeHtml(item.app_name)}</span>
              <span style="font-size: 11.5px; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">
                ${item.window_title ? escapeHtml(item.window_title) : 'Active'}
              </span>
            </div>
            <div style="display: flex; flex-direction: column; align-items: flex-end;">
              <span class="vs-badge vs-badge-cyan">${formatDuration(item.duration_sec)}</span>
              <span style="font-size: 10px; font-family: var(--font-mono); color: var(--text-muted);">${item.timestamp.split('T')[1]?.slice(0, 5) || ''}</span>
            </div>
          </div>
        `).join('');
      } else {
        recentListEl.innerHTML = `<div style="color: var(--text-muted); text-align: center; padding: 20px;">No activity logged yet today.</div>`;
      }
    } catch (e) {
      recentListEl.innerHTML = `<div style="color: var(--status-error); text-align: center; padding: 20px;">Error loading activity.</div>`;
    }
  }

  // Refresh Summary
  refreshSummaryBtn.addEventListener('click', async () => {
    refreshSummaryBtn.disabled = true;
    refreshSummaryBtn.innerHTML = `<span>⏳ Synthesizing...</span>`;
    try {
      const res = await api.summarizeToday();
      if (res && res.summary) {
        summaryContentEl.innerHTML = `<div style="white-space: pre-wrap;">${escapeHtml(res.summary)}</div>`;
        summaryDateEl.textContent = `Generated for ${res.date}`;
        showToast('Daily summary successfully generated!', 'success');
      } else {
        showToast('No sufficient activity to summarize today.', 'info');
      }
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      refreshSummaryBtn.disabled = false;
      refreshSummaryBtn.innerHTML = `<span>✨ Summarize Now</span>`;
    }
  });

  // Action Dispatch form
  actionForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const query = actionInput.value.trim();
    if (!query) return;

    actionResult.style.display = 'block';
    actionResult.innerHTML = `<div style="color: var(--accent-cyan); font-family: var(--font-mono); font-size: 12px;">⚡ Dispatching action...</div>`;

    try {
      const res = await api.dispatchAction(query);
      actionResult.innerHTML = `
        <div style="padding: 10px 14px; background: rgba(0,240,255,0.06); border: 1px solid var(--border-accent); border-radius: var(--radius-md); font-size: 13px;">
          <div style="font-weight: 600; color: var(--accent-cyan); margin-bottom: 4px;">Executed Intent: ${escapeHtml(res.intent || 'Dispatch')}</div>
          <div style="color: var(--text-primary);">${escapeHtml(res.result || res.message || 'Action executed successfully.')}</div>
        </div>
      `;
      actionInput.value = '';
      showToast(`Action dispatched: ${res.intent || 'Success'}`, 'success');
    } catch (err) {
      actionResult.innerHTML = `
        <div style="padding: 10px 14px; background: rgba(239,68,68,0.1); border: 1px solid var(--status-error); border-radius: var(--radius-md); color: #FCA5A5; font-size: 13px;">
          Failed: ${escapeHtml(err.message)}
        </div>
      `;
    }
  });

  loadDashboardData();
}

function formatDuration(seconds) {
  if (!seconds || seconds < 60) return `${seconds || 0}s`;
  const m = Math.floor(seconds / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
