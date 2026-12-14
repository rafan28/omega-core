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

use config::{load_config, persist_autostart, persist_hotkey, AppConfig};
use hotkey::register_hotkey;
use state_machine::{
    KeyEvent, PressStateMachine, ShortcutTarget, ShellMode, StateAction,
};
use url_encoder::resolve_navigation_url;

const OVERLAY_WIDTH: f64 = 676.0;
const OVERLAY_IDLE_HEIGHT: f64 = 124.0;
const OVERLAY_AI_HEIGHT: f64 = 600.0;

pub struct ShellAppState {
    pub state_machine: Mutex<PressStateMachine>,
    pub config: Mutex<AppConfig>,
    pub launcher_shortcut: Mutex<Option<Shortcut>>,
    pub web_shortcut: Mutex<Option<Shortcut>>,
    pub last_show_time: Mutex<Instant>,
    pub backend_child: Mutex<Option<std::process::Child>>,
    pub backend_job_handle: Mutex<Option<isize>>,
    pub backend_error: Mutex<Option<String>>,
    pub initial_shown: Mutex<bool>,
    pub modal_dialog_open: Mutex<bool>,
    pub autostart_menu_item: Mutex<Option<tauri::menu::CheckMenuItem<tauri::Wry>>>,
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
    *state.modal_dialog_open.lock().unwrap() = false;
    if let Some(win) = app.get_webview_window("main") {
        native_hide_window(&win);
        let _ = win.set_size(LogicalSize::new(OVERLAY_WIDTH, OVERLAY_IDLE_HEIGHT));
        let mut sm = state.state_machine.lock().unwrap();
        sm.set_hidden();
        let _ = app.emit("mode-changed", "hidden");
    }
    println!("[PERF] hide_overlay completed in {:?}µs", t0.elapsed().as_micros());
}

/// Guard overlay focus-loss hiding while a native modal confirmation dialog is displayed.
#[tauri::command]
fn set_modal_dialog_open(app: AppHandle, state: State<'_, ShellAppState>, open: bool) {
    *state.modal_dialog_open.lock().unwrap() = open;
    if !open {
        *state.last_show_time.lock().unwrap() = Instant::now();
        let is_visible = state.state_machine.lock().unwrap().is_visible();
        if is_visible {
            if let Some(win) = app.get_webview_window("main") {
                native_show_and_focus(&win, false);
            }
        }
    }
}

/// Uncloak the overlay window once WebView2 has committed its first visible painted frame.
#[tauri::command]
fn reveal_overlay(app: AppHandle, state: State<'_, ShellAppState>) {
    if state.state_machine.lock().unwrap().is_visible() {
        if let Some(win) = app.get_webview_window("main") {
            set_window_cloaked(&win, false);
        }
    }
}

