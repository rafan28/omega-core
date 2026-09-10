/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // MASTER APPLICATION CONTROLLER
 * Routing, Global Keyboard Shortcuts, Toast Engine, Subsystem Boot
 * ═════════════════════════════════════════════════════════════════════
 */

import { api } from './api.js';
import { store } from './state.js';
import { initTopBar } from './components/topbar.js';
import { initDashboardView } from './components/dashboardView.js';
import { initChatView } from './components/chatView.js';
import { initMemoryView } from './components/memoryView.js';
import { initWorkspaceView } from './components/workspaceView.js';
import { initPrivacyView } from './components/privacyView.js';
import { initRetentionView } from './components/retentionView.js';
import { initHudOverlay } from './components/hudOverlay.js';

// ─── Toast System ───
export function showToast(message, type = 'info') {
  const container = document.getElementById('toast-container');
  if (!container) return;

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  
  const icon = type === 'success' ? '✓' : type === 'error' ? '✕' : 'ℹ';
  toast.innerHTML = `
    <span style="font-weight: 700; font-family: var(--font-mono);">${icon}</span>
    <span style="font-size: 13px; color: var(--text-primary);">${escapeHtml(message)}</span>
  `;

  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(20px)';
    setTimeout(() => toast.remove(), 200);
  }, 3500);
}

// ─── View Routing ───
function initNavigation() {
  const navItems = document.querySelectorAll('.nav-item');
  const viewPanels = {
    dashboard: document.getElementById('view-dashboard'),
    chat: document.getElementById('view-chat'),
    memory: document.getElementById('view-memory'),
    workspaces: document.getElementById('view-workspaces'),
    privacy: document.getElementById('view-privacy'),
    retention: document.getElementById('view-retention')
  };

  function switchView(viewName) {
    if (!viewPanels[viewName]) return;

    navItems.forEach(item => {
      if (item.getAttribute('data-view') === viewName) {
        item.classList.add('active');
      } else {
        item.classList.remove('active');
      }
    });

    Object.entries(viewPanels).forEach(([name, panel]) => {
      if (name === viewName) {
        panel.classList.add('active');
      } else {
        panel.classList.remove('active');
      }
    });

    store.set('currentView', viewName);
  }

  navItems.forEach(item => {
    item.addEventListener('click', (e) => {
      e.preventDefault();
      const view = item.getAttribute('data-view');
      switchView(view);
    });
  });

  // Hotkey trigger card in sidebar
  const sidebarHotkey = document.getElementById('sidebar-hotkey-trigger');
  if (sidebarHotkey) {
    sidebarHotkey.addEventListener('click', () => {
      store.set('hudActive', true);
    });
  }

  // Global Keyboard Shortcuts
  document.addEventListener('keydown', (e) => {
    // Ctrl+K or Ctrl+Shift+Space to toggle HUD
    if ((e.ctrlKey && e.key.toLowerCase() === 'k') || (e.ctrlKey && e.shiftKey && e.code === 'Space')) {
      e.preventDefault();
      store.set('hudActive', !store.get('hudActive'));
      return;
    }

    // Number navigation 1-6 when not focused in input
    if (!['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName) && !store.get('hudActive')) {
      if (e.key === '1') switchView('dashboard');
      if (e.key === '2') switchView('chat');
      if (e.key === '3') switchView('memory');
      if (e.key === '4') switchView('workspaces');
      if (e.key === '5') switchView('privacy');
      if (e.key === '6') switchView('retention');
    }
  });

  const urlParams = new URLSearchParams(window.location.search);
  const overlayMode = urlParams.get('mode') === 'hud' || urlParams.get('mode') === 'overlay';
  if (overlayMode) {
    document.documentElement.classList.add('overlay-shell');
    store.set('hudActive', true);
  }
}

// ─── App Bootstrap ───
document.addEventListener('DOMContentLoaded', () => {
  // Initialize Topbar
  initTopBar();

  // Initialize View Components
  initDashboardView(document.getElementById('view-dashboard'), showToast);
  initChatView(document.getElementById('view-chat'), showToast);
  initMemoryView(document.getElementById('view-memory'), showToast);
  initWorkspaceView(document.getElementById('view-workspaces'), showToast);
  initPrivacyView(document.getElementById('view-privacy'), showToast);
  initRetentionView(document.getElementById('view-retention'), showToast);

  // Initialize Global Hotkey HUD Overlay
  initHudOverlay(showToast);

  // Initialize Router & Shortcuts
  initNavigation();
});

function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
