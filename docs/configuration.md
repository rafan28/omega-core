# Omega Configuration Reference

Settings are loaded from `config.json` with optional `JARVIS_<KEY>` environment variable overrides (via `.env` when running from source).

- **Installed Windows path:** `%APPDATA%\Omega\config.json` (seeded from bundled defaults on first run and preserved across app updates).
- **Development path:** Repository root `config.json` (unless `OMEGA_DATA_DIR` is set).

---

## `config.json` Keys

| Key | Default | Env Override | Description |
|---|---|---|---|
| `model` | `"llama3.2"` | `JARVIS_MODEL` | Ollama model name used for document analysis and AI chat |
| `llm_timeout_seconds` | `10` | — | Timeout (seconds) for planner/LLM fast-path requests |
| `system_prompt` | `"You are Jarvis..."` | — | Base system prompt used by local chat context |
| `max_context_tokens` | `2048` | `JARVIS_MAX_CONTEXT_TOKENS` | Token budget for assembled RAG context blocks |
| `tracker_poll_interval` | `30` | `JARVIS_TRACKER_POLL_INTERVAL` | Foreground window activity poll interval (seconds) |
| `embed_sync_interval_minutes` | `15` | `JARVIS_EMBED_SYNC_INTERVAL_MINUTES` | Background scheduler interval for syncing unembedded rows into FAISS |
| `summary_hour` / `summary_minute` | `23` / `30` | `JARVIS_SUMMARY_HOUR`, `JARVIS_SUMMARY_MINUTE` | Local 24-hour schedule for daily activity rollup |
| `max_recent_activity` | `20` | `JARVIS_MAX_RECENT_ACTIVITY` | Maximum recent activity entries pulled into context |
| `search_top_k` | `5` | `JARVIS_SEARCH_TOP_K` | Top semantic matches retrieved from FAISS |
| `api_key` | *(bundled dev value)* | `JARVIS_API_KEY` | Header value checked against `X-API-Key` |
| `requests_per_minute` | `60` | `JARVIS_REQUESTS_PER_MINUTE` | Per-IP API rate limit |
| `memory_retention_days` | `30` | `JARVIS_MEMORY_RETENTION_DAYS` | Retention window before cleanup (`auto_cleanup`) |
| `auto_cleanup` | `true` | `JARVIS_AUTO_CLEANUP` | Enable automatic TTL cleanup of aged logs |
| `hotkey` | `"Ctrl+Space"` | — | Primary global launcher hotkey |
| `hotkey_fallback` | `"Ctrl+Alt+Space"` | — | Fallback launcher hotkey when primary is taken |
| `hotkey_web` | `"Ctrl+Shift+Space"` | — | Primary global Google Search mode hotkey |
| `hotkey_web_fallback` | `"Ctrl+Shift+Alt+Space"` | — | Fallback Google Search mode hotkey |
| `double_press_ms` | `300` | — | Window threshold setting in shell config |
| `auto_start` | `true` *(when unset)* | — | Automatic sign-in launch via `HKCU\...\Run\Omega` (managed by tray / search command) |
| `productivity_modes` | `study`, `gaming` | — | Built-in workspace preset bindings |

---

## Privacy Exclusions (`privacy.json`)

Stored in `%APPDATA%\Omega\privacy.json` (installed) or `privacy.json` in repo root (dev):

- `excluded_apps`: `["1Password", "KeePass", "Bitwarden"]` — skipped entirely by `ActivityTracker`.
- `excluded_title_keywords`: `["password", "private", "incognito"]` — redacts matching window titles to `[REDACTED]` before SQLite storage.
