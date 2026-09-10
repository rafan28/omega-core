/**
 * ═════════════════════════════════════════════════════════════════════
 * VOIDSHARE // API CLIENT & EVENT STREAM CONNECTOR
 * ═════════════════════════════════════════════════════════════════════
 */

class VoidShareAPI {
  constructor() {
    this.baseUrl = localStorage.getItem('voidshare_api_url') || 'http://127.0.0.1:8000';
    this.apiKey = localStorage.getItem('voidshare_api_key') || 'jarvis-dev-key-change-in-production';
    this.isOnline = false;
  }

  setCredentials(url, key) {
    if (url) {
      this.baseUrl = url.replace(/\/+$/, '');
      localStorage.setItem('voidshare_api_url', this.baseUrl);
    }
    if (key) {
      this.apiKey = key;
      localStorage.setItem('voidshare_api_key', this.apiKey);
    }
  }

  _headers(customHeaders = {}) {
    const headers = {
      'Content-Type': 'application/json',
      ...customHeaders
    };
    if (this.apiKey) {
      headers['X-API-Key'] = this.apiKey;
    }
    return headers;
  }

  async _request(endpoint, options = {}) {
    const url = `${this.baseUrl}${endpoint}`;
    try {
      const response = await fetch(url, {
        ...options,
        headers: this._headers(options.headers)
      });

      if (response.status === 401) {
        throw new Error('API Key Authentication Failed (401). Check Settings.');
      }
      if (response.status === 429) {
        throw new Error('Rate limit exceeded (429). Please wait a moment.');
      }
      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        throw new Error(errData.detail || `Server error (${response.status})`);
      }

      return await response.json();
    } catch (err) {
      console.warn(`[VoidShare API] Error on ${endpoint}:`, err.message);
      throw err;
    }
  }

  // ─── Health & Telemetry ───
  async checkHealth() {
    try {
      const res = await fetch(`${this.baseUrl}/health`);
      this.isOnline = res.ok;
      return res.ok ? await res.json() : null;
    } catch {
      this.isOnline = false;
      return null;
    }
  }

  async getRootInfo() {
    try {
      const res = await fetch(`${this.baseUrl}/`);
      return res.ok ? await res.json() : null;
    } catch {
      return null;
    }
  }

  // ─── Chat & RAG Streaming ───
  async sendChat(message, useContext = true) {
    return this._request('/chat', {
      method: 'POST',
      body: JSON.stringify({ message, use_context: useContext, stream: false })
    });
  }

  async streamChat(message, useContext = true, onToken, onComplete, onError) {
    const url = `${this.baseUrl}/chat/stream`;
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: this._headers(),
        body: JSON.stringify({ message, use_context: useContext, stream: true })
      });

      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop(); // keep last incomplete line

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = line.slice(6);
            if (data === '[DONE]') {
              if (onComplete) onComplete();
              return;
            }
            if (data.startsWith('[ERROR]')) {
              if (onError) onError(data);
              return;
            }
            if (onToken) onToken(data);
          }
        }
      }
      if (onComplete) onComplete();
    } catch (err) {
      if (onError) onError(err.message);
    }
  }

  async getChatHistory() {
    return this._request('/chat/history');
  }

  async clearChatHistory() {
    return this._request('/chat/history', { method: 'DELETE' });
  }

  async getContextBlock() {
    return this._request('/context');
  }

  // ─── Memory & Activity ───
  async getRecentActivity(limit = 20) {
    return this._request(`/memory/recent?limit=${limit}`);
  }

  async getContextStatus() {
    return this._request('/context/status');
  }

  async getTodayActivity() {
    return this._request('/memory/today');
  }

  async getActivityByDate(dateStr) {
    return this._request(`/memory/date/${dateStr}`);
  }

  async getMemoryStats() {
    return this._request('/memory/stats');
  }

  async searchMemory(query, topK = 5) {
    return this._request(`/memory/search?q=${encodeURIComponent(query)}&top_k=${topK}`);
  }

  async triggerEmbedSync(limit = 100) {
    return this._request('/memory/embed', {
      method: 'POST',
      body: JSON.stringify({ limit })
    });
  }

  async summarizeToday(date = null) {
    return this._request('/memory/summarize', {
      method: 'POST',
      body: JSON.stringify({ date })
    });
  }

  async getConcepts() {
    return this._request('/memory/concepts');
  }

  async getPinnedMemories() {
    return this._request('/memory/pinned');
  }

  async pinMemory(content, context = '', tags = '') {
    return this._request('/memory/pin', {
      method: 'POST',
      body: JSON.stringify({ content, context, tags })
    });
  }

  // ─── Workspaces ───
  async getWorkspaces() {
    return this._request('/workspaces');
  }

  async createWorkspace(name, description = '', apps = []) {
    return this._request('/workspaces', {
      method: 'POST',
      body: JSON.stringify({ name, description, apps })
    });
  }

  async launchWorkspace(name) {
    return this._request(`/workspaces/${encodeURIComponent(name)}/launch`, {
      method: 'POST'
    });
  }

  async snapshotWorkspace(name) {
    return this._request('/workspaces/snapshot', {
      method: 'POST',
      body: JSON.stringify({ name })
    });
  }

  async deleteWorkspace(name) {
    return this._request(`/workspaces/${encodeURIComponent(name)}`, {
      method: 'DELETE'
    });
  }

  // ─── Actions & Intent Dispatcher ───
  async dispatchAction(message) {
    return this._request('/actions/dispatch', {
      method: 'POST',
      body: JSON.stringify({ message })
    });
  }

  async openApp(appName, args = []) {
    return this._request('/actions/open-app', {
      method: 'POST',
      body: JSON.stringify({ app_name: appName, args })
    });
  }

  async openUrl(url, browser = null) {
    return this._request('/actions/open-url', {
      method: 'POST',
      body: JSON.stringify({ url, browser })
    });
  }

  async getSystemInfo() {
    return this._request('/actions/system-info');
  }

  async getOpenWindows() {
    return this._request('/actions/open-windows');
  }

  // ─── Privacy ───
  async getPrivacySettings() {
    return this._request('/privacy/settings');
  }

  async excludeApp(appName) {
    return this._request('/privacy/exclude-app', {
      method: 'POST',
      body: JSON.stringify({ app_name: appName })
    });
  }

  async removeExcludedApp(appName) {
    return this._request(`/privacy/exclude-app/${encodeURIComponent(appName)}`, {
      method: 'DELETE'
    });
  }

  async addRedactionKeyword(keyword) {
    return this._request('/privacy/keyword', {
      method: 'POST',
      body: JSON.stringify({ keyword })
    });
  }

  async removeRedactionKeyword(keyword) {
    return this._request(`/privacy/keyword/${encodeURIComponent(keyword)}`, {
      method: 'DELETE'
    });
  }

  // ─── Retention ───
  async getRetentionStatus() {
    return this._request('/retention/status');
  }

  async runRetentionCleanup(dryRun = false) {
    return this._request('/retention/cleanup', {
      method: 'POST',
      body: JSON.stringify({ dry_run: dryRun })
    });
  }
}

export const api = new VoidShareAPI();
