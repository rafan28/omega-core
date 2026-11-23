#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

//! Omega desktop shell.
//!
//! Frameless, always-on-top spotlight window toggled by global hotkeys:
//! - Ctrl + Space: Quick Launcher (top-centre)
//! - Ctrl + Shift + Space: Web Search (top-centre)
//! - Double-Space inside overlay: Omega AI Mode (expands downwards)
//!
//! Fixed-size transparent window eliminates native IPC resize jank.
//! Always anchored 50px below the top of the active monitor.

mod config;
mod hotkey;
mod state_machine;
mod url_encoder;

use std::sync::Mutex;
use std::time::Instant;
use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, State, WebviewUrl,
    WebviewWindow, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_global_shortcut::{
    Builder as ShortcutBuilder, Shortcut, ShortcutState,
};
use tauri_plugin_shell::ShellExt;

use config::{load_config, persist_hotkey, AppConfig};
use hotkey::register_hotkey;
use state_machine::{
    KeyEvent, PressStateMachine, ShortcutTarget, ShellMode, StateAction,
};
use url_encoder::resolve_navigation_url;

pub struct ShellAppState {
    pub state_machine: Mutex<PressStateMachine>,
    pub config: Mutex<AppConfig>,
    pub launcher_shortcut: Mutex<Option<Shortcut>>,
    pub web_shortcut: Mutex<Option<Shortcut>>,
    pub last_show_time: Mutex<Instant>,
}

#[derive(serde::Serialize)]
pub struct HotkeyConfigDto {
    pub hotkey: String,
    pub hotkey_fallback: String,
    pub hotkey_web: String,
    pub hotkey_web_fallback: String,
}

/// Read the backend API key from the config so the webview never bundles secrets.
#[tauri::command]
fn get_api_key(state: State<'_, ShellAppState>) -> String {
    state.config.lock().unwrap().api_key.clone()
}

/// Get current hotkey configuration for UI hints.
#[tauri::command]
fn get_hotkey_config(state: State<'_, ShellAppState>) -> HotkeyConfigDto {
    let cfg = state.config.lock().unwrap();
    HotkeyConfigDto {
        hotkey: cfg.hotkey.clone(),
        hotkey_fallback: cfg.hotkey_fallback.clone(),
        hotkey_web: cfg.hotkey_web.clone(),
        hotkey_web_fallback: cfg.hotkey_web_fallback.clone(),
    }
}

/// Configure a new primary hotkey with validation and rollback.
#[tauri::command]
fn set_hotkey(
    app: AppHandle,
    state: State<'_, ShellAppState>,
    hotkey: String,
) -> Result<HotkeyConfigDto, String> {
    let clean = hotkey.trim();
    if clean.is_empty() {
        return Err("Hotkey cannot be empty".to_string());
    }

    let mut active = state.launcher_shortcut.lock().unwrap();
    let new_sc = register_hotkey(&app, clean, &mut *active)
        .map_err(|e| e.to_string())?;

    let _ = persist_hotkey(clean);

    let mut cfg = state.config.lock().unwrap();
    cfg.hotkey = clean.to_string();

    if let Some(tray) = app.tray_by_id("omega-tray") {
        let _ = tray.set_tooltip(Some(format!("Omega — {}", clean)));
    }

    println!("[HOTKEY] Registered new launcher hotkey: {}", new_sc);

    Ok(HotkeyConfigDto {
        hotkey: cfg.hotkey.clone(),
        hotkey_fallback: cfg.hotkey_fallback.clone(),
        hotkey_web: cfg.hotkey_web.clone(),
        hotkey_web_fallback: cfg.hotkey_web_fallback.clone(),
    })
}

/// Hide the overlay (called on Esc, blur, or when execution completes).
#[tauri::command]
fn hide_overlay(app: AppHandle, state: State<'_, ShellAppState>) {
    let t0 = Instant::now();
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.hide();
        let mut sm = state.state_machine.lock().unwrap();
        sm.set_hidden();
        let _ = app.emit("mode-changed", "hidden");
    }
    println!("[PERF] hide_overlay completed in {:?}µs", t0.elapsed().as_micros());
}