/// Dynamically resize the overlay window height as content expands or contracts
#[tauri::command]
fn set_overlay_height(app: AppHandle, height: f64) {
    if let Some(win) = app.get_webview_window("main") {
        let clamped_h = height.max(OVERLAY_IDLE_HEIGHT).min(680.0);
        if let (Ok(phys), Ok(scale)) = (win.inner_size(), win.scale_factor()) {
            let cur_w = phys.width as f64 / scale;
            let cur_h = phys.height as f64 / scale;
            if (cur_w - OVERLAY_WIDTH).abs() < 1.5 && (cur_h - clamped_h).abs() < 1.5 {
                return;
            }
        }
        let _ = win.set_size(LogicalSize::new(OVERLAY_WIDTH, clamped_h));
    }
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

/// Helper to open a file or document directly on Windows via native ShellExecuteW
/// without spawning powershell.exe or choking on spaces and special characters.
#[cfg(windows)]
fn native_open_path(target: &str) -> Result<(), String> {
    use std::os::windows::ffi::OsStrExt;
    use std::ffi::OsStr;

    let wide_target: Vec<u16> = OsStr::new(target)
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();

    let wide_op: Vec<u16> = OsStr::new("open")
        .encode_wide()
        .chain(std::iter::once(0))
        .collect();

    extern "system" {
        fn ShellExecuteW(
            hwnd: isize,
            lpOperation: *const u16,
            lpFile: *const u16,
            lpParameters: *const u16,
            lpDirectory: *const u16,
            nShowCmd: i32,
        ) -> isize;
    }

    let res = unsafe {
        ShellExecuteW(
            0,
            wide_op.as_ptr(),
            wide_target.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            1, // SW_SHOWNORMAL
        )
    };

    if res > 32 {
        Ok(())
    } else {
        let err_desc = match res {
            2 => "File not found",
            3 => "Path not found",
            5 => "Access denied",
            8 => "Out of memory",
            31 => "No associated application found for this file type",
            _ => "ShellExecute failed",
        };
        // Fallback to explorer.exe if ShellExecuteW returns error code
        let exp_res = std::process::Command::new("explorer.exe")
            .arg(target)
            .spawn();
        if exp_res.is_ok() {
            return Ok(());
        }
        Err(format!("{} (code {})", err_desc, res))
    }
}

#[cfg(not(windows))]
fn native_open_path(target: &str) -> Result<(), String> {
    open::that(target).map_err(|e| e.to_string())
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

    let clean_path = path.trim().trim_matches('"').trim_matches('\'').replace('/', "\\");
    let clean_target = target.trim().trim_matches('"').trim_matches('\'').replace('/', "\\");
    let clean_cmd = command.trim().trim_matches('"').trim_matches('\'').to_string();

    match item_type.as_str() {
        "file" => {
            // Determine effective file path:
            // If target is valid and exists on disk (e.g. resolved from shortcut), prefer target.
            // Otherwise use path if it exists on disk.
            let eff = if !clean_target.is_empty() && std::path::Path::new(&clean_target).exists() {
                clean_target
            } else if !clean_path.is_empty() && std::path::Path::new(&clean_path).exists() {
                clean_path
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
                    native_open_path(&eff).map_err(|e| format!("Failed to open folder: {}", e))?;
                }
                hide_overlay(app, state);
                return Ok(format!("Opened folder: {}", title));
            }

            // Open document / file via native Windows ShellExecuteW
            if let Err(e) = native_open_path(&eff) {
                // Secondary fallback via app.shell().open
                #[allow(deprecated)]
                app.shell().open(&eff, None).map_err(|shell_err| {
                    format!("Failed to open file: {} ({})", e, shell_err)
                })?;
            }

            hide_overlay(app, state);
            Ok(format!("Opened {}", title))
        }

        "folder" => {
            let eff = if !clean_path.is_empty() {
                clean_path
            } else if !clean_target.is_empty() {
                clean_target
            } else {
                clean_cmd.replace('/', "\\")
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
                native_open_path(&eff).map_err(|e| format!("Failed to open folder: {}", e))?;
            }

            hide_overlay(app, state);
            Ok(format!("Opened folder {}", title))
        }

        "history" => {
            // Search history entries should not be launched as executable files
            hide_overlay(app, state);
            Ok(format!("Query: {}", title))
        }

        "workspace" => {
            // Workspace operations are executed via Python backend
            hide_overlay(app, state);
            Ok(format!("Workspace item: {}", title))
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
fn app_ready(app: AppHandle, state: State<'_, ShellAppState>) {
    println!("[BOOT] Frontend reported ready");
    let mut shown = state.initial_shown.lock().unwrap();
    if !*shown {
        *shown = true;
        drop(shown);
        // Show the floating search pill when launched from Start Menu / Desktop
        // unless started explicitly with --hidden.
        let start_hidden = std::env::args().any(|a| a == "--hidden" || a == "--minimized");
        if !start_hidden {
            state.state_machine.lock().unwrap().set_mode(ShellMode::Launcher);
            show_overlay_window(&app, &state, "launcher", OVERLAY_IDLE_HEIGHT);
        }
    }
}

/// Return any backend startup or port-conflict error message for the frontend UI.
#[tauri::command]
fn get_backend_status(state: State<'_, ShellAppState>) -> Option<String> {
    state.backend_error.lock().unwrap().clone()
}

/// Global mouse cursor helper on Windows to accurately detect active monitor
#[cfg(windows)]
fn get_cursor_screen_pos() -> Option<(i32, i32)> {
    use std::mem::MaybeUninit;
    #[repr(C)]
    struct POINT {
        x: i32,
        y: i32,
    }
    extern "system" {
        fn GetCursorPos(lpPoint: *mut POINT) -> i32;
    }
    let mut pt = MaybeUninit::<POINT>::uninit();
    if unsafe { GetCursorPos(pt.as_mut_ptr()) } != 0 {
        let pt = unsafe { pt.assume_init() };
        Some((pt.x, pt.y))
    } else {
        None
    }
}

#[cfg(not(windows))]
fn get_cursor_screen_pos() -> Option<(i32, i32)> {
    None
}

/// Position the launcher overlay window on the active monitor containing the mouse cursor
/// or active focus, anchored strictly at TOP-CENTRE (60px below the top edge).
fn position_window_on_active_monitor(win: &WebviewWindow, w: f64, h: f64) {
    let global_cursor = get_cursor_screen_pos();

    // Detect target monitor by global mouse cursor or fallback to current / primary
    let target_monitor = if let Some((cx, cy)) = global_cursor {
        if let Ok(monitors) = win.available_monitors() {
            monitors.into_iter().find(|m| {
                let pos = m.position();
                let size = m.size();
                cx >= pos.x
                    && cx < (pos.x + size.width as i32)
                    && cy >= pos.y
                    && cy < (pos.y + size.height as i32)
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

        // Horizontally centered on the active monitor
        let x = mon_x + (mon_w - w) / 2.0;
        // Near top edge of screen: 48 logical pixels + 12px inner stage padding = 60px top pill edge
        let y = mon_y + 48.0;

        let _ = win.set_position(LogicalPosition::new(x, y));
        let _ = win.set_size(LogicalSize::new(w, h));
    }
}

#[cfg(windows)]
fn apply_native_transparency_flags(win: &WebviewWindow, full_dwm_init: bool) {
    if let Ok(hwnd_val) = win.hwnd() {
        let hwnd = hwnd_val.0 as isize;
        unsafe {
            #[repr(C)]
            struct MARGINS {
                cx_left_width: i32,
                cx_right_width: i32,
                cy_top_height: i32,
                cy_bottom_height: i32,
            }
            extern "system" {
                fn DwmSetWindowAttribute(
                    hwnd: isize,
                    dw_attribute: u32,
                    pv_attribute: *const std::ffi::c_void,
                    cb_attribute: u32,
                ) -> i32;
                fn DwmExtendFrameIntoClientArea(hwnd: isize, p_mar_inset: *const MARGINS) -> i32;
                fn GetWindowLongW(hwnd: isize, n_index: i32) -> i32;
                fn SetWindowLongW(hwnd: isize, n_index: i32, dw_new_long: i32) -> i32;
                fn SetWindowPos(
                    hwnd: isize,
                    hwnd_insert_after: isize,
                    x: i32,
                    y: i32,
                    cx: i32,
                    cy: i32,
                    u_flags: u32,
                ) -> i32;
                fn RedrawWindow(
                    hwnd: isize,
                    lprc_update: isize,
                    hrgn_update: isize,
                    flags: u32,
                ) -> i32;
                fn SetClassLongPtrW(hwnd: isize, n_index: i32, dw_new_long: isize) -> isize;
            }

            const GWL_STYLE: i32 = -16;
            const GWL_EXSTYLE: i32 = -20;
            const GCLP_HBRBACKGROUND: i32 = -10;
            const WS_CAPTION: i32 = 0x00C00000;
            const WS_BORDER: i32 = 0x00800000;
            const WS_DLGFRAME: i32 = 0x00400000;
            const WS_THICKFRAME: i32 = 0x00040000;
            const WS_MINIMIZEBOX: i32 = 0x00020000;
            const WS_MAXIMIZEBOX: i32 = 0x00010000;
            const WS_SYSMENU: i32 = 0x00080000;
            const WS_POPUP: i32 = 0x80000000u32 as i32;
            const WS_EX_WINDOWEDGE: i32 = 0x00000100;
            const WS_EX_CLIENTEDGE: i32 = 0x00000200;
            const WS_EX_DLGMODALFRAME: i32 = 0x00000001;
            const WS_EX_STATICEDGE: i32 = 0x00020000;
            const WS_EX_TOOLWINDOW: i32 = 0x00000080;
            const WS_EX_APPWINDOW: i32 = 0x00040000;

            const DWMWA_NCRENDERING_POLICY: u32 = 2;
            const DWMNCRP_DISABLED: u32 = 1;
            const DWMWA_TRANSITIONS_FORCEDISABLED: u32 = 3;
            const DWMWA_WINDOW_CORNER_PREFERENCE: u32 = 33;
            const DWMWA_BORDER_COLOR: u32 = 34;
            const DWMWA_CAPTION_COLOR: u32 = 35;
            const DWMWCP_DONOTROUND: u32 = 1;
            const DWMWA_COLOR_NONE: u32 = 0xFFFFFFFE;

            const SWP_NOSIZE: u32 = 0x0001;
            const SWP_NOMOVE: u32 = 0x0002;
            const SWP_NOZORDER: u32 = 0x0004;
            const SWP_NOACTIVATE: u32 = 0x0010;
            const SWP_FRAMECHANGED: u32 = 0x0020;

            const RDW_INVALIDATE: u32 = 0x0001;
            const RDW_ERASE: u32 = 0x0004;
            const RDW_ALLCHILDREN: u32 = 0x0080;
            const RDW_FRAME: u32 = 0x0400;

            let style = GetWindowLongW(hwnd, GWL_STYLE);
            let new_style = (style
                & !(WS_CAPTION | WS_BORDER | WS_DLGFRAME | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU))
                | WS_POPUP;
            if new_style != style {
                SetWindowLongW(hwnd, GWL_STYLE, new_style);
            }

            let ex_style = GetWindowLongW(hwnd, GWL_EXSTYLE);
            let new_ex_style = (ex_style
                & !(WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_DLGMODALFRAME | WS_EX_STATICEDGE | WS_EX_APPWINDOW))
                | WS_EX_TOOLWINDOW;
            if new_ex_style != ex_style {
                SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex_style);
            }

            if full_dwm_init {
                let _ = SetClassLongPtrW(hwnd, GCLP_HBRBACKGROUND, 0);
                let nc_policy: u32 = DWMNCRP_DISABLED;
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_NCRENDERING_POLICY,
                    &nc_policy as *const u32 as *const std::ffi::c_void,
                    std::mem::size_of::<u32>() as u32,
                );
                let no_transitions: u32 = 1;
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_TRANSITIONS_FORCEDISABLED,
                    &no_transitions as *const u32 as *const std::ffi::c_void,
                    std::mem::size_of::<u32>() as u32,
                );
                let corner_pref: u32 = DWMWCP_DONOTROUND;
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_WINDOW_CORNER_PREFERENCE,
                    &corner_pref as *const u32 as *const std::ffi::c_void,
                    std::mem::size_of::<u32>() as u32,
                );
                let no_color: u32 = DWMWA_COLOR_NONE;
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_BORDER_COLOR,
                    &no_color as *const u32 as *const std::ffi::c_void,
                    std::mem::size_of::<u32>() as u32,
                );
                let _ = DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_CAPTION_COLOR,
                    &no_color as *const u32 as *const std::ffi::c_void,
                    std::mem::size_of::<u32>() as u32,
                );
                let margins = MARGINS {
                    cx_left_width: -1,
                    cx_right_width: -1,
                    cy_top_height: -1,
                    cy_bottom_height: -1,
                };
                let _ = DwmExtendFrameIntoClientArea(hwnd, &margins);
            }

            let _ = SetWindowPos(
                hwnd,
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            );
            if full_dwm_init {
                let _ = RedrawWindow(
                    hwnd,
                    0,
                    0,
                    RDW_INVALIDATE | RDW_ERASE | RDW_FRAME | RDW_ALLCHILDREN,
                );
            }
        }
    }
}

