/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // PRIVACY & REDACTION CONTROL VIEW
 * App blacklist, Title redactions, Live interactive sandbox tester
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';

export function initPrivacyView(container, showToast) {
  container.innerHTML = `
    <!-- Top Header -->
    <div style="margin-bottom: 24px;">
      <h2 style="font-size: 20px; font-weight: 700; color: var(--text-heading);">Privacy & Redaction Engine</h2>
      <p style="font-size: 13px; color: var(--text-muted); margin-top: 4px;">
        Zero data leakage. Manage application blacklists (never tracked) and regex keywords that automatically redact sensitive window titles before database commits.
      </p>
    </div>

    <!-- Live Sandbox Tester -->
    <div class="vs-card" style="margin-bottom: 24px; border-color: var(--border-accent);">
      <div class="vs-card-header">
        <div>
          <div class="vs-card-title">🧪 Live Redaction Sandbox Tester</div>
          <div class="vs-card-subtitle">Test how current privacy rules evaluate sample application names and window titles</div>
        </div>
        <span class="vs-badge vs-badge-cyan">INTERACTIVE AUDIT</span>
      </div>

      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 12px;">
        <div class="vs-input-group" style="margin: 0;">
          <label class="vs-label">Test Application Name</label>
          <input type="text" id="priv-test-app" class="vs-input" placeholder="e.g. 1Password.exe or Chrome" value="1Password" />
        </div>
        <div class="vs-input-group" style="margin: 0;">
          <label class="vs-label">Test Window Title</label>
          <input type="text" id="priv-test-title" class="vs-input" placeholder="e.g. Personal - master password vault" value="Personal master password vault" />
        </div>
      </div>

      <div id="priv-test-result" style="padding: 12px 16px; background: rgba(0,0,0,0.25); border-radius: var(--radius-md); border: 1px solid var(--border-subtle); display: flex; justify-content: space-between; align-items: center;">
        <div style="display: flex; gap: 10px; align-items: center;">
          <span class="vs-badge vs-badge-emerald" id="priv-result-status">TRACK ALLOWED</span>
          <span style="font-size: 13px; color: var(--text-primary);" id="priv-result-text">Output Title: Personal master password vault</span>
        </div>
      </div>
    </div>

    <!-- 2 Column Management Grid -->
    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 24px;">
      
      <!-- Excluded Apps Card -->
      <div class="vs-card">
        <div class="vs-card-header">
          <div>
            <div class="vs-card-title">🚫 Excluded Applications Blacklist</div>
            <div class="vs-card-subtitle">These apps are completely ignored during foreground polling</div>
          </div>
        </div>

        <form id="priv-add-app-form" style="display: flex; gap: 8px; margin-bottom: 16px;">
          <input type="text" id="priv-app-input" class="vs-input" placeholder="e.g. Bitwarden, KeePassXC, Signal" required />
          <button type="submit" class="vs-btn vs-btn-primary vs-btn-sm">+ Exclude</button>
        </form>

        <div id="priv-apps-list" style="display: flex; flex-direction: column; gap: 8px; max-height: 280px; overflow-y: auto;">
          <div style="color: var(--text-muted); text-align: center; padding: 20px;">Loading excluded apps...</div>
        </div>
      </div>

      <!-- Redaction Keywords Card -->
      <div class="vs-card">
        <div class="vs-card-header">
          <div>
            <div class="vs-card-title">🔒 Window Title Redaction Keywords</div>
            <div class="vs-card-subtitle">Matching strings are replaced with [REDACTED] before logging</div>
          </div>
        </div>

        <form id="priv-add-kw-form" style="display: flex; gap: 8px; margin-bottom: 16px;">
          <input type="text" id="priv-kw-input" class="vs-input" placeholder="e.g. password, incognito, secret, payroll" required />
          <button type="submit" class="vs-btn vs-btn-primary vs-btn-sm">+ Keyword</button>
        </form>

        <div id="priv-kw-list" style="display: flex; flex-direction: column; gap: 8px; max-height: 280px; overflow-y: auto;">
          <div style="color: var(--text-muted); text-align: center; padding: 20px;">Loading redaction keywords...</div>
        </div>
      </div>

    </div>
  `;

  // DOM Elements
  const testAppInput = document.getElementById('priv-test-app');
  const testTitleInput = document.getElementById('priv-test-title');
  const resultStatus = document.getElementById('priv-result-status');
  const resultText = document.getElementById('priv-result-text');

  const addAppForm = document.getElementById('priv-add-app-form');
  const appInput = document.getElementById('priv-app-input');
  const appsList = document.getElementById('priv-apps-list');

  const addKwForm = document.getElementById('priv-add-kw-form');
  const kwInput = document.getElementById('priv-kw-input');
  const kwList = document.getElementById('priv-kw-list');

  let cachedExcludedApps = [];
  let cachedKeywords = [];

  // Update Live Sandbox Output
  function updateSandbox() {
    const app = (testAppInput.value || '').trim().toLowerCase();
    const title = testTitleInput.value || '';

    // Check app exclusion
    const isAppExcluded = cachedExcludedApps.some(ex => app.includes(ex.toLowerCase()));
    if (isAppExcluded) {
      resultStatus.className = 'vs-badge vs-badge-redacted';
      resultStatus.textContent = 'BLOCKED FROM TRACKING';
      resultText.textContent = `Application "${app}" is on the blacklist. No event will be logged.`;
      return;
    }

    // Check title redaction
    let redactedTitle = title;
    let wasRedacted = false;
    for (const kw of cachedKeywords) {
      if (kw && title.toLowerCase().includes(kw.toLowerCase())) {
        wasRedacted = true;
        break;
      }
    }

    if (wasRedacted) {
      resultStatus.className = 'vs-badge vs-badge-amber';
      resultStatus.textContent = 'TITLE REDACTED';
      resultText.innerHTML = `Output Title: <span style="color: #FDA4AF; font-weight: 600;">[REDACTED]</span>`;
    } else {
      resultStatus.className = 'vs-badge vs-badge-emerald';
      resultStatus.textContent = 'TRACK ALLOWED';
      resultText.textContent = `Output Title: ${title || '(empty)'}`;
    }
  }

  testAppInput.addEventListener('input', updateSandbox);
  testTitleInput.addEventListener('input', updateSandbox);

  // Load Settings
  async function loadPrivacyRules() {
    try {
      const data = await api.getPrivacySettings();
      cachedExcludedApps = data.excluded_apps || [];
      cachedKeywords = data.excluded_title_keywords || [];

      // Render Apps List
      if (cachedExcludedApps.length === 0) {
        appsList.innerHTML = `<div style="color: var(--text-muted); text-align: center; padding: 20px;">No excluded apps configured.</div>`;
      } else {
        appsList.innerHTML = cachedExcludedApps.map(app => `
          <div style="display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: rgba(255,255,255,0.03); border: 1px solid var(--border-subtle); border-radius: var(--radius-md);">
            <span style="font-weight: 500; font-family: var(--font-mono); color: var(--text-heading); font-size: 13px;">🚫 ${escapeHtml(app)}</span>
            <button class="vs-btn vs-btn-danger vs-btn-sm priv-del-app-btn" data-app="${escapeHtml(app)}" style="padding: 2px 8px;">Remove</button>
          </div>
        `).join('');

        appsList.querySelectorAll('.priv-del-app-btn').forEach(btn => {
          btn.addEventListener('click', async () => {
            const a = btn.getAttribute('data-app');
            try {
              await api.removeExcludedApp(a);
              showToast(`Removed "${a}" from blacklist.`, 'info');
              loadPrivacyRules();
            } catch (err) {
              showToast(err.message, 'error');
            }
          });
        });
      }

      // Render Keywords List
      if (cachedKeywords.length === 0) {
        kwList.innerHTML = `<div style="color: var(--text-muted); text-align: center; padding: 20px;">No redaction keywords configured.</div>`;
      } else {
        kwList.innerHTML = cachedKeywords.map(kw => `
          <div style="display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: rgba(255,255,255,0.03); border: 1px solid var(--border-subtle); border-radius: var(--radius-md);">
            <span style="font-weight: 500; font-family: var(--font-mono); color: var(--accent-cyan); font-size: 13px;">🔒 ${escapeHtml(kw)}</span>
            <button class="vs-btn vs-btn-danger vs-btn-sm priv-del-kw-btn" data-kw="${escapeHtml(kw)}" style="padding: 2px 8px;">Remove</button>
          </div>
        `).join('');

        kwList.querySelectorAll('.priv-del-kw-btn').forEach(btn => {
          btn.addEventListener('click', async () => {
            const k = btn.getAttribute('data-kw');
            try {
              await api.removeRedactionKeyword(k);
              showToast(`Removed keyword "${k}".`, 'info');
              loadPrivacyRules();
            } catch (err) {
              showToast(err.message, 'error');
            }
          });
        });
      }

      updateSandbox();
    } catch (e) {
      appsList.innerHTML = `<div style="color: var(--status-error); padding: 16px;">Failed to load privacy rules: ${escapeHtml(e.message)}</div>`;
    }
  }

  // Add App Form
  addAppForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const appName = appInput.value.trim();
    if (!appName) return;

    try {
      await api.excludeApp(appName);
      appInput.value = '';
      showToast(`Added "${appName}" to exclusion list.`, 'success');
      loadPrivacyRules();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  // Add Keyword Form
  addKwForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const kw = kwInput.value.trim();
    if (!kw) return;

    try {
      await api.addRedactionKeyword(kw);
      kwInput.value = '';
      showToast(`Added keyword "${kw}".`, 'success');
      loadPrivacyRules();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  loadPrivacyRules();
}

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
