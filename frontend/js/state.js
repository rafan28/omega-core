/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // CLIENT STATE STORE & EVENT EMITTER
 * ═════════════════════════════════════════════════════════════════════
 */

class Store {
  constructor() {
    this.state = {
      currentView: 'dashboard',
      isOnline: false,
      systemHealth: null,
      activeWindow: {
        app_name: 'Idle',
        window_title: 'No active window',
        project: null,
        seconds: 0
      },
      stats: {
        total_entries: 0,
        total_seconds: 0,
        unique_apps: 0,
        unique_projects: 0
      },
      chatMessages: [],
      chatContext: null,
      workspaces: [],
      privacy: {
        excluded_apps: [],
        excluded_title_keywords: []
      },
      retention: null,
      hudActive: false
    };

    this.listeners = new Map();
  }

  get(key) {
    return this.state[key];
  }

  set(key, value) {
    this.state[key] = value;
    this.emit(key, value);
    this.emit('*', { key, value });
  }

  update(key, fn) {
    const newVal = fn(this.state[key]);
    this.set(key, newVal);
  }

  subscribe(key, callback) {
    if (!this.listeners.has(key)) {
      this.listeners.set(key, new Set());
    }
    this.listeners.get(key).add(callback);
    return () => {
      this.listeners.get(key).delete(callback);
    };
  }

  emit(key, data) {
    if (this.listeners.has(key)) {
      this.listeners.get(key).forEach(cb => {
        try {
          cb(data);
        } catch (e) {
          console.error(`Error in listener for ${key}:`, e);
        }
      });
    }
  }
}

export const store = new Store();
