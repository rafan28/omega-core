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
const LEGACY_PLACEHOLDER_KEY: &str = "jarvis-dev-key-change-in-production";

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

pub fn is_placeholder_api_key(key: &str) -> bool {
    let trimmed = key.trim();
    trimmed.is_empty()
        || trimmed == LEGACY_PLACEHOLDER_KEY
        || trimmed == "your-secure-api-key-here"
}

#[cfg(windows)]
fn generate_secure_api_key() -> String {
    #[link(name = "bcrypt")]
    extern "system" {
        fn BCryptGenRandom(
            h_algorithm: isize,
            pb_buffer: *mut u8,
            cb_buffer: u32,
            dw_flags: u32,
        ) -> i32;
    }
    const BCRYPT_USE_SYSTEM_PREFERRED_RNG: u32 = 0x00000002;
    let mut bytes = [0u8; 32];
    let status = unsafe {
        BCryptGenRandom(
            0,
            bytes.as_mut_ptr(),
            bytes.len() as u32,
            BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        )
    };
    if status != 0 {
        panic!("BCryptGenRandom failed while generating API key: 0x{:08x}", status);
    }
    let hex: String = bytes.iter().map(|b| format!("{:02x}", b)).collect();
    format!("omega_{}", hex)
}

#[cfg(not(windows))]
fn generate_secure_api_key() -> String {
    use std::io::Read;
    let mut bytes = [0u8; 32];
    let mut f = std::fs::File::open("/dev/urandom")
        .expect("Failed to open /dev/urandom for API key generation");
    f.read_exact(&mut bytes)
        .expect("Failed to read entropy for API key generation");
    let hex: String = bytes.iter().map(|b| format!("{:02x}", b)).collect();
    format!("omega_{}", hex)
}

/// Returns the path to the user's persistent config file in %APPDATA%/Omega/config.json
/// (or %OMEGA_DATA_DIR%/config.json when overridden).
pub fn get_user_config_path() -> PathBuf {
    if let Ok(env_dir) = std::env::var("OMEGA_DATA_DIR") {
        let clean = env_dir.trim();
        if !clean.is_empty() {
            return PathBuf::from(clean).join("config.json");
        }
    }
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

fn bundled_config_candidates() -> Vec<PathBuf> {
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
    candidates
}

fn read_bundled_config_object() -> Option<serde_json::Map<String, serde_json::Value>> {
    for p in bundled_config_candidates() {
        if let Ok(txt) = std::fs::read_to_string(&p) {
            if let Ok(parsed) = serde_json::from_str::<serde_json::Value>(&txt) {
                if let Some(obj) = parsed.as_object() {
                    return Some(obj.clone());
                }
            }
        }
    }
    None
}

/// Load configuration, checking bundled/workspace defaults first, then user AppData overrides.
/// Generates and persists a unique CSPRNG API key on first launch if none is configured.
pub fn load_config() -> AppConfig {
    let mut config = AppConfig::default();

    // 1. Read bundled or workspace config.json first as non-secret baseline
    if let Some(parsed) = read_bundled_config_object() {
        if let Some(k) = parsed.get("api_key").and_then(|x| x.as_str()) {
            if !is_placeholder_api_key(k) {
                config.api_key = k.trim().to_string();
            }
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
    }

    // 2. Check user AppData overrides (survives updates; also check legacy omega-core path)
    let user_path = get_user_config_path();
    let legacy_path = get_legacy_user_config_path();
    let effective_user_path = if user_path.exists() || std::env::var("OMEGA_DATA_DIR").ok().filter(|s| !s.trim().is_empty()).is_some() {
        user_path.clone()
    } else {
        legacy_path
    };
    let mut user_has_real_key = false;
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
            if !is_placeholder_api_key(&user_cfg.api_key) {
                config.api_key = user_cfg.api_key.trim().to_string();
                user_has_real_key = true;
            }
            if user_cfg.auto_start.is_some() {
                config.auto_start = user_cfg.auto_start;
            }
        }
    }

    // 3. Respect explicit JARVIS_API_KEY env var if non-placeholder (consistent with Python)
    if let Ok(env_key) = std::env::var("JARVIS_API_KEY") {
        if !is_placeholder_api_key(&env_key) {
            config.api_key = env_key.trim().to_string();
            return config;
        }
    }

    // 4. First launch or legacy placeholder migration: generate per-install key & persist in %APPDATA%\Omega
    if !user_has_real_key && is_placeholder_api_key(&config.api_key) {
        config.api_key = generate_secure_api_key();
        let _ = write_user_config(&config);
    }

    config
}

fn write_user_config(config: &AppConfig) -> Result<(), String> {
    let path = get_user_config_path();
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }

    // Preserve existing user/backend keys, or seed defaults from bundled config.json on first creation
    let mut root = if let Ok(existing_txt) = std::fs::read_to_string(&path) {
        serde_json::from_str::<serde_json::Value>(&existing_txt)
            .ok()
            .and_then(|v| v.as_object().cloned())
            .unwrap_or_default()
    } else {
        read_bundled_config_object().unwrap_or_default()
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
    use std::sync::Mutex;

    static ENV_LOCK: Mutex<()> = Mutex::new(());

    #[test]
    fn test_load_config_api_key() {
        let _guard = ENV_LOCK.lock().unwrap();
        let cfg = load_config();
        assert!(!cfg.api_key.is_empty());
        assert!(!is_placeholder_api_key(&cfg.api_key));
    }

    #[test]
    fn test_fresh_install_generates_and_preserves_unique_key() {
        let _guard = ENV_LOCK.lock().unwrap();
        let tmp = std::env::temp_dir().join(format!("omega_cfg_test_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&tmp).unwrap();
        std::env::set_var("OMEGA_DATA_DIR", &tmp);

        let cfg1 = load_config();
        assert!(cfg1.api_key.starts_with("omega_"));
        assert_eq!(cfg1.api_key.len(), 70);
        assert!(!is_placeholder_api_key(&cfg1.api_key));

        // Second load must preserve the exact same key
        let cfg2 = load_config();
        assert_eq!(cfg1.api_key, cfg2.api_key);

        // Custom user key must never be overwritten
        let cfg_path = tmp.join("config.json");
        let mut parsed: serde_json::Value =
            serde_json::from_str(&std::fs::read_to_string(&cfg_path).unwrap()).unwrap();
        parsed["api_key"] = serde_json::Value::String("custom-user-key-999".to_string());
        std::fs::write(&cfg_path, serde_json::to_string_pretty(&parsed).unwrap()).unwrap();

        let cfg3 = load_config();
        assert_eq!(cfg3.api_key, "custom-user-key-999");

        // Legacy placeholder key should migrate cleanly while keeping other settings
        parsed["api_key"] = serde_json::Value::String(LEGACY_PLACEHOLDER_KEY.to_string());
        parsed["hotkey"] = serde_json::Value::String("Ctrl+Alt+Space".to_string());
        std::fs::write(&cfg_path, serde_json::to_string_pretty(&parsed).unwrap()).unwrap();

        let cfg4 = load_config();
        assert_ne!(cfg4.api_key, LEGACY_PLACEHOLDER_KEY);
        assert!(cfg4.api_key.starts_with("omega_"));
        assert_eq!(cfg4.hotkey, "Ctrl+Alt+Space");

        std::env::remove_var("OMEGA_DATA_DIR");
        let _ = std::fs::remove_dir_all(&tmp);
    }
}
