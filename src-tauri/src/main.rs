#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

//! Omega desktop shell.
//!
//! Frameless, always-on-top spotlight window toggled by a global hotkey.
//! All intelligence lives in the local FastAPI backend; this shell only
//! handles windowing, the hotkey, the tray, and the webview UI.

use tauri::{
    AppHandle, LogicalPosition, LogicalSize, Manager, WebviewUrl, WebviewWindowBuilder,
    WindowEvent,
};
use tauri_plugin_global_shortcut::{
    Builder as ShortcutBuilder, GlobalShortcutExt, Shortcut, ShortcutState,
};

const HOTKEY: &str = "Alt+Space";

/// Read the backend API key from the repo's config.json so the webview
/// never bundles secrets.
#[tauri::command]
fn get_api_key() -> String {
    for p in ["../../config.json", "../config.json", "config.json"] {
        if let Ok(txt) = std::fs::read_to_string(p) {
            if let Ok(v) = serde_json::from_str::<serde_json::Value>(&txt) {
                if let Some(k) = v.get("api_key").and_then(|x| x.as_str()) {
                    return k.to_string();
                }
            }
        }
    }
    String::new()
}

/// Morph the overlay between compact capsule and expanded panel sizes.
#[tauri::command]
fn set_overlay_size(app: AppHandle, width: f64, height: f64) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.set_size(LogicalSize::new(width, height));
        let _ = win.center();
    }
}

/// Hide the overlay (called from the UI on Esc / after launch).
#[tauri::command]
fn hide_overlay(app: AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.hide();
    }
}

fn show_overlay(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.center();
        let _ = win.show();
        let _ = win.set_focus();
    }
}

fn toggle_overlay(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        if win.is_visible().unwrap_or(false) {
            if let Some(win) = app.get_webview_window("main") {
                let _ = win.hide();
            }
        } else {
            show_overlay(app);
        }
    }
}

fn create_overlay_window(app: &AppHandle) -> tauri::Result<()> {
    let win = WebviewWindowBuilder::new(
        app,
        "main",
        WebviewUrl::App("index.html".into()),
    )
    .title("Omega")
    .inner_size(680.0, 64.0)
    .center()
    .resizable(false)
    .decorations(false)
    .transparent(true)
    .always_on_top(true)
    .skip_taskbar(true)
    .shadow(false)
    .focused(true)
    .visible(true)
    .build()?;

    // Position centered horizontally, ~28% from the top of the screen
    if let Some(monitor) = win.current_monitor().ok().flatten() {
        let size = monitor.size();
        let scale = monitor.scale_factor();
        let w = 680.0f64;
        let h = 64.0f64;
        let x = (size.width as f64 / scale - w) / 2.0;
        let y = (size.height as f64 / scale) * 0.28;
        let _ = win.set_position(LogicalPosition::new(x, y));
        let _ = win.set_size(LogicalSize::new(w, h));
    }
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .invoke_handler(tauri::generate_handler![
            get_api_key,
            set_overlay_size,
            hide_overlay
        ])
        .plugin(
            ShortcutBuilder::new()
                .with_handler(|app, shortcut, event| {
                    if event.state() == ShortcutState::Pressed {
                        if shortcut == &"alt+space".parse::<Shortcut>().unwrap() {
                            toggle_overlay(app);
                        }
                    }
                })
                .build(),
        )
        .setup(move |app| {
            // Global hotkey: Alt+Space (configurable later in settings)
            let sc: Shortcut = HOTKEY.parse().expect("valid shortcut");
            app.global_shortcut().register(sc)?;

            // Tray icon behavior: left click toggles, menu has Quit
            if let Some(tray) = app.tray_by_id("omega-tray") {
                use tauri::menu::{Menu, MenuItem};
                let quit =
                    MenuItem::with_id(app, "quit", "Quit Omega", true, None::<&str>)?;
                let menu = Menu::with_items(app, &[&quit])?;
                let _ = tray.set_menu(Some(menu));
                let handle = app.handle().clone();
                tray.on_menu_event(move |_tray, event| {
                    if event.id() == "quit" {
                        handle.exit(0);
                    }
                });
                let handle = app.handle().clone();
                tray.on_tray_icon_event(move |_tray, event| {
                    use tauri::tray::TrayIconEvent;
                    if let TrayIconEvent::Click { button, .. } = event {
                        if button == tauri::tray::MouseButton::Left {
                            toggle_overlay(&handle);
                        }
                    }
                });
            }

            create_overlay_window(app.handle())?;
            Ok(())
        })
        .on_window_event(|window, event| {
            // Hide when the overlay loses focus (spotlight behavior)
            if let WindowEvent::Focused(false) = event {
                let _ = window.hide();
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Omega shell");
}