/// Set the shell mode from UI (e.g. double-space to AI mode, tab to launcher, etc.)
#[tauri::command]
fn set_shell_mode(app: AppHandle, state: State<'_, ShellAppState>, mode: String) {
    let mut sm = state.state_machine.lock().unwrap();
    let target_mode = match mode.as_str() {
        "ai" => ShellMode::Ai,
        "web" => ShellMode::WebSearch,
        _ => ShellMode::Launcher,
    };
    sm.set_mode(target_mode);
    let _ = app.emit("mode-changed", mode);
}

/// Execute a web search or direct URL navigation in the default browser.
#[tauri::command]
fn open_search_query(
    app: AppHandle,
    state: State<'_, ShellAppState>,
    query: String,
) -> Result<(), String> {
    let url = match resolve_navigation_url(&query) {
        Some(u) => u,
        None => return Err("Empty query".to_string()),
    };

    // Open via Tauri default-browser opener (safe, no shell invocation)
    #[allow(deprecated)]
    if let Err(e) = app.shell().open(&url, None) {
        eprintln!("[BROWSER] Failed to open browser URL: {}", e);
        return Err(format!("Could not open browser: {}", e));
    }

    // Hide window on successful search
    hide_overlay(app, state);
    Ok(())
}

/// Open a local file, folder, application, or system action directly on Windows.
#[tauri::command]
fn open_local_item(
    app: AppHandle,
    state: State<'_, ShellAppState>,
    id: String,
    title: String,
    item_type: String,
    path: String,
    target: String,
    command: String,
) -> Result<String, String> {
    println!(
        "[OMEGA LOCAL EXEC] id='{}' type='{}' title='{}' path='{}' target='{}' command='{}'",
        id, item_type, title, path, target, command
    );

    let clean_path = path.trim().trim_matches('"').trim_matches('\'').to_string();
    let clean_target = target.trim().trim_matches('"').trim_matches('\'').to_string();
    let clean_cmd = command.trim().trim_matches('"').trim_matches('\'').to_string();

    match item_type.as_str() {
        "file" => {
            let eff = if !clean_path.is_empty() && std::path::Path::new(&clean_path).exists() {
                clean_path
            } else if !clean_target.is_empty() && std::path::Path::new(&clean_target).exists() {
                clean_target
            } else if !clean_path.is_empty() {
                clean_path
            } else {
                clean_target
            };

            if eff.is_empty() {
                return Err(format!("No valid path specified for '{}'", title));
            }

            let pb = std::path::PathBuf::from(&eff);
            if !pb.exists() {
                return Err(format!("File does not exist: {}", eff));
            }
            if pb.is_dir() {
                #[cfg(windows)]
                {
                    std::process::Command::new("explorer.exe")
                        .arg(&eff)
                        .spawn()
                        .map_err(|e| format!("Failed to open folder: {}", e))?;
                }
                #[cfg(not(windows))]
                {
                    #[allow(deprecated)]
                    app.shell().open(&eff, None).map_err(|e| format!("Failed to open folder: {}", e))?;
                }
                hide_overlay(app, state);
                return Ok(format!("Opened folder: {}", title));
            }

            #[allow(deprecated)]
            app.shell().open(&eff, None).map_err(|e| format!("Failed to open file: {}", e))?;
            hide_overlay(app, state);
            Ok(format!("Opened {}", title))
        }

        "folder" => {
            let eff = if !clean_path.is_empty() {
                clean_path
            } else if !clean_target.is_empty() {
                clean_target
            } else {
                clean_cmd
            };

            if eff.is_empty() {
                return Err(format!("No folder path specified for '{}'", title));
            }

            let pb = std::path::PathBuf::from(&eff);
            if !pb.exists() {
                return Err(format!("Folder does not exist: {}", eff));
            }

            #[cfg(windows)]
            {
                std::process::Command::new("explorer.exe")
                    .arg(&eff)
                    .spawn()
                    .map_err(|e| format!("Failed to open Explorer: {}", e))?;
            }
            #[cfg(not(windows))]
            {
                #[allow(deprecated)]
                app.shell().open(&eff, None).map_err(|e| format!("Failed to open folder: {}", e))?;
            }

            hide_overlay(app, state);
            Ok(format!("Opened folder {}", title))
        }

        "app" => {
            if clean_target.starts_with("shell:") {
                #[allow(deprecated)]
                app.shell().open(&clean_target, None).map_err(|e| format!("Failed to launch UWP app: {}", e))?;
                hide_overlay(app, state);
                return Ok(format!("Launched {}", title));
            }

            let eff_app = if !clean_path.is_empty() && std::path::Path::new(&clean_path).exists() {
                clean_path
            } else if !clean_target.is_empty() && std::path::Path::new(&clean_target).exists() {
                clean_target.clone()
            } else {
                String::new()
            };

            if !eff_app.is_empty() {
                #[allow(deprecated)]
                app.shell().open(&eff_app, None).map_err(|e| format!("Failed to launch app: {}", e))?;
                hide_overlay(app, state);
                return Ok(format!("Launched {}", title));
            }

            let app_cmd = if !clean_cmd.is_empty() {
                clean_cmd
            } else {
                clean_target
            };

            if app_cmd.is_empty() {
                return Err(format!("No executable specified for '{}'", title));
            }

            #[cfg(windows)]
            {
                #[allow(deprecated)]
                let shell_res = app.shell().open(&app_cmd, None);
                if shell_res.is_err() {
                    std::process::Command::new(&app_cmd)
                        .spawn()
                        .map_err(|e| format!("Failed to launch '{}': {}", app_cmd, e))?;
                }
            }
            #[cfg(not(windows))]
            {
                std::process::Command::new(&app_cmd)
                    .spawn()
                    .map_err(|e| format!("Failed to launch '{}': {}", app_cmd, e))?;
            }

            hide_overlay(app, state);
            Ok(format!("Launched {}", title))
        }

        "action" => {
            if id == "cmd_lock" || clean_cmd.contains("LockWorkStation") {
                #[cfg(windows)]
                {
                    std::process::Command::new("rundll32.exe")
                        .args(&["user32.dll,LockWorkStation"])
                        .spawn()
                        .map_err(|e| format!("Failed to lock workstation: {}", e))?;
                }
                hide_overlay(app, state);
                return Ok("Workstation locked".to_string());
            }
            if clean_cmd == "shutdown" || id == "cmd_shutdown" {
                #[cfg(windows)]
                {
                    std::process::Command::new("shutdown")
                        .args(&["/s", "/t", "60"])
                        .spawn()
                        .map_err(|e| format!("Failed to schedule shutdown: {}", e))?;
                }
                hide_overlay(app, state);
                return Ok("Shutdown scheduled in 60s (run 'shutdown /a' to abort)".to_string());
            }
            if clean_cmd == "restart" || id == "cmd_restart" {
                #[cfg(windows)]
                {
                    std::process::Command::new("shutdown")
                        .args(&["/r", "/t", "60"])
                        .spawn()
                        .map_err(|e| format!("Failed to schedule restart: {}", e))?;
                }
                hide_overlay(app, state);
                return Ok("Restart scheduled in 60s".to_string());
            }
            if clean_cmd == "sleep" || id == "cmd_sleep" {
                #[cfg(windows)]
                {
                    std::process::Command::new("rundll32.exe")
                        .args(&["powrprof.dll,SetSuspendState", "0,1,0"])
                        .spawn()
                        .map_err(|e| format!("Failed to suspend workstation: {}", e))?;
                }
                hide_overlay(app, state);
                return Ok("Workstation suspended".to_string());
            }
            hide_overlay(app, state);
            Ok(format!("Executed command: {}", title))
        }

        "settings" => {
            let s_target = if !clean_cmd.is_empty() {
                &clean_cmd
            } else {
                "ms-settings:"
            };
            #[allow(deprecated)]
            app.shell().open(s_target, None).map_err(|e| format!("Failed to open settings: {}", e))?;
            hide_overlay(app, state);
            Ok(format!("Opened {}", title))
        }

        _ => {
            let eff = if !clean_path.is_empty() {
                clean_path
            } else if !clean_target.is_empty() {
                clean_target
            } else {
                clean_cmd
            };
            if !eff.is_empty() {
                #[allow(deprecated)]
                app.shell().open(&eff, None).map_err(|e| format!("Failed to open: {}", e))?;
                hide_overlay(app, state);
                Ok(format!("Opened {}", title))
            } else {
                Err(format!("Unsupported or empty item: {}", title))
            }
        }
    }
}