#[cfg(not(windows))]
fn apply_native_transparency_flags(_win: &WebviewWindow, _full_dwm_init: bool) {}

#[cfg(windows)]
fn set_window_cloaked(win: &WebviewWindow, cloaked: bool) {
    if let Ok(hwnd_val) = win.hwnd() {
        let hwnd = hwnd_val.0 as isize;
        unsafe {
            extern "system" {
                fn DwmSetWindowAttribute(
                    hwnd: isize,
                    dw_attribute: u32,
                    pv_attribute: *const std::ffi::c_void,
                    cb_attribute: u32,
                ) -> i32;
            }
            const DWMWA_CLOAK: u32 = 13;
            let val: u32 = if cloaked { 1 } else { 0 };
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_CLOAK,
                &val as *const u32 as *const std::ffi::c_void,
                std::mem::size_of::<u32>() as u32,
            );
        }
    }
}

#[cfg(not(windows))]
fn set_window_cloaked(_win: &WebviewWindow, _cloaked: bool) {}

/// Show and focus the overlay directly via Win32 APIs so tao's `WindowState::set_visible`
/// never executes `to_window_styles()` and resets `GWL_STYLE` back to `WS_CAPTION`.
/// When `cloak_until_paint` is true, keeps the window cloaked at DWM level until WebView2
/// commits a real compositor frame (via `reveal_overlay`), preventing any pre-paint flash.
#[cfg(windows)]
fn native_show_and_focus(win: &WebviewWindow, cloak_until_paint: bool) {
    apply_native_transparency_flags(win, true);
    if cloak_until_paint {
        set_window_cloaked(win, true);
    }
    if let Ok(hwnd_val) = win.hwnd() {
        let hwnd = hwnd_val.0 as isize;
        unsafe {
            extern "system" {
                fn ShowWindow(hwnd: isize, n_cmd_show: i32) -> i32;
                fn SetForegroundWindow(hwnd: isize) -> i32;
                fn BringWindowToTop(hwnd: isize) -> i32;
                fn SetFocus(hwnd: isize) -> isize;
                fn GetForegroundWindow() -> isize;
                fn GetWindowThreadProcessId(hwnd: isize, lpdw_process_id: *mut u32) -> u32;
                fn GetCurrentThreadId() -> u32;
                fn AttachThreadInput(id_attach: u32, id_attach_to: u32, f_attach: i32) -> i32;
                fn SetWindowPos(
                    hwnd: isize,
                    hwnd_insert_after: isize,
                    x: i32,
                    y: i32,
                    cx: i32,
                    cy: i32,
                    u_flags: u32,
                ) -> i32;
            }
            const SW_SHOW: i32 = 5;
            const HWND_TOPMOST: isize = -1;
            const SWP_NOSIZE: u32 = 0x0001;
            const SWP_NOMOVE: u32 = 0x0002;

            ShowWindow(hwnd, SW_SHOW);
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE);

            let fg_hwnd = GetForegroundWindow();
            let fg_thread = if fg_hwnd != 0 {
                GetWindowThreadProcessId(fg_hwnd, std::ptr::null_mut())
            } else {
                0
            };
            let cur_thread = GetCurrentThreadId();
            let attached = fg_thread != 0
                && fg_thread != cur_thread
                && AttachThreadInput(fg_thread, cur_thread, 1) != 0;
            BringWindowToTop(hwnd);
            SetForegroundWindow(hwnd);
            SetFocus(hwnd);
            if attached {
                AttachThreadInput(fg_thread, cur_thread, 0);
            }
        }
    }
    apply_native_transparency_flags(win, true);
}

