/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // TOPBAR TELEMETRY COMPONENT
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from '../api.js';
import { store } from '../state.js';

export function initTopBar() {
  const pulseBadge = document.getElementById('live-pulse-indicator');
  const activeAppEl = document.getElementById('topbar-active-app');
  const activeTitleEl = document.getElementById('topbar-active-title');
  const memoryCountEl = document.getElementById('topbar-memory-count');
  const hudBtn = document.getElementById('topbar-hud-btn');

  if (hudBtn) {
    hudBtn.addEventListener('click', () => {
      store.set('hudActive', true);
    });
  }

  // Subscribe to state updates
  store.subscribe('isOnline', (online) => {
    if (pulseBadge) {
      if (online) {
        pulseBadge.innerHTML = `<span class="pulse-dot"></span> LIVE SYNC`;
        pulseBadge.style.color = 'var(--status-online)';
        pulseBadge.style.borderColor = 'rgba(16, 185, 129, 0.3)';
        pulseBadge.style.background = 'rgba(16, 185, 129, 0.1)';
      } else {
        pulseBadge.innerHTML = `<span class="pulse-dot" style="background: var(--status-error); box-shadow: 0 0 8px var(--status-error);"></span> OFFLINE`;
        pulseBadge.style.color = 'var(--status-error)';
        pulseBadge.style.borderColor = 'rgba(239, 68, 68, 0.3)';
        pulseBadge.style.background = 'rgba(239, 68, 68, 0.1)';
      }
    }
  });

  store.subscribe('activeWindow', (win) => {
    if (activeAppEl) activeAppEl.textContent = win.app_name || 'Idle';
    if (activeTitleEl) activeTitleEl.textContent = win.window_title || 'No foreground window';
  });

  store.subscribe('stats', (stats) => {
    if (memoryCountEl && stats) {
      memoryCountEl.textContent = (stats.total_entries || 0).toLocaleString();
    }
  });

  // Polling loop for active foreground window and system telemetry
  async function pollStatus() {
    try {
      const health = await api.checkHealth();
      store.set('isOnline', !!health);
      store.set('systemHealth', health);

      if (health) {
        // Fetch recent memory to detect current foreground window
        const recent = await api.getRecentActivity(1);
        const entries = Array.isArray(recent) ? recent : (recent?.entries || []);
        if (entries.length > 0) {
          const latest = entries[0];
          store.set('activeWindow', {
            app_name: latest.app_name,
            window_title: latest.window_title,
            project: latest.project,
            seconds: latest.duration_sec
          });
        }

        const stats = await api.getMemoryStats();
        if (stats) {
          store.set('stats', {
            total_entries: stats.total_activity_entries ?? stats.total_entries ?? 0,
            total_seconds: stats.today?.total_seconds ?? stats.total_seconds,
            unique_apps: stats.today?.unique_apps ?? stats.unique_apps,
            unique_projects: stats.total_projects ?? stats.unique_projects,
            ...stats
          });
        }
      }
    } catch (err) {
      store.set('isOnline', false);
    }
  }

  pollStatus();
  setInterval(pollStatus, 6000);
}
