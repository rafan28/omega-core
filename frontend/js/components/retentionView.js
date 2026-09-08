/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // RETENTION & MAINTENANCE CONTROL VIEW
 * TTL pruning, Database vacuuming, Dry-run cleanup simulation
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';

export function initRetentionView(container, showToast) {
  container.innerHTML = `
    <!-- Top Header -->
    <div style="margin-bottom: 24px;">
      <h2 style="font-size: 20px; font-weight: 700; color: var(--text-heading);">Retention & Memory Housekeeping</h2>
      <p style="font-size: 13px; color: var(--text-muted); margin-top: 4px;">
        Control historical memory lifecycles, configure automatic TTL thresholds, simulate dry-run cleanups, and prune orphaned FAISS vector embeddings.
      </p>
    </div>

    <!-- Storage Metrics Cards -->
    <div class="metrics-grid">
      <div class="metric-card">
        <div class="metric-label">Retention Policy Window</div>
        <div class="metric-val" id="ret-window-val">30 Days</div>
        <div class="metric-sub">Auto-prune older entries</div>
      </div>

      <div class="metric-card">
        <div class="metric-label">Database Memory Records</div>
        <div class="metric-val" id="ret-total-records">0</div>
        <div class="metric-sub" id="ret-oldest-date">Oldest record: --</div>
      </div>

      <div class="metric-card">
        <div class="metric-label">FAISS Vector Index</div>
        <div class="metric-val" id="ret-vector-nodes">0</div>
        <div class="metric-sub">Dense L2 embeddings</div>
      </div>
    </div>

    <!-- Cleanup Controls & Simulator -->
    <div class="vs-card">
      <div class="vs-card-header">
        <div>
          <div class="vs-card-title">🧹 Memory Pruning & Vacuum Simulator</div>
          <div class="vs-card-subtitle">Safely test cleanup operations in dry-run mode before permanently pruning SQLite records</div>
        </div>
      </div>

      <div style="display: flex; gap: 12px; margin-bottom: 20px;">
        <button class="vs-btn vs-btn-secondary" id="ret-dry-run-btn">
          <span>🔍 Run Dry-Run Simulation</span>
        </button>
        <button class="vs-btn vs-btn-danger" id="ret-live-cleanup-btn">
          <span>⚠️ Execute Live Cleanup</span>
        </button>
      </div>

      <!-- Dry Run Results Box -->
      <div id="ret-results-box" style="display: none; padding: 16px; background: rgba(0,0,0,0.25); border-radius: var(--radius-md); border: 1px solid var(--border-subtle);">
        <div style="font-weight: 600; font-size: 14px; margin-bottom: 8px;" id="ret-results-title">Simulation Results</div>
        <div id="ret-results-content" style="font-size: 13px; line-height: 1.6; color: var(--text-secondary);"></div>
      </div>
    </div>
  `;

  const windowVal = document.getElementById('ret-window-val');
  const totalRecords = document.getElementById('ret-total-records');
  const oldestDate = document.getElementById('ret-oldest-date');
  const vectorNodes = document.getElementById('ret-vector-nodes');

  const dryRunBtn = document.getElementById('ret-dry-run-btn');
  const liveCleanupBtn = document.getElementById('ret-live-cleanup-btn');
  const resultsBox = document.getElementById('ret-results-box');
  const resultsTitle = document.getElementById('ret-results-title');
  const resultsContent = document.getElementById('ret-results-content');

  async function loadRetentionStats() {
    try {
      const data = await api.getRetentionStatus();
      if (data) {
        if (windowVal && data.retention_days !== undefined) {
          windowVal.textContent = `${data.retention_days} Days`;
        }
        if (totalRecords && data.total_entries !== undefined) {
          totalRecords.textContent = data.total_entries.toLocaleString();
        }
        if (oldestDate && data.oldest_entry) {
          oldestDate.textContent = `Oldest: ${data.oldest_entry.slice(0, 10)}`;
        }
        if (vectorNodes && data.index_size !== undefined) {
          vectorNodes.textContent = data.index_size.toLocaleString();
        }
      }
    } catch {
      // Fallback
    }
  }

  // Dry Run
  dryRunBtn.addEventListener('click', async () => {
    dryRunBtn.disabled = true;
    dryRunBtn.innerHTML = `<span>⏳ Simulating...</span>`;
    try {
      const res = await api.runRetentionCleanup(true);
      resultsBox.style.display = 'block';
      resultsTitle.innerHTML = `<span style="color: var(--accent-cyan);">Dry-Run Simulation Report</span>`;
      resultsContent.innerHTML = `
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 8px;">
          <div style="padding: 10px; background: rgba(255,255,255,0.03); border-radius: var(--radius-sm); border: 1px solid var(--border-subtle);">
            <div style="font-size: 11px; color: var(--text-muted);">ENTRIES TO PRUNE</div>
            <div style="font-size: 20px; font-weight: 700; color: var(--status-thinking); font-family: var(--font-mono);">${res.deleted_entries || res.entries_pruned || 0}</div>
          </div>
          <div style="padding: 10px; background: rgba(255,255,255,0.03); border-radius: var(--radius-sm); border: 1px solid var(--border-subtle);">
            <div style="font-size: 11px; color: var(--text-muted);">VECTORS TO PRUNE</div>
            <div style="font-size: 20px; font-weight: 700; color: var(--accent-cyan); font-family: var(--font-mono);">${res.vectors_pruned || 0}</div>
          </div>
        </div>
        <p style="margin-top: 10px; font-size: 12px; color: var(--text-muted);">
          No records were deleted. This simulation calculates all activity logs older than your configured retention window.
        </p>
      `;
      showToast('Dry-run simulation completed!', 'info');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      dryRunBtn.disabled = false;
      dryRunBtn.innerHTML = `<span>🔍 Run Dry-Run Simulation</span>`;
    }
  });

  // Live Cleanup
  liveCleanupBtn.addEventListener('click', async () => {
    if (confirm('Are you sure you want to permanently prune records beyond the retention threshold?')) {
      liveCleanupBtn.disabled = true;
      liveCleanupBtn.innerHTML = `<span>⏳ Pruning...</span>`;
      try {
        const res = await api.runRetentionCleanup(false);
        resultsBox.style.display = 'block';
        resultsTitle.innerHTML = `<span style="color: var(--status-online);">Cleanup Execution Succeeded</span>`;
        resultsContent.innerHTML = `
          <p style="color: var(--text-primary);">
            Successfully purged <strong>${res.deleted_entries || res.entries_pruned || 0}</strong> historical memory entries and compacted FAISS vector indices.
          </p>
        `;
        showToast('Memory retention cleanup executed!', 'success');
        loadRetentionStats();
      } catch (err) {
        showToast(err.message, 'error');
      } finally {
        liveCleanupBtn.disabled = false;
        liveCleanupBtn.innerHTML = `<span>⚠️ Execute Live Cleanup</span>`;
      }
    }
  });

  loadRetentionStats();
}
