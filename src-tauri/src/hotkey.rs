//! Hotkey management and registration for Omega shell.
//!
//! Provides atomic registration with automatic rollback on conflict,
//! and parses hotkey shortcut strings.

use tauri::AppHandle;
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut};

#[derive(Debug, thiserror::Error)]
pub enum HotkeyError {
    #[error("Invalid hotkey string '{0}': format must be like 'Alt+Space' or 'Ctrl+Alt+Space'")]
    InvalidString(String),

    #[error("Failed to register shortcut '{0}': {1}")]
    RegistrationFailed(String, String),

    #[error("Failed to rollback to previous shortcut '{0}': {1}")]
    RollbackFailed(String, String),
}

/// Parse a hotkey string into a Tauri Shortcut.
pub fn parse_shortcut(hotkey_str: &str) -> Result<Shortcut, HotkeyError> {
    let clean = hotkey_str.trim();
    if clean.is_empty() {
        return Err(HotkeyError::InvalidString(hotkey_str.to_string()));
    }
    clean
        .parse::<Shortcut>()
        .map_err(|_| HotkeyError::InvalidString(hotkey_str.to_string()))
}

/// Register a new hotkey with rollback to the previous active shortcut if registration fails.
pub fn register_hotkey(
    app: &AppHandle,
    new_hotkey_str: &str,
    current_shortcut: &mut Option<Shortcut>,
) -> Result<Shortcut, HotkeyError> {
    let new_sc = parse_shortcut(new_hotkey_str)?;

    let global_shortcut = app.global_shortcut();

    // If already registered and same as current, nothing to do
    if let Some(ref current) = *current_shortcut {
        if current == &new_sc {
            return Ok(new_sc);
        }
    }

    // Try registering the new shortcut
    match global_shortcut.register(new_sc) {
        Ok(_) => {
            // Success: unregister old shortcut if present
            if let Some(ref old_sc) = *current_shortcut {
                let _ = global_shortcut.unregister(*old_sc);
            }
            *current_shortcut = Some(new_sc);
            Ok(new_sc)
        }
        Err(e) => {
            // Failed: ensure previous shortcut remains registered
            if let Some(ref old_sc) = *current_shortcut {
                if let Err(re_err) = global_shortcut.register(*old_sc) {
                    return Err(HotkeyError::RollbackFailed(
                        old_sc.to_string(),
                        re_err.to_string(),
                    ));
                }
            }
            Err(HotkeyError::RegistrationFailed(
                new_hotkey_str.to_string(),
                e.to_string(),
            ))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_valid_shortcut() {
        assert!(parse_shortcut("Alt+Space").is_ok());
        assert!(parse_shortcut("Ctrl+Alt+Space").is_ok());
        assert!(parse_shortcut("Ctrl+Shift+Space").is_ok());
    }

    #[test]
    fn test_parse_invalid_shortcut() {
        assert!(parse_shortcut("").is_err());
        assert!(parse_shortcut("   ").is_err());
        assert!(parse_shortcut("NotAKey").is_err());
        assert!(parse_shortcut("Ctrl+FakeKey").is_err());
    }
}