#[cfg(not(windows))]
fn native_show_and_focus(win: &WebviewWindow, _cloak_until_paint: bool) {
    let _ = win.show();
    let _ = win.set_focus();
}

/// Hide the overlay directly via Win32 `ShowWindow(SW_HIDE)` so tao never mutates `GWL_STYLE`.
#[cfg(windows)]
fn native_hide_window(win: &WebviewWindow) {
    if let Ok(hwnd_val) = win.hwnd() {
        let hwnd = hwnd_val.0 as isize;
        unsafe {
            extern "system" {
                fn ShowWindow(hwnd: isize, n_cmd_show: i32) -> i32;
            }
            const SW_HIDE: i32 = 0;
            ShowWindow(hwnd, SW_HIDE);
        }
    }
    set_window_cloaked(win, false);
}

#[cfg(not(windows))]
fn native_hide_window(win: &WebviewWindow) {
    let _ = win.hide();
}

fn show_overlay_window(app: &AppHandle, state: &ShellAppState, mode: &str, height: f64) {
    if let Some(win) = app.get_webview_window("main") {
        *state.modal_dialog_open.lock().unwrap() = false;
        *state.last_show_time.lock().unwrap() = Instant::now();
        position_window_on_active_monitor(&win, OVERLAY_WIDTH, height);
        native_show_and_focus(&win, true);
        let _ = app.emit("mode-changed", mode);
        // Safety fallback: uncloak after 120ms if WebView2 rAF callback is throttled
        let app_clone = app.clone();
        std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_millis(120));
            let s = app_clone.state::<ShellAppState>();
            if s.state_machine.lock().unwrap().is_visible() {
                if let Some(w) = app_clone.get_webview_window("main") {
                    set_window_cloaked(&w, false);
                }
            }
        });
    }
}

