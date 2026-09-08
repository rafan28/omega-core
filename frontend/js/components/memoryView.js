/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // MEMORY & VECTOR EXPLORER VIEW
 * FAISS Semantic Search Lab, Activity Table, Learning Concepts
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';

export function initMemoryView(container, showToast) {
  container.innerHTML = `
    <!-- Top Vector Search Playground -->
    <div class="vs-card" style="margin-bottom: 24px;">
      <div class="vs-card-header">
        <div>
          <div class="vs-card-title">🔍 Semantic Vector Search Lab</div>
          <div class="vs-card-subtitle">Query dense 384-dimensional FAISS activity embeddings via natural language</div>
        </div>
        <button class="vs-btn vs-btn-secondary vs-btn-sm" id="mem-sync-embed-btn">
          <span>⚡ Sync Embeddings</span>
        </button>
      </div>

      <form id="mem-search-form" style="display: flex; gap: 12px; margin-bottom: 16px;">
        <input 
          type="text" 
          id="mem-search-input"
          class="vs-input" 
          placeholder='Query embeddings (e.g., "FastAPI route middleware", "testing workspaces", "Docker build")'
          autocomplete="off"
        />
        <select id="mem-topk-select" class="vs-input" style="width: 100px;">
          <option value="5">Top 5</option>
          <option value="10">Top 10</option>
          <option value="20">Top 20</option>
        </select>
        <button type="submit" class="vs-btn vs-btn-primary" id="mem-search-btn">
          <span>Search Vector</span>
        </button>
      </form>

      <!-- Vector Search Results Grid -->
      <div id="mem-search-results" style="display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; margin-top: 12px;">
        <div style="color: var(--text-muted); font-size: 13px; grid-column: 1 / -1; text-align: center; padding: 16px;">
          Enter a query above to explore semantic FAISS similarity matches.
        </div>
      </div>
    </div>

    <!-- Tabs: Activity Matrix | Concepts | Pinned Memories -->
    <div class="vs-card">
      <div style="display: flex; gap: 16px; border-bottom: 1px solid var(--border-subtle); padding-bottom: 12px; margin-bottom: 16px;">
        <button class="vs-btn vs-btn-ghost vs-btn-sm active" id="tab-btn-activity" style="font-weight: 600; color: var(--accent-cyan);">
          ⏱️ Activity Log Matrix
        </button>
        <button class="vs-btn vs-btn-ghost vs-btn-sm" id="tab-btn-concepts">
          💡 Technical Concepts
        </button>
        <button class="vs-btn vs-btn-ghost vs-btn-sm" id="tab-btn-pinned">
          📌 Pinned Memories
        </button>
      </div>

      <!-- Tab Panel 1: Activity Matrix -->
      <div id="tab-panel-activity">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px;">
          <div style="display: flex; gap: 10px; align-items: center;">
            <input type="date" id="mem-date-filter" class="vs-input" style="width: 160px; padding: 6px 10px;" />
            <button class="vs-btn vs-btn-secondary vs-btn-sm" id="mem-filter-today-btn">Today</button>
          </div>
          <span class="vs-badge vs-badge-muted" id="mem-table-count">Showing 0 entries</span>
        </div>

        <div class="vs-table-container">
          <table class="vs-table">
            <thead>
              <tr>
                <th style="width: 80px;">ID</th>
                <th style="width: 140px;">Timestamp</th>
                <th style="width: 160px;">Application</th>
                <th>Window Title & Path</th>
                <th style="width: 130px;">Project</th>
                <th style="width: 100px;">Duration</th>
              </tr>
            </thead>
            <tbody id="mem-activity-tbody">
              <tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 24px;">Loading activity records...</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Tab Panel 2: Technical Concepts -->
      <div id="tab-panel-concepts" style="display: none;">
        <div id="mem-concepts-grid" style="display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px;">
          <div style="color: var(--text-muted); text-align: center; padding: 24px; grid-column: 1 / -1;">
            Loading extracted technical concepts...
          </div>
        </div>
      </div>

      <!-- Tab Panel 3: Pinned Memories -->
      <div id="tab-panel-pinned" style="display: none;">
        <form id="mem-pin-form" style="display: flex; gap: 10px; margin-bottom: 16px;">
          <input type="text" id="mem-pin-input" class="vs-input" placeholder="Pin a custom knowledge snippet or context..." required />
          <input type="text" id="mem-pin-tags" class="vs-input" placeholder="Tags (e.g. auth, api)" style="width: 180px;" />
          <button type="submit" class="vs-btn vs-btn-primary vs-btn-sm">Pin Memory</button>
        </form>
        <div id="mem-pinned-list" style="display: flex; flex-direction: column; gap: 10px;">
          <div style="color: var(--text-muted); text-align: center; padding: 20px;">No pinned memories yet.</div>
        </div>
      </div>

    </div>
  `;

  // Search Lab
  const searchForm = document.getElementById('mem-search-form');
  const searchInput = document.getElementById('mem-search-input');
  const topkSelect = document.getElementById('mem-topk-select');
  const searchResults = document.getElementById('mem-search-results');
  const syncEmbedBtn = document.getElementById('mem-sync-embed-btn');

  // Tabs
  const tabBtnActivity = document.getElementById('tab-btn-activity');
  const tabBtnConcepts = document.getElementById('tab-btn-concepts');
  const tabBtnPinned = document.getElementById('tab-btn-pinned');
  const panelActivity = document.getElementById('tab-panel-activity');
  const panelConcepts = document.getElementById('tab-panel-concepts');
  const panelPinned = document.getElementById('tab-panel-pinned');

  // Activity Table
  const dateFilter = document.getElementById('mem-date-filter');
  const filterTodayBtn = document.getElementById('mem-filter-today-btn');
  const activityTbody = document.getElementById('mem-activity-tbody');
  const tableCountEl = document.getElementById('mem-table-count');

  // Concepts & Pinned
  const conceptsGrid = document.getElementById('mem-concepts-grid');
  const pinForm = document.getElementById('mem-pin-form');
  const pinInput = document.getElementById('mem-pin-input');
  const pinTags = document.getElementById('mem-pin-tags');
  const pinnedList = document.getElementById('mem-pinned-list');

  // Set today's date in picker
  const todayStr = new Date().toISOString().split('T')[0];
  dateFilter.value = todayStr;

  // Tab switching logic
  function switchTab(activeBtn, activePanel) {
    [tabBtnActivity, tabBtnConcepts, tabBtnPinned].forEach(b => {
      b.classList.remove('active');
      b.style.color = 'var(--text-secondary)';
    });
    [panelActivity, panelConcepts, panelPinned].forEach(p => p.style.display = 'none');

    activeBtn.classList.add('active');
    activeBtn.style.color = 'var(--accent-cyan)';
    activePanel.style.display = 'block';
  }

  tabBtnActivity.addEventListener('click', () => switchTab(tabBtnActivity, panelActivity));
  tabBtnConcepts.addEventListener('click', () => {
    switchTab(tabBtnConcepts, panelConcepts);
    loadConcepts();
  });
  tabBtnPinned.addEventListener('click', () => {
    switchTab(tabBtnPinned, panelPinned);
    loadPinnedMemories();
  });

  // Sync Embeddings
  syncEmbedBtn.addEventListener('click', async () => {
    syncEmbedBtn.disabled = true;
    syncEmbedBtn.innerHTML = `<span>⏳ Syncing...</span>`;
    try {
      const res = await api.triggerEmbedSync(200);
      showToast(`Embedding sync complete! Processed ${res.processed || 0} items.`, 'success');
    } catch (e) {
      showToast(e.message, 'error');
    } finally {
      syncEmbedBtn.disabled = false;
      syncEmbedBtn.innerHTML = `<span>⚡ Sync Embeddings</span>`;
    }
  });

  // Vector Search Form
  searchForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const q = searchInput.value.trim();
    if (!q) return;

    searchResults.innerHTML = `<div style="color: var(--accent-cyan); padding: 16px; grid-column: 1 / -1; text-align: center;">⚡ Searching FAISS vector index...</div>`;

    try {
      const topK = parseInt(topkSelect.value, 10) || 5;
      const results = await api.searchMemory(q, topK);

      if (!results || results.length === 0) {
        searchResults.innerHTML = `<div style="color: var(--text-muted); padding: 16px; grid-column: 1 / -1; text-align: center;">No vector matches found for "${escapeHtml(q)}".</div>`;
        return;
      }

      searchResults.innerHTML = results.map((item, idx) => {
        const score = typeof item.score === 'number' ? (1 - item.score).toFixed(2) : '0.90';
        const pct = Math.round(Math.max(0, Math.min(100, (1 - (item.score || 0)) * 100)));
        return `
          <div class="vs-card vs-card-elevated" style="padding: 14px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
              <span class="vs-badge vs-badge-cyan">RANK #${idx + 1}</span>
              <span class="vs-badge vs-badge-emerald">${pct}% MATCH</span>
            </div>
            <div style="font-size: 13px; color: var(--text-primary); line-height: 1.5; margin-bottom: 10px;">
              ${escapeHtml(item.text)}
            </div>
            <div style="font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); display: flex; justify-content: space-between;">
              <span>Activity ID: ${escapeHtml(item.activity_id || '--')}</span>
              <span>L2 Dist: ${typeof item.score === 'number' ? item.score.toFixed(3) : '--'}</span>
            </div>
          </div>
        `;
      }).join('');

      showToast(`Found ${results.length} semantic matches`, 'info');
    } catch (err) {
      searchResults.innerHTML = `<div style="color: var(--status-error); padding: 16px; grid-column: 1 / -1;">Search error: ${escapeHtml(err.message)}</div>`;
    }
  });

  // Load Activity by Date
  async function loadActivity(dateStr) {
    activityTbody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 20px;">Fetching logs for ${dateStr}...</td></tr>`;
    try {
      const data = await api.getActivityByDate(dateStr);
      if (!data || data.length === 0) {
        activityTbody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 24px;">No activity logged on ${dateStr}.</td></tr>`;
        tableCountEl.textContent = '0 entries';
        return;
      }

      tableCountEl.textContent = `${data.length} entries`;
      activityTbody.innerHTML = data.map(row => {
        const isRedacted = row.window_title && row.window_title.includes('[REDACTED]');
        return `
          <tr>
            <td style="font-family: var(--font-mono); color: var(--text-muted);">${row.id}</td>
            <td style="font-family: var(--font-mono); font-size: 11.5px;">${row.timestamp.replace('T', ' ').slice(0, 19)}</td>
            <td>
              <span style="font-weight: 600; color: var(--text-heading);">${escapeHtml(row.app_name)}</span>
            </td>
            <td>
              ${isRedacted 
                ? `<span class="vs-badge vs-badge-redacted">[REDACTED TITLE]</span>` 
                : `<span style="color: var(--text-secondary);">${escapeHtml(row.window_title || '--')}</span>`}
            </td>
            <td>
              ${row.project ? `<span class="vs-badge vs-badge-cyan">${escapeHtml(row.project)}</span>` : '<span style="color: var(--text-muted);">-</span>'}
            </td>
            <td style="font-family: var(--font-mono); color: var(--accent-cyan); font-weight: 500;">
              ${row.duration_sec}s
            </td>
          </tr>
        `;
      }).join('');
    } catch (err) {
      activityTbody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--status-error); padding: 20px;">Error: ${escapeHtml(err.message)}</td></tr>`;
    }
  }

  dateFilter.addEventListener('change', () => loadActivity(dateFilter.value));
  filterTodayBtn.addEventListener('click', () => {
    dateFilter.value = todayStr;
    loadActivity(todayStr);
  });

  // Load Concepts
  async function loadConcepts() {
    try {
      const concepts = await api.getConcepts();
      if (!concepts || concepts.length === 0) {
        conceptsGrid.innerHTML = `<div style="color: var(--text-muted); text-align: center; padding: 24px; grid-column: 1 / -1;">No extracted concepts found in memory database.</div>`;
        return;
      }

      conceptsGrid.innerHTML = concepts.map(c => `
        <div class="vs-card vs-card-elevated" style="padding: 14px;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
            <span class="vs-badge vs-badge-emerald">CONCEPT</span>
            <span style="font-size: 10.5px; font-family: var(--font-mono); color: var(--text-muted);">${c.date || ''}</span>
          </div>
          <div style="font-weight: 600; font-size: 14px; color: var(--text-heading); margin-bottom: 4px;">
            ${escapeHtml(c.concept)}
          </div>
          <div style="font-size: 12px; color: var(--text-secondary); line-height: 1.4;">
            ${escapeHtml(c.context || '')}
          </div>
        </div>
      `).join('');
    } catch (e) {
      conceptsGrid.innerHTML = `<div style="color: var(--status-error); padding: 20px; grid-column: 1 / -1;">Failed to load concepts: ${escapeHtml(e.message)}</div>`;
    }
  }

  // Load Pinned Memories
  async function loadPinnedMemories() {
    try {
      const pinned = await api.getPinnedMemories();
      if (!pinned || pinned.length === 0) {
        pinnedList.innerHTML = `<div style="color: var(--text-muted); text-align: center; padding: 20px;">No pinned memories yet.</div>`;
        return;
      }
      pinnedList.innerHTML = pinned.map(p => `
        <div class="vs-card" style="padding: 12px 16px; display: flex; justify-content: space-between; align-items: flex-start;">
          <div>
            <div style="font-weight: 500; color: var(--text-heading); font-size: 13.5px;">${escapeHtml(p.content)}</div>
            ${p.tags ? `<div style="margin-top: 6px;"><span class="vs-badge vs-badge-cyan">${escapeHtml(p.tags)}</span></div>` : ''}
          </div>
          <span style="font-size: 11px; font-family: var(--font-mono); color: var(--text-muted);">${p.created_at ? p.created_at.slice(0, 10) : ''}</span>
        </div>
      `).join('');
    } catch (e) {
      pinnedList.innerHTML = `<div style="color: var(--status-error); padding: 16px;">Failed to load pinned memories.</div>`;
    }
  }

  // Pin Memory Form
  pinForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const content = pinInput.value.trim();
    const tags = pinTags.value.trim();
    if (!content) return;

    try {
      await api.pinMemory(content, '', tags);
      pinInput.value = '';
      pinTags.value = '';
      showToast('Memory pinned successfully!', 'success');
      loadPinnedMemories();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  loadActivity(todayStr);
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
