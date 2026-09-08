/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // WORKSPACE MANAGEMENT VIEW
 * Named presets, Batch application launch, Desktop snapshotting
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';

export function initWorkspaceView(container, showToast) {
  container.innerHTML = `
    <!-- Top Action Bar -->
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
      <div>
        <h2 style="font-size: 20px; font-weight: 700; color: var(--text-heading);">Workspace Orchestration</h2>
        <p style="font-size: 13px; color: var(--text-muted); margin-top: 4px;">
          Manage named application suites, batch launch development environments, or snapshot open desktop windows.
        </p>
      </div>
      
      <div style="display: flex; gap: 10px;">
        <button class="vs-btn vs-btn-secondary" id="ws-snapshot-btn">
          <span>📸 Snapshot Open Windows</span>
        </button>
        <button class="vs-btn vs-btn-primary" id="ws-create-btn">
          <span>+ New Workspace</span>
        </button>
      </div>
    </div>

    <!-- Workspaces Cards Grid -->
    <div id="ws-grid" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 20px;">
      <div style="color: var(--text-muted); text-align: center; padding: 40px; grid-column: 1 / -1;">
        Loading configured workspaces...
      </div>
    </div>

    <!-- Create Workspace Modal -->
    <div class="vs-modal-backdrop" id="ws-modal">
      <div class="vs-modal-card">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;">
          <h3 style="font-size: 16px; font-weight: 600; color: var(--text-heading);" id="ws-modal-title">Create Workspace</h3>
          <button class="vs-btn vs-btn-ghost vs-btn-sm" id="ws-modal-close">✕</button>
        </div>

        <form id="ws-modal-form">
          <div class="vs-input-group">
            <label class="vs-label">Workspace Name</label>
            <input type="text" id="ws-modal-name" class="vs-input" placeholder="e.g. Code, Research, Design" required />
          </div>

          <div class="vs-input-group">
            <label class="vs-label">Description (Optional)</label>
            <input type="text" id="ws-modal-desc" class="vs-input" placeholder="e.g. Frontend development stack" />
          </div>

          <div class="vs-input-group">
            <label class="vs-label">Applications (Comma separated)</label>
            <input type="text" id="ws-modal-apps" class="vs-input" placeholder="e.g. Code, chrome, WindowsTerminal, Slack" />
            <span style="font-size: 11px; color: var(--text-muted);">Enter process names or executable paths.</span>
          </div>

          <div style="display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px;">
            <button type="button" class="vs-btn vs-btn-secondary" id="ws-modal-cancel">Cancel</button>
            <button type="submit" class="vs-btn vs-btn-primary" id="ws-modal-submit">Save Workspace</button>
          </div>
        </form>
      </div>
    </div>
  `;

  const grid = document.getElementById('ws-grid');
  const snapshotBtn = document.getElementById('ws-snapshot-btn');
  const createBtn = document.getElementById('ws-create-btn');
  const modal = document.getElementById('ws-modal');
  const modalClose = document.getElementById('ws-modal-close');
  const modalCancel = document.getElementById('ws-modal-cancel');
  const modalForm = document.getElementById('ws-modal-form');
  const modalName = document.getElementById('ws-modal-name');
  const modalDesc = document.getElementById('ws-modal-desc');
  const modalApps = document.getElementById('ws-modal-apps');

  function openModal() {
    modalForm.reset();
    modal.classList.add('active');
  }

  function closeModal() {
    modal.classList.remove('active');
  }

  createBtn.addEventListener('click', openModal);
  modalClose.addEventListener('click', closeModal);
  modalCancel.addEventListener('click', closeModal);

  // Snapshot trigger
  snapshotBtn.addEventListener('click', async () => {
    const wsName = prompt('Enter a name for this snapshot workspace (e.g. "DevSession"):');
    if (!wsName) return;

    try {
      showToast('Capturing live foreground windows...', 'info');
      const res = await api.snapshotWorkspace(wsName);
      showToast(`Snapshot saved! Captured ${res.app_count || 0} apps in "${wsName}".`, 'success');
      loadWorkspaces();
    } catch (err) {
      showToast(`Snapshot error: ${err.message}`, 'error');
    }
  });

  // Modal Save
  modalForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = modalName.value.trim();
    const desc = modalDesc.value.trim();
    const apps = modalApps.value.split(',').map(a => a.trim()).filter(Boolean);

    if (!name) return;

    try {
      await api.createWorkspace(name, desc, apps);
      closeModal();
      showToast(`Workspace "${name}" saved!`, 'success');
      loadWorkspaces();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  // Load Workspaces Grid
  async function loadWorkspaces() {
    try {
      const data = await api.getWorkspaces();
      const workspaces = Array.isArray(data) ? data : (data.workspaces || []);

      if (!workspaces || workspaces.length === 0) {
        grid.innerHTML = `
          <div style="color: var(--text-muted); text-align: center; padding: 48px; grid-column: 1 / -1; background: var(--bg-glass-card); border-radius: var(--radius-lg); border: 1px dashed var(--border-subtle);">
            <div style="font-size: 32px; margin-bottom: 12px;">🗂️</div>
            <div style="font-size: 15px; font-weight: 600; color: var(--text-heading);">No Workspaces Configured</div>
            <p style="font-size: 13px; color: var(--text-muted); margin-top: 4px; max-width: 400px; margin-left: auto; margin-right: auto;">
              Create your first preset or snapshot current desktop apps to automate multi-app launching.
            </p>
            <button class="vs-btn vs-btn-primary vs-btn-sm" style="margin-top: 16px;" id="empty-create-ws-btn">+ Create Preset</button>
          </div>
        `;
        document.getElementById('empty-create-ws-btn')?.addEventListener('click', openModal);
        return;
      }

      grid.innerHTML = workspaces.map(ws => `
        <div class="vs-card vs-card-elevated" style="display: flex; flex-direction: column; justify-content: space-between;">
          <div>
            <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 10px;">
              <div>
                <div style="font-size: 16px; font-weight: 700; color: var(--text-heading);">${escapeHtml(ws.name)}</div>
                <div style="font-size: 12px; color: var(--text-muted); margin-top: 2px;">
                  ${ws.description ? escapeHtml(ws.description) : 'No description provided'}
                </div>
              </div>
              <span class="vs-badge vs-badge-cyan">${ws.app_count || ws.apps?.length || 0} APPS</span>
            </div>

            <div style="display: flex; flex-wrap: wrap; gap: 6px; margin: 14px 0;">
              ${(ws.apps || []).map(app => `
                <span style="display: inline-flex; align-items: center; gap: 4px; padding: 4px 8px; background: rgba(255,255,255,0.06); border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); font-size: 11.5px; font-family: var(--font-mono); color: var(--text-primary);">
                  💻 ${escapeHtml(app)}
                </span>
              `).join('')}
            </div>
          </div>

          <div style="display: flex; justify-content: space-between; align-items: center; border-top: 1px solid var(--border-subtle); padding-top: 14px; margin-top: 10px;">
            <div style="font-size: 11px; font-family: var(--font-mono); color: var(--text-muted);">
              Uses: <strong style="color: var(--text-heading);">${ws.use_count || 0}</strong>
            </div>

            <div style="display: flex; gap: 8px;">
              <button class="vs-btn vs-btn-danger vs-btn-sm ws-delete-btn" data-name="${escapeHtml(ws.name)}" title="Delete workspace">🗑️</button>
              <button class="vs-btn vs-btn-primary vs-btn-sm ws-launch-btn" data-name="${escapeHtml(ws.name)}">
                <span>🚀 Launch</span>
              </button>
            </div>
          </div>
        </div>
      `).join('');

      // Attach Launch Buttons
      grid.querySelectorAll('.ws-launch-btn').forEach(btn => {
        btn.addEventListener('click', async () => {
          const name = btn.getAttribute('data-name');
          btn.disabled = true;
          btn.innerHTML = `<span>⏳ Launching...</span>`;
          try {
            const res = await api.launchWorkspace(name);
            showToast(`Launched ${res.apps_launched || 0} apps in "${name}"!`, 'success');
            loadWorkspaces();
          } catch (err) {
            showToast(err.message, 'error');
          } finally {
            btn.disabled = false;
            btn.innerHTML = `<span>🚀 Launch</span>`;
          }
        });
      });

      // Attach Delete Buttons
      grid.querySelectorAll('.ws-delete-btn').forEach(btn => {
        btn.addEventListener('click', async () => {
          const name = btn.getAttribute('data-name');
          if (confirm(`Are you sure you want to delete workspace "${name}"?`)) {
            try {
              await api.deleteWorkspace(name);
              showToast(`Workspace "${name}" removed.`, 'info');
              loadWorkspaces();
            } catch (err) {
              showToast(err.message, 'error');
            }
          }
        });
      });

    } catch (err) {
      grid.innerHTML = `<div style="color: var(--status-error); padding: 24px; grid-column: 1 / -1;">Failed to load workspaces: ${escapeHtml(err.message)}</div>`;
    }
  }

  loadWorkspaces();
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