fn create_overlay_window(app: &AppHandle) -> tauri::Result<()> {
    // Window is created once at startup with compact launcher size (676x124),
    // transparent and HIDDEN initially so there is zero startup flicker.
    // Frameless, always on top, skip taskbar, anchored at TOP-CENTRE of active monitor.
    let win = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("Omega")
        .inner_size(OVERLAY_WIDTH, OVERLAY_IDLE_HEIGHT)
        .resizable(false)
        .minimizable(false)
        .maximizable(false)
        .closable(false)
        .decorations(false)
        .transparent(true)
        .background_color(tauri::window::Color(0, 0, 0, 0))
        .always_on_top(true)
        .skip_taskbar(true)
        .shadow(false)
        .focused(false)
        .visible(false)
        .build()?;

    apply_native_transparency_flags(&win, true);
    position_window_on_active_monitor(&win, OVERLAY_WIDTH, OVERLAY_IDLE_HEIGHT);
    Ok(())
}

#[derive(PartialEq)]
enum PortProbe {
    OmegaHealthy,
    PortConflict,
    Offline,
}

fn probe_backend_port() -> PortProbe {
    use std::io::{Read, Write};
    use std::net::TcpStream;
    use std::time::Duration;

    let addr = "127.0.0.1:8000".parse().unwrap();
    let mut stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(300)) {
        Ok(s) => s,
        Err(_) => return PortProbe::Offline,
    };

    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
    if stream
        .write_all(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1:8000\r\nConnection: close\r\n\r\n")
        .is_err()
    {
        return PortProbe::PortConflict;
    }

    let mut buf = [0u8; 1024];
    if let Ok(n) = stream.read(&mut buf) {
        let resp = String::from_utf8_lossy(&buf[..n]);
        if resp.contains("200 OK") && (resp.contains("components") || resp.contains("healthy") || resp.contains("degraded")) {
            return PortProbe::OmegaHealthy;
        }
    }
    PortProbe::PortConflict
}

fn get_persistent_data_dirs() -> (std::path::PathBuf, std::path::PathBuf) {
    let appdata = std::env::var("APPDATA")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|_| std::path::PathBuf::from("."));
    let data_dir = appdata.join("Omega");
    // Store logs inside %APPDATA%\Omega\logs so they remain completely separate
    // from the %LOCALAPPDATA%\Omega binary installation directory.
    let log_dir = data_dir.join("logs");
    let _ = std::fs::create_dir_all(&data_dir);
    let _ = std::fs::create_dir_all(&log_dir);
    (data_dir, log_dir)
}

#[cfg(windows)]
fn attach_child_to_kill_on_close_job(child: &std::process::Child) -> Option<isize> {
    use std::os::windows::io::AsRawHandle;

    #[repr(C)]
    #[derive(Default)]
    struct IoCounters {
        read_op: u64,
        write_op: u64,
        other_op: u64,
        read_tx: u64,
        write_tx: u64,
        other_tx: u64,
    }
    #[repr(C)]
    #[derive(Default)]
    struct JobObjectBasicLimitInfo {
        per_process_user_time_limit: i64,
        per_job_user_time_limit: i64,
        limit_flags: u32,
        minimum_working_set_size: usize,
        maximum_working_set_size: usize,
        active_process_limit: u32,
        affinity: usize,
        priority_class: u32,
        scheduling_class: u32,
    }
    #[repr(C)]
    #[derive(Default)]
    struct JobObjectExtendedLimitInfo {
        basic_limit_information: JobObjectBasicLimitInfo,
        io_info: IoCounters,
        process_memory_limit: usize,
        job_memory_limit: usize,
        peak_process_memory_used: usize,
        peak_job_memory_used: usize,
    }

    extern "system" {
        fn CreateJobObjectW(lp_job_attributes: *const std::ffi::c_void, lp_name: *const u16) -> isize;
        fn SetInformationJobObject(
            h_job: isize,
            job_object_info_class: u32,
            lp_job_object_info: *const std::ffi::c_void,
            cb_job_object_info_length: u32,
        ) -> i32;
        fn AssignProcessToJobObject(h_job: isize, h_process: isize) -> i32;
        fn CloseHandle(h_object: isize) -> i32;
    }

    const JOB_OBJECT_EXTENDED_LIMIT_INFORMATION: u32 = 9;
    const JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: u32 = 0x2000;
    const JOB_OBJECT_LIMIT_BREAKAWAY_OK: u32 = 0x0800;

    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job == 0 {
            return None;
        }
        let mut info = JobObjectExtendedLimitInfo::default();
        info.basic_limit_information.limit_flags =
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK;
        if SetInformationJobObject(
            job,
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            &info as *const JobObjectExtendedLimitInfo as *const std::ffi::c_void,
            std::mem::size_of::<JobObjectExtendedLimitInfo>() as u32,
        ) == 0
        {
            CloseHandle(job);
            return None;
        }
        let proc_handle = child.as_raw_handle() as isize;
        if AssignProcessToJobObject(job, proc_handle) == 0 {
            CloseHandle(job);
            return None;
        }
        Some(job)
    }
}

#[cfg(not(windows))]
fn attach_child_to_kill_on_close_job(_child: &std::process::Child) -> Option<isize> {
    None
}

