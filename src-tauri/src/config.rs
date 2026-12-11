//! Configuration manager for Omega shell.
//!
//! Hotkey defaults are defined here as constants and loaded from config.json.
//! User overrides are persisted in the user's AppData directory so they
//! survive application updates and reinstalls.

use serde::{Deserialize, Serialize};
use std::path::PathBuf;

pub const DEFAULT_HOTKEY: &str = "Ctrl+Space";
pub const DEFAULT_HOTKEY_FALLBACK: &str = "Ctrl+Alt+Space";
pub const DEFAULT_HOTKEY_WEB: &str = "Ctrl+Shift+Space";
pub const DEFAULT_HOTKEY_WEB_FALLBACK: &str = "Ctrl+Shift+Alt+Space";
pub const DEFAULT_DOUBLE_PRESS_MS: u64 = 300;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AppConfig {
    #[serde(default = "default_hotkey")]
    pub hotkey: String,

    #[serde(default = "default_hotkey_fallback")]
    pub hotkey_fallback: String,

    #[serde(default = "default_hotkey_web")]
    pub hotkey_web: String,

    #[serde(default = "default_hotkey_web_fallback")]
    pub hotkey_web_fallback: String,

    #[serde(default = "default_double_press_ms")]
    pub double_press_ms: u64,

    #[serde(default)]
    pub api_key: String,

    #[serde(default)]
    pub auto_start: Option<bool>,
}

fn default_hotkey() -> String {
    DEFAULT_HOTKEY.to_string()
}

fn default_hotkey_fallback() -> String {
    DEFAULT_HOTKEY_FALLBACK.to_string()
}

fn default_hotkey_web() -> String {
    DEFAULT_HOTKEY_WEB.to_string()
}

fn default_hotkey_web_fallback() -> String {
    DEFAULT_HOTKEY_WEB_FALLBACK.to_string()
}

fn default_double_press_ms() -> u64 {
    DEFAULT_DOUBLE_PRESS_MS
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            hotkey: default_hotkey(),
            hotkey_fallback: default_hotkey_fallback(),
            hotkey_web: default_hotkey_web(),
            hotkey_web_fallback: default_hotkey_web_fallback(),
            double_press_ms: default_double_press_ms(),
            api_key: String::new(),
            auto_start: None,
        }
    }
}