/// Signal from frontend that it has mounted and rendered.
#[tauri::command]
fn app_ready() {
    println!("[BOOT] Frontend reported ready");
}

/// Position the fixed-size spotlight window on the monitor containing the mouse cursor
/// or active focus, anchored strictly at TOP-CENTRE (50px below the top edge).
fn position_window_on_active_monitor(win: &WebviewWindow) {
    let w = 680.0f64;
    let h = 580.0f64;

    // Detect target monitor by mouse cursor or fallback to current / primary
    let target_monitor = if let Ok(cursor_pos) = win.cursor_position() {
        if let Ok(monitors) = win.available_monitors() {
            monitors.into_iter().find(|m| {
                let pos = m.position();
                let size = m.size();
                let px = pos.x as f64;
                let py = pos.y as f64;
                let pw = size.width as f64;
                let ph = size.height as f64;
                cursor_pos.x >= px
                    && cursor_pos.x < (px + pw)
                    && cursor_pos.y >= py
                    && cursor_pos.y < (py + ph)
            })
        } else {
            None
        }
    } else {
        None
    }
    .or_else(|| win.current_monitor().ok().flatten())
    .or_else(|| win.primary_monitor().ok().flatten());

    if let Some(monitor) = target_monitor {
        let mon_pos = monitor.position();
        let mon_size = monitor.size();
        let scale = monitor.scale_factor();

        let mon_w = mon_size.width as f64 / scale;
        let mon_x = mon_pos.x as f64 / scale;
        let mon_y = mon_pos.y as f64 / scale;

        // Horizontally centered
        let x = mon_x + (mon_w - w) / 2.0;
        // Near top edge of screen: 50 logical pixels below top edge (40-60px range)
        let y = mon_y + 50.0;

        let _ = win.set_position(LogicalPosition::new(x, y));
        let _ = win.set_size(LogicalSize::new(w, h));
    }
}