fn ensure_backend_running(app: &AppHandle) {
    let state = app.state::<ShellAppState>();
    match probe_backend_port() {
        PortProbe::OmegaHealthy => {
            println!("[BACKEND] Omega backend on 127.0.0.1:8000 is active and healthy.");
            return;
        }
        PortProbe::PortConflict => {
            let msg = "Port 8000 is already in use by another application. Omega local search and AI features cannot start until port 8000 is freed.".to_string();
            eprintln!("[BACKEND ERROR] {}", msg);
            *state.backend_error.lock().unwrap() = Some(msg);
            return;
        }
        PortProbe::Offline => {}
    }

    let (data_dir, log_dir) = get_persistent_data_dirs();

    // 1. Prefer packaged standalone omega-backend.exe (no Python installation required)
    let mut exe_candidates: Vec<std::path::PathBuf> = Vec::new();
    if let Ok(res_dir) = app.path().resource_dir() {
        exe_candidates.push(res_dir.join("resources").join("backend").join("omega-backend.exe"));
        exe_candidates.push(res_dir.join("backend").join("omega-backend.exe"));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            exe_candidates.push(dir.join("resources").join("backend").join("omega-backend.exe"));
            exe_candidates.push(dir.join("backend").join("omega-backend.exe"));
        }
    }

    for backend_exe in &exe_candidates {
        if backend_exe.exists() {
            println!("[BACKEND] Spawning packaged backend: {}", backend_exe.display());
            let mut cmd = std::process::Command::new(backend_exe);
            if let Some(parent) = backend_exe.parent() {
                cmd.current_dir(parent);
            }
            cmd.env("OMEGA_DATA_DIR", &data_dir);
            cmd.env("OMEGA_LOG_DIR", &log_dir);
            cmd.env("HF_HUB_OFFLINE", "1");
            cmd.env("TRANSFORMERS_OFFLINE", "1");

            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                const CREATE_NO_WINDOW: u32 = 0x08000000;
                cmd.creation_flags(CREATE_NO_WINDOW);
            }

            match cmd.spawn() {
                Ok(child) => {
                    println!("[BACKEND] Packaged backend started (pid: {})", child.id());
                    *state.backend_job_handle.lock().unwrap() = attach_child_to_kill_on_close_job(&child);
                    *state.backend_child.lock().unwrap() = Some(child);
                }
                Err(e) => {
                    let msg = format!("Failed to start Omega backend service: {}", e);
                    eprintln!("[BACKEND ERROR] {}", msg);
                    *state.backend_error.lock().unwrap() = Some(msg);
                }
            }
            return;
        }
    }

    // 2. Development fallback: run_api.py from repo venv
    println!("[BACKEND] Packaged backend not found; searching dev workspace for run_api.py...");
    let cur = std::env::current_dir().unwrap_or_default();
    let exe = std::env::current_exe().unwrap_or_default();
    let candidates = [
        cur.clone(),
        exe.parent().unwrap_or(&cur).to_path_buf(),
        exe.parent().and_then(|p| p.parent()).unwrap_or(&cur).to_path_buf(),
        exe.parent().and_then(|p| p.parent()).and_then(|p| p.parent()).unwrap_or(&cur).to_path_buf(),
        exe.parent().and_then(|p| p.parent()).and_then(|p| p.parent()).and_then(|p| p.parent()).unwrap_or(&cur).to_path_buf(),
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
                    println!("[BACKEND] Spawned Python dev backend (pid: {}) from {}", child.id(), root.display());
                    *state.backend_job_handle.lock().unwrap() = attach_child_to_kill_on_close_job(&child);
                    *state.backend_child.lock().unwrap() = Some(child);
                }
                Err(e) => {
                    let msg = format!("Failed to start Python backend: {}", e);
                    eprintln!("[BACKEND ERROR] {}", msg);
                    *state.backend_error.lock().unwrap() = Some(msg);
                }
            }
            return;
        }
    }

    let msg = "Omega backend executable was not found in the installation directory.".to_string();
    eprintln!("[BACKEND ERROR] {}", msg);
    *state.backend_error.lock().unwrap() = Some(msg);
}