/// Returns the path to the user's persistent config file in %APPDATA%/Omega/config.json
pub fn get_user_config_path() -> PathBuf {
    let base = std::env::var("APPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("."));
    base.join("Omega").join("config.json")
}

/// Legacy user config path for seamless migration
fn get_legacy_user_config_path() -> PathBuf {
    let base = std::env::var("APPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("."));
    base.join("omega-core").join("config.json")
}

/// Load configuration, checking bundled/workspace defaults first, then user AppData overrides.
pub fn load_config() -> AppConfig {
    let mut config = AppConfig::default();
    if config.api_key.is_empty() {
        config.api_key = "jarvis-dev-key-change-in-production".to_string();
    }

    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("config.json"));
            candidates.push(dir.join("resources").join("config.json"));
        }
    }
    for p in ["../../../config.json", "../../config.json", "../config.json", "config.json"] {
        candidates.push(PathBuf::from(p));
    }

    // 1. Try reading bundled or workspace config.json first as baseline
    for p in candidates {
        if let Ok(txt) = std::fs::read_to_string(&p) {
            if let Ok(parsed) = serde_json::from_str::<serde_json::Value>(&txt) {
                if let Some(k) = parsed.get("api_key").and_then(|x| x.as_str()) {
                    config.api_key = k.to_string();
                }
                if let Some(hk) = parsed.get("hotkey").and_then(|x| x.as_str()) {
                    config.hotkey = hk.to_string();
                }
                if let Some(fb) = parsed.get("hotkey_fallback").and_then(|x| x.as_str()) {
                    config.hotkey_fallback = fb.to_string();
                }
                if let Some(hw) = parsed.get("hotkey_web").and_then(|x| x.as_str()) {
                    config.hotkey_web = hw.to_string();
                }
                if let Some(hwb) = parsed.get("hotkey_web_fallback").and_then(|x| x.as_str()) {
                    config.hotkey_web_fallback = hwb.to_string();
                }
                if let Some(dp) = parsed.get("double_press_ms").and_then(|x| x.as_u64()) {
                    config.double_press_ms = dp;
                }
                if let Some(as_flag) = parsed.get("auto_start").and_then(|x| x.as_bool()) {
                    config.auto_start = Some(as_flag);
                }
                break;
            }
        }
    }

    // 2. Check user AppData overrides (survives updates; also check legacy omega-core path)
    let user_path = get_user_config_path();
    let legacy_path = get_legacy_user_config_path();
    let effective_user_path = if user_path.exists() { user_path } else { legacy_path };
    if let Ok(txt) = std::fs::read_to_string(&effective_user_path) {
        if let Ok(user_cfg) = serde_json::from_str::<AppConfig>(&txt) {
            if !user_cfg.hotkey.is_empty() {
                config.hotkey = user_cfg.hotkey;
            }
            if !user_cfg.hotkey_fallback.is_empty() {
                config.hotkey_fallback = user_cfg.hotkey_fallback;
            }
            if !user_cfg.hotkey_web.is_empty() {
                config.hotkey_web = user_cfg.hotkey_web;
            }
            if !user_cfg.hotkey_web_fallback.is_empty() {
                config.hotkey_web_fallback = user_cfg.hotkey_web_fallback;
            }
            if user_cfg.double_press_ms > 0 {
                config.double_press_ms = user_cfg.double_press_ms;
            }
            if !user_cfg.api_key.is_empty() {
                config.api_key = user_cfg.api_key;
            }
            if user_cfg.auto_start.is_some() {
                config.auto_start = user_cfg.auto_start;
            }
        }
    }

    config
}

fn write_user_config(config: &AppConfig) -> Result<(), String> {
    let path = get_user_config_path();
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }

    // Preserve any backend/user keys (e.g. model, productivity_modes) already in config.json
    let mut root = if let Ok(existing_txt) = std::fs::read_to_string(&path) {
        serde_json::from_str::<serde_json::Value>(&existing_txt)
            .ok()
            .and_then(|v| v.as_object().cloned())
            .unwrap_or_default()
    } else {
        serde_json::Map::new()
    };

    root.insert("hotkey".to_string(), serde_json::Value::String(config.hotkey.clone()));
    root.insert("hotkey_fallback".to_string(), serde_json::Value::String(config.hotkey_fallback.clone()));
    root.insert("hotkey_web".to_string(), serde_json::Value::String(config.hotkey_web.clone()));
    root.insert("hotkey_web_fallback".to_string(), serde_json::Value::String(config.hotkey_web_fallback.clone()));
    root.insert("double_press_ms".to_string(), serde_json::Value::from(config.double_press_ms));
    root.insert("api_key".to_string(), serde_json::Value::String(config.api_key.clone()));
    if let Some(flag) = config.auto_start {
        root.insert("auto_start".to_string(), serde_json::Value::Bool(flag));
    }

    let json = serde_json::to_string_pretty(&serde_json::Value::Object(root))
        .map_err(|e| format!("Serialization error: {}", e))?;
    std::fs::write(&path, json)
        .map_err(|e| format!("Failed to write user config: {}", e))?;

    Ok(())
}

/// Persist an updated hotkey string to the user's AppData configuration.
pub fn persist_hotkey(hotkey: &str) -> Result<(), String> {
    let mut config = load_config();
    config.hotkey = hotkey.to_string();
    write_user_config(&config)
}

/// Persist the user's Windows login auto-start preference in AppData configuration.
pub fn persist_autostart(enabled: bool) -> Result<AppConfig, String> {
    let mut config = load_config();
    config.auto_start = Some(enabled);
    write_user_config(&config)?;
    Ok(config)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_load_config_api_key() {
        let cfg = load_config();
        println!("Loaded API Key: '{}'", cfg.api_key);
        println!("Loaded Hotkey: '{}'", cfg.hotkey);
    }
}