fn create_overlay_window(app: &AppHandle) -> tauri::Result<()> {
    // Window is created once at startup with fixed max size (680x580),
    // transparent and HIDDEN initially so there is zero startup flicker.
    // Anchored at top-centre of active monitor (NO .center()).
    let win = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
        .title("Omega")
        .inner_size(680.0, 580.0)
        .resizable(false)
        .decorations(false)
        .transparent(true)
        .always_on_top(true)
        .skip_taskbar(true)
        .shadow(false)
        .focused(false)
        .visible(false)
        .build()?;

    position_window_on_active_monitor(&win);
    Ok(())
}

fn ensure_backend_running() {
    use std::net::TcpStream;
    use std::time::Duration;

    if TcpStream::connect_timeout(
        &"127.0.0.1:8000".parse().unwrap(),
        Duration::from_millis(250),
    ).is_ok() {
        println!("[BACKEND] 127.0.0.1:8000 is active and responding.");
        return;
    }

    println!("[BACKEND] Localhost:8000 is offline. Auto-spawning Python backend...");
    let cur = std::env::current_dir().unwrap_or_default();
    let exe = std::env::current_exe().unwrap_or_default();
    let candidates = [
        cur.clone(),
        exe.parent().unwrap_or(&cur).to_path_buf(),
        exe.parent().and_then(|p| p.parent()).unwrap_or(&cur).to_path_buf(),
        exe.parent().and_then(|p| p.parent()).and_then(|p| p.parent()).unwrap_or(&cur).to_path_buf(),
        exe.parent().and_then(|p| p.parent()).and_then(|p| p.parent()).and_then(|p| p.parent()).unwrap_or(&cur).to_path_buf(),
        std::path::PathBuf::from(r"./"),
    ];

    for root in &candidates {
        let run_api = root.join("run_api.py");
        if run_api.exists() {
            let py_venv = root.join("venv").join("Scripts").join("python.exe");
            let py_bin = if py_venv.exists() { py_venv } else { std::path::PathBuf::from("python") };

            let mut cmd = std::process::Command::new(py_bin);
            cmd.arg(&run_api);
            cmd.current_dir(root);

            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                const CREATE_NO_WINDOW: u32 = 0x08000000;
                cmd.creation_flags(CREATE_NO_WINDOW);
            }

            match cmd.spawn() {
                Ok(child) => {
                    println!("[BACKEND] Spawned Python backend (pid: {}) from {}", child.id(), root.display());
                }
                Err(e) => {
                    eprintln!("[BACKEND] Failed to spawn Python backend: {}", e);
                }
            }
            break;
        }
    }
}

fn kill_orphan_instances() {
    #[cfg(windows)]
    {
        use std::process::Command;
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        let my_pid = std::process::id();
        let _ = Command::new("taskkill")
            .args(&["/F", "/FI", "IMAGENAME eq omega.exe", "/FI", &format!("PID ne {}", my_pid)])
            .creation_flags(CREATE_NO_WINDOW)
            .output();
        std::thread::sleep(std::time::Duration::from_millis(150));
    }
}