fn shutdown_backend(app: &AppHandle) {
    let state = app.state::<ShellAppState>();
    let mut child_guard = state.backend_child.lock().unwrap();
    if let Some(mut child) = child_guard.take() {
        let pid = child.id();
        println!("[BACKEND] Stopping managed backend process (pid: {})...", pid);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x08000000;
            let _ = std::process::Command::new("taskkill")
                .args(&["/F", "/T", "/PID", &pid.to_string()])
                .creation_flags(CREATE_NO_WINDOW)
                .output();
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

#[cfg(windows)]
fn to_wide_null(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

#[cfg(windows)]
const SINGLE_INSTANCE_MUTEX_NAME: &str = "Local\\OmegaDesktopShellSingleInstance";
#[cfg(windows)]
const SINGLE_INSTANCE_WAKE_EVENT: &str = "Local\\OmegaShowOverlayEvent";

#[cfg(windows)]
fn get_autostart_command_line() -> Result<String, String> {
    let exe = std::env::current_exe()
        .map_err(|e| format!("Could not resolve current executable: {}", e))?;
    let exe_str = exe.to_string_lossy().to_string();
    let lower = exe_str.to_lowercase();
    if cfg!(debug_assertions)
        || lower.contains("\\target\\release\\")
        || lower.contains("\\target\\debug\\")
    {
        return Err("Skipping Windows Run registration for development build.".to_string());
    }
    Ok(format!("\"{}\"", exe_str))
}

#[cfg(windows)]
fn apply_windows_autostart(enabled: bool) -> Result<(), String> {
    use winreg::enums::*;
    use winreg::RegKey;

    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let (run_key, _) = hkcu
        .create_subkey("Software\\Microsoft\\Windows\\CurrentVersion\\Run")
        .map_err(|e| format!("Failed to open HKCU Run registry key: {}", e))?;

    if enabled {
        let cmd = get_autostart_command_line()?;
        run_key
            .set_value("Omega", &cmd)
            .map_err(|e| format!("Failed to set Omega Run registry value: {}", e))?;
        println!("[AUTOSTART] Registered Windows startup entry: {}", cmd);
    } else {
        match run_key.delete_value("Omega") {
            Ok(()) => println!("[AUTOSTART] Removed Windows startup registry entry."),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
            Err(e) => return Err(format!("Failed to remove Omega Run registry value: {}", e)),
        }
    }
    Ok(())
}

#[cfg(not(windows))]
fn apply_windows_autostart(_enabled: bool) -> Result<(), String> {
    Ok(())
}

fn set_autostart_internal(app: &AppHandle, enabled: bool) -> Result<bool, String> {
    let updated_cfg = persist_autostart(enabled)?;
    let state = app.state::<ShellAppState>();
    *state.config.lock().unwrap() = updated_cfg;

    if let Err(e) = apply_windows_autostart(enabled) {
        // Do not fail toggling in dev mode where registry registration is intentionally skipped
        eprintln!("[AUTOSTART] Registry sync notice: {}", e);
    }

    if let Some(ref item) = *state.autostart_menu_item.lock().unwrap() {
        let _ = item.set_checked(enabled);
    }

    Ok(enabled)
}

#[tauri::command]
fn get_autostart_status(state: State<'_, ShellAppState>) -> bool {
    state.config.lock().unwrap().auto_start.unwrap_or(true)
}

#[tauri::command]
fn set_autostart_enabled(app: AppHandle, enabled: bool) -> Result<bool, String> {
    set_autostart_internal(&app, enabled)
}

#[tauri::command]
fn toggle_autostart(app: AppHandle, state: State<'_, ShellAppState>) -> Result<bool, String> {
    let current = state.config.lock().unwrap().auto_start.unwrap_or(true);
    set_autostart_internal(&app, !current)
}

/// Ensures only one Omega desktop instance runs per user session.
/// If another instance is already running, signals it to show the overlay and returns false.
fn acquire_single_instance() -> bool {
    #[cfg(windows)]
    {
        type HANDLE = isize;
        const ERROR_ALREADY_EXISTS: u32 = 183;
        const EVENT_MODIFY_STATE: u32 = 0x0002;

        extern "system" {
            fn CreateMutexW(attrs: isize, initial_owner: i32, name: *const u16) -> HANDLE;
            fn OpenEventW(desired_access: u32, inherit_handle: i32, name: *const u16) -> HANDLE;
            fn SetEvent(handle: HANDLE) -> i32;
            fn CloseHandle(handle: HANDLE) -> i32;
            fn GetLastError() -> u32;
        }

        let mutex_name = to_wide_null(SINGLE_INSTANCE_MUTEX_NAME);
        let handle = unsafe { CreateMutexW(0, 1, mutex_name.as_ptr()) };
        if handle != 0 {
            let err = unsafe { GetLastError() };
            if err == ERROR_ALREADY_EXISTS {
                unsafe { CloseHandle(handle) };
                let wake_name = to_wide_null(SINGLE_INSTANCE_WAKE_EVENT);
                let wake_handle = unsafe { OpenEventW(EVENT_MODIFY_STATE, 0, wake_name.as_ptr()) };
                if wake_handle != 0 {
                    unsafe {
                        SetEvent(wake_handle);
                        CloseHandle(wake_handle);
                    }
                }
                return false;
            }
            // Keep mutex handle open for process lifetime so OS enforces single instance until exit.
            return true;
        }
    }
    true
}

#[cfg(windows)]
fn start_single_instance_wake_listener(app: AppHandle) {
    std::thread::Builder::new()
        .name("omega-instance-wake".to_string())
        .spawn(move || {
            type HANDLE = isize;
            const INFINITE: u32 = 0xFFFFFFFF;
            const WAIT_OBJECT_0: u32 = 0;

            extern "system" {
                fn CreateEventW(attrs: isize, manual_reset: i32, initial_state: i32, name: *const u16) -> HANDLE;
                fn WaitForSingleObject(handle: HANDLE, millis: u32) -> u32;
                fn CloseHandle(handle: HANDLE) -> i32;
            }

            let wake_name = to_wide_null(SINGLE_INSTANCE_WAKE_EVENT);
            let event_handle = unsafe { CreateEventW(0, 0, 0, wake_name.as_ptr()) };
            if event_handle == 0 {
                return;
            }
            loop {
                let res = unsafe { WaitForSingleObject(event_handle, INFINITE) };
                if res != WAIT_OBJECT_0 {
                    break;
                }
                let h = app.clone();
                let _ = app.run_on_main_thread(move || {
                    let state = h.state::<ShellAppState>();
                    state.state_machine.lock().unwrap().set_mode(ShellMode::Launcher);
                    show_overlay_window(&h, &state, "launcher", OVERLAY_IDLE_HEIGHT);
                });
            }
            unsafe { CloseHandle(event_handle) };
        })
        .ok();
}

fn main() {
    #[cfg(all(windows, debug_assertions))]
    std::env::set_var("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--remote-debugging-port=9225");

    if !acquire_single_instance() {
        return;
    }
    let cfg = load_config();

    let app_state = ShellAppState {
        state_machine: Mutex::new(PressStateMachine::new()),
        config: Mutex::new(cfg.clone()),
        launcher_shortcut: Mutex::new(None),
        web_shortcut: Mutex::new(None),
        last_show_time: Mutex::new(Instant::now()),
        backend_child: Mutex::new(None),
        backend_job_handle: Mutex::new(None),
        backend_error: Mutex::new(None),
        initial_shown: Mutex::new(false),
        modal_dialog_open: Mutex::new(false),
        autostart_menu_item: Mutex::new(None),
    };

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .manage(app_state)
        .invoke_handler(tauri::generate_handler![
            get_api_key,
            get_hotkey_config,
            set_hotkey,
            hide_overlay,
            reveal_overlay,
            set_modal_dialog_open,
            set_overlay_height,
            set_shell_mode,
            open_search_query,
            open_local_item,
            app_ready,
            get_backend_status,
            get_autostart_status,
            set_autostart_enabled,
            toggle_autostart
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
                            show_overlay_window(app, &state, "launcher", OVERLAY_IDLE_HEIGHT);
                            println!("[PERF] hotkey -> Quick Launcher visible at top-centre in {:?}ms", t0.elapsed().as_millis());
                        }
                        StateAction::ShowWebSearch => {
                            let t0 = Instant::now();
                            show_overlay_window(app, &state, "web", OVERLAY_IDLE_HEIGHT);
                            println!("[PERF] hotkey -> Web Search visible at top-centre in {:?}ms", t0.elapsed().as_millis());
                        }
                        StateAction::ShowAi => {
                            let t0 = Instant::now();
                            show_overlay_window(app, &state, "ai", OVERLAY_AI_HEIGHT);
                            println!("[PERF] AI mode visible at top-centre in {:?}ms", t0.elapsed().as_millis());
                        }
                        StateAction::HideWindow => {
                            let t0 = Instant::now();
                            if let Some(win) = app.get_webview_window("main") {
                                native_hide_window(&win);
                                let _ = win.set_size(LogicalSize::new(OVERLAY_WIDTH, OVERLAY_IDLE_HEIGHT));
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

            // Stage A: Show the floating search pill as early as possible without blocking on backend spawn
            create_overlay_window(handle)?;

            let h_backend = handle.clone();
            std::thread::Builder::new()
                .name("omega-backend-spawn".to_string())
                .spawn(move || {
                    ensure_backend_running(&h_backend);
                })
                .ok();

            let autostart_enabled = cfg.auto_start.unwrap_or(true);
            if let Err(e) = apply_windows_autostart(autostart_enabled) {
                println!("[AUTOSTART] Startup sync notice: {}", e);
            }

            #[cfg(windows)]
            start_single_instance_wake_listener(handle.clone());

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
                use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
                let autostart_item = CheckMenuItem::with_id(
                    app,
                    "toggle_autostart",
                    "Start Omega when I sign in to Windows",
                    true,
                    autostart_enabled,
                    None::<&str>,
                )?;
                let sep = PredefinedMenuItem::separator(app)?;
                let quit = MenuItem::with_id(app, "quit", "Quit Omega", true, None::<&str>)?;
                let menu = Menu::with_items(app, &[&autostart_item, &sep, &quit])?;
                *state.autostart_menu_item.lock().unwrap() = Some(autostart_item);
                let _ = tray.set_menu(Some(menu));
                let _ = tray.set_tooltip(Some(format!(
                    "Omega — {} (Launcher) | {} (Web)",
                    cfg.hotkey, cfg.hotkey_web
                )));

                let h1 = handle.clone();
                tray.on_menu_event(move |_tray, event| {
                    if event.id() == "toggle_autostart" {
                        let s = h1.state::<ShellAppState>();
                        let curr = s.config.lock().unwrap().auto_start.unwrap_or(true);
                        if let Err(e) = set_autostart_internal(&h1, !curr) {
                            eprintln!("[AUTOSTART] Failed to toggle from tray: {}", e);
                        }
                    } else if event.id() == "quit" {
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
                                state.state_machine.lock().unwrap().set_mode(ShellMode::Launcher);
                                show_overlay_window(&h2, &state, "launcher", OVERLAY_IDLE_HEIGHT);
                            }
                        }
                    }
                });
            }

            Ok(())
        })
        .on_window_event(|window, event| {
            // Focus handling: ignore spurious blur events within 150ms of show or while a native dialog is open
            if let WindowEvent::Focused(false) = event {
                let app = window.app_handle();
                let state = app.state::<ShellAppState>();
                if *state.modal_dialog_open.lock().unwrap() {
                    return;
                }
                let elapsed = state.last_show_time.lock().unwrap().elapsed();
                if elapsed.as_millis() > 150 {
                    let mut sm = state.state_machine.lock().unwrap();
                    sm.set_hidden();
                    if let Some(win) = app.get_webview_window(window.label()) {
                        native_hide_window(&win);
                    }
                    let _ = window.set_size(LogicalSize::new(OVERLAY_WIDTH, OVERLAY_IDLE_HEIGHT));
                    let _ = window.emit("mode-changed", "hidden");
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building Omega shell");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::ExitRequested { .. } | tauri::RunEvent::Exit) {
            shutdown_backend(app_handle);
        }
    });
}