fn main() {
    #[cfg(windows)]
    std::env::set_var("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--remote-debugging-port=9225");

    kill_orphan_instances();
    let cfg = load_config();

    let app_state = ShellAppState {
        state_machine: Mutex::new(PressStateMachine::new()),
        config: Mutex::new(cfg.clone()),
        launcher_shortcut: Mutex::new(None),
        web_shortcut: Mutex::new(None),
        last_show_time: Mutex::new(Instant::now()),
    };

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(app_state)
        .invoke_handler(tauri::generate_handler![
            get_api_key,
            get_hotkey_config,
            set_hotkey,
            hide_overlay,
            set_shell_mode,
            open_search_query,
            open_local_item,
            app_ready
        ])
        .plugin(
            ShortcutBuilder::new()
                .with_handler(|app, shortcut, event| {
                    let state = app.state::<ShellAppState>();

                    // Determine which shortcut was triggered
                    let target = {
                        let l_sc = state.launcher_shortcut.lock().unwrap();
                        let w_sc = state.web_shortcut.lock().unwrap();

                        if l_sc.as_ref() == Some(shortcut) {
                            Some(ShortcutTarget::Launcher)
                        } else if w_sc.as_ref() == Some(shortcut) {
                            Some(ShortcutTarget::WebSearch)
                        } else {
                            None
                        }
                    };

                    let target = match target {
                        Some(t) => t,
                        None => return,
                    };

                    let key_event = match event.state() {
                        ShortcutState::Pressed => KeyEvent::Pressed(target),
                        ShortcutState::Released => KeyEvent::Released(target),
                    };

                    let prev_mode = {
                        let sm = state.state_machine.lock().unwrap();
                        sm.state
                    };

                    let action = {
                        let mut sm = state.state_machine.lock().unwrap();
                        sm.handle_key_event(key_event)
                    };

                    println!(
                        "[OMEGA HOTKEY] Shortcut: {} | Event: {:?} | Target: {:?} | Previous: {:?} | Action: {:?}",
                        shortcut, event.state(), target, prev_mode, action
                    );

                    match action {
                        StateAction::ShowLauncher => {
                            let t0 = Instant::now();
                            if let Some(win) = app.get_webview_window("main") {
                                *state.last_show_time.lock().unwrap() = Instant::now();
                                position_window_on_active_monitor(&win);
                                let _ = win.show();
                                let _ = win.set_focus();
                                let _ = app.emit("mode-changed", "launcher");
                                println!("[PERF] hotkey -> Quick Launcher visible at top-centre in {:?}ms", t0.elapsed().as_millis());
                            }
                        }
                        StateAction::ShowWebSearch => {
                            let t0 = Instant::now();
                            if let Some(win) = app.get_webview_window("main") {
                                *state.last_show_time.lock().unwrap() = Instant::now();
                                position_window_on_active_monitor(&win);
                                let _ = win.show();
                                let _ = win.set_focus();
                                let _ = app.emit("mode-changed", "web");
                                println!("[PERF] hotkey -> Web Search visible at top-centre in {:?}ms", t0.elapsed().as_millis());
                            }
                        }
                        StateAction::ShowAi => {
                            let t0 = Instant::now();
                            if let Some(win) = app.get_webview_window("main") {
                                *state.last_show_time.lock().unwrap() = Instant::now();
                                position_window_on_active_monitor(&win);
                                let _ = win.show();
                                let _ = win.set_focus();
                                let _ = app.emit("mode-changed", "ai");
                                println!("[PERF] AI mode visible at top-centre in {:?}ms", t0.elapsed().as_millis());
                            }
                        }
                        StateAction::HideWindow => {
                            let t0 = Instant::now();
                            if let Some(win) = app.get_webview_window("main") {
                                let _ = win.hide();
                                let _ = app.emit("mode-changed", "hidden");
                                println!("[PERF] hotkey toggle -> Window hidden in {:?}µs", t0.elapsed().as_micros());
                            }
                        }
                        StateAction::None => {}
                    }
                })
                .build(),
        )
        .setup(move |app| {
            let handle = app.handle();
            let state = handle.state::<ShellAppState>();
            let cfg = state.config.lock().unwrap().clone();

            ensure_backend_running();

            create_overlay_window(handle)?;

            // 1. Register Launcher shortcut (Ctrl+Space) with fallback (Ctrl+Alt+Space)
            {
                let mut l_sc = state.launcher_shortcut.lock().unwrap();
                match register_hotkey(handle, &cfg.hotkey, &mut *l_sc) {
                    Ok(sc) => {
                        println!("[HOTKEY] Registered launcher hotkey: {}", sc);
                    }
                    Err(e) => {
                        eprintln!(
                            "[HOTKEY] Launcher hotkey '{}' failed: {}. Trying fallback '{}'...",
                            cfg.hotkey, e, cfg.hotkey_fallback
                        );
                        match register_hotkey(handle, &cfg.hotkey_fallback, &mut *l_sc) {
                            Ok(fb_sc) => {
                                println!("[HOTKEY] Registered fallback launcher hotkey: {}", fb_sc);
                            }
                            Err(fb_err) => {
                                eprintln!(
                                    "[HOTKEY] Fallback launcher hotkey '{}' also failed: {}.",
                                    cfg.hotkey_fallback, fb_err
                                );
                            }
                        }
                    }
                }
            }

            // 2. Register Web Search shortcut (Ctrl+Shift+Space) with fallback
            {
                let mut w_sc = state.web_shortcut.lock().unwrap();
                match register_hotkey(handle, &cfg.hotkey_web, &mut *w_sc) {
                    Ok(sc) => {
                        println!("[HOTKEY] Registered web search hotkey: {}", sc);
                    }
                    Err(e) => {
                        eprintln!(
                            "[HOTKEY] Web hotkey '{}' failed: {}. Trying fallback '{}'...",
                            cfg.hotkey_web, e, cfg.hotkey_web_fallback
                        );
                        match register_hotkey(handle, &cfg.hotkey_web_fallback, &mut *w_sc) {
                            Ok(fb_sc) => {
                                println!("[HOTKEY] Registered fallback web hotkey: {}", fb_sc);
                            }
                            Err(fb_err) => {
                                eprintln!(
                                    "[HOTKEY] Fallback web hotkey '{}' also failed: {}.",
                                    cfg.hotkey_web_fallback, fb_err
                                );
                            }
                        }
                    }
                }
            }

            // Configure tray menu & tooltip
            if let Some(tray) = app.tray_by_id("omega-tray") {
                use tauri::menu::{Menu, MenuItem};
                let quit = MenuItem::with_id(app, "quit", "Quit Omega", true, None::<&str>)?;
                let menu = Menu::with_items(app, &[&quit])?;
                let _ = tray.set_menu(Some(menu));
                let _ = tray.set_tooltip(Some(format!(
                    "Omega — {} (Launcher) | {} (Web)",
                    cfg.hotkey, cfg.hotkey_web
                )));

                let h1 = handle.clone();
                tray.on_menu_event(move |_tray, event| {
                    if event.id() == "quit" {
                        h1.exit(0);
                    }
                });

                let h2 = handle.clone();
                tray.on_tray_icon_event(move |_tray, event| {
                    use tauri::tray::TrayIconEvent;
                    if let TrayIconEvent::Click { button, .. } = event {
                        if button == tauri::tray::MouseButton::Left {
                            let state = h2.state::<ShellAppState>();
                            let is_visible = state.state_machine.lock().unwrap().is_visible();
                            if is_visible {
                                hide_overlay(h2.clone(), state);
                            } else {
                                if let Some(win) = h2.get_webview_window("main") {
                                    *state.last_show_time.lock().unwrap() = Instant::now();
                                    state.state_machine.lock().unwrap().set_mode(ShellMode::Launcher);
                                    position_window_on_active_monitor(&win);
                                    let _ = win.show();
                                    let _ = win.set_focus();
                                    let _ = h2.emit("mode-changed", "launcher");
                                }
                            }
                        }
                    }
                });
            }

            Ok(())
        })
        .on_window_event(|window, event| {
            // Focus handling: ignore spurious blur events within 150ms of show
            if let WindowEvent::Focused(false) = event {
                let app = window.app_handle();
                let state = app.state::<ShellAppState>();
                let elapsed = state.last_show_time.lock().unwrap().elapsed();
                if elapsed.as_millis() > 150 {
                    let mut sm = state.state_machine.lock().unwrap();
                    sm.set_hidden();
                    let _ = window.hide();
                    let _ = window.emit("mode-changed", "hidden");
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Omega shell");
}
