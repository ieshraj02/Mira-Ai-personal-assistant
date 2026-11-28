//! MIRA desktop shell.
//!
//! The window shows your own MIRA server's web app, so the desktop app always matches the
//! server version. The shell adds what a browser tab can't: a tray icon, closing to the tray,
//! a global talk hotkey (Ctrl+Shift+Space), a single running copy, and optional start at login.
//!
//! Security: only the bundled setup page (ui/) can call into this app. The remote MIRA site has
//! no IPC access at all (capabilities/default.json has no `remote` entry). The hotkey reaches the
//! site only as a DOM event, `mira:talk`, which the web app listens for.

use std::fs;
use std::path::PathBuf;

use serde::{Deserialize, Serialize};
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, WebviewWindow, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};
use url::Url;

const TALK_SHORTCUT: &str = "CommandOrControl+Shift+Space";
const HIDDEN_FLAG: &str = "--hidden";

#[derive(Default, Serialize, Deserialize)]
struct DesktopConfig {
    server: Option<String>,
}

fn config_file(app: &AppHandle) -> Option<PathBuf> {
    app.path()
        .app_config_dir()
        .ok()
        .map(|d| d.join("desktop.json"))
}

fn load_config(app: &AppHandle) -> DesktopConfig {
    config_file(app)
        .and_then(|p| fs::read_to_string(p).ok())
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

fn save_config(app: &AppHandle, cfg: &DesktopConfig) -> Result<(), String> {
    let path = config_file(app).ok_or("No settings folder on this computer.")?;
    if let Some(dir) = path.parent() {
        fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    let text = serde_json::to_string_pretty(cfg).map_err(|e| e.to_string())?;
    fs::write(path, text).map_err(|e| e.to_string())
}

/// Accepts "mira.example.com" or a full URL; returns the normalised http(s) URL.
fn normalise_server(raw: &str) -> Result<Url, String> {
    let raw = raw.trim();
    if raw.is_empty() {
        return Err("Enter your MIRA server address.".into());
    }
    let with_scheme = if raw.contains("://") {
        raw.to_string()
    } else {
        format!("https://{raw}")
    };
    let url = Url::parse(&with_scheme).map_err(|_| "That doesn't look like a web address.")?;
    if !matches!(url.scheme(), "http" | "https") {
        return Err("The address must start with http:// or https://".into());
    }
    if url.host_str().is_none() {
        return Err("The address needs a host name.".into());
    }
    Ok(url)
}

/// The bundled setup page. Tauri serves it from a different origin per platform.
fn setup_url() -> Url {
    let base = if cfg!(windows) {
        "http://tauri.localhost/index.html"
    } else {
        "tauri://localhost/index.html"
    };
    Url::parse(base).expect("static URL")
}

fn main_window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

fn show(app: &AppHandle) {
    if let Some(w) = main_window(app) {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

fn talk(app: &AppHandle) {
    show(app);
    if let Some(w) = main_window(app) {
        // A plain DOM event: the site gets a nudge, not access to the app.
        let _ = w.eval("window.dispatchEvent(new CustomEvent('mira:talk'))");
    }
}

fn toggle_hands_free(app: &AppHandle) {
    if let Some(w) = main_window(app) {
        let _ = w.eval("window.dispatchEvent(new CustomEvent('mira:handsfree'))");
    }
}

/// True when a MIRA server answers on this PC (the one-click Windows installer runs one on
/// port 8000), so the setup page can connect without asking.
#[tauri::command]
fn probe_local() -> bool {
    let addr = std::net::SocketAddr::from(([127, 0, 0, 1], 8000));
    std::net::TcpStream::connect_timeout(&addr, std::time::Duration::from_millis(300)).is_ok()
}

#[tauri::command]
fn get_server(app: AppHandle) -> Option<String> {
    load_config(&app).server
}

#[tauri::command]
fn set_server(app: AppHandle, server: String) -> Result<String, String> {
    let url = normalise_server(&server)?;
    save_config(
        &app,
        &DesktopConfig {
            server: Some(url.to_string()),
        },
    )?;
    if let Some(w) = main_window(&app) {
        w.navigate(url.clone()).map_err(|e| e.to_string())?;
    }
    Ok(url.to_string())
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let autostart_on = app.autolaunch().is_enabled().unwrap_or(false);
    let show_i = MenuItem::with_id(app, "show", "Show MIRA", true, None::<&str>)?;
    let talk_i = MenuItem::with_id(app, "talk", "Talk (Ctrl+Shift+Space)", true, None::<&str>)?;
    let hands_i = MenuItem::with_id(app, "handsfree", "Hands-free on/off", true, None::<&str>)?;
    let server_i = MenuItem::with_id(app, "server", "Change server…", true, None::<&str>)?;
    let login_i = CheckMenuItem::with_id(
        app,
        "autostart",
        "Start at login",
        true,
        autostart_on,
        None::<&str>,
    )?;
    let sep = PredefinedMenuItem::separator(app)?;
    let quit_i = MenuItem::with_id(app, "quit", "Quit MIRA", true, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &show_i, &talk_i, &hands_i, &server_i, &login_i, &sep, &quit_i,
        ],
    )?;

    let login_item = login_i.clone();
    TrayIconBuilder::with_id("mira")
        .tooltip("MIRA")
        .icon(app.default_window_icon().cloned().expect("bundled icon"))
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| match event.id.as_ref() {
            "show" => show(app),
            "talk" => talk(app),
            "handsfree" => toggle_hands_free(app),
            "server" => {
                show(app);
                if let Some(w) = main_window(app) {
                    let _ = w.navigate(setup_url());
                }
            }
            "autostart" => {
                let launcher = app.autolaunch();
                let now_on = launcher.is_enabled().unwrap_or(false);
                let result = if now_on {
                    launcher.disable()
                } else {
                    launcher.enable()
                };
                let on = launcher.is_enabled().unwrap_or(now_on);
                if result.is_err() {
                    eprintln!("Could not change start at login: {result:?}");
                }
                let _ = login_item.set_checked(on);
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let talk_shortcut: Shortcut = TALK_SHORTCUT.parse().expect("valid shortcut");
    tauri::Builder::default()
        // Must be first: a second launch focuses the running copy instead.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show(app)
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec![HIDDEN_FLAG]),
        ))
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if shortcut == &talk_shortcut && event.state() == ShortcutState::Pressed {
                        talk(app);
                    }
                })
                .build(),
        )
        .invoke_handler(tauri::generate_handler![
            get_server,
            set_server,
            probe_local
        ])
        .setup(move |app| {
            let handle = app.handle().clone();
            if let Err(e) = handle.global_shortcut().register(talk_shortcut) {
                // Another app may own the shortcut; the tray's Talk item still works.
                eprintln!("Could not register {TALK_SHORTCUT}: {e}");
            }
            build_tray(&handle)?;
            if let (Some(server), Some(w)) = (load_config(&handle).server, main_window(&handle)) {
                if let Ok(url) = normalise_server(&server) {
                    let _ = w.navigate(url);
                }
            }
            let started_hidden = std::env::args().any(|a| a == HIDDEN_FLAG);
            if !started_hidden {
                show(&handle);
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing hides to the tray so the wake word and reminders keep working.
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running MIRA");
}

#[cfg(test)]
mod tests {
    use super::normalise_server;

    #[test]
    fn adds_https_and_keeps_paths() {
        assert_eq!(
            normalise_server("mira.example.com").unwrap().as_str(),
            "https://mira.example.com/"
        );
        assert_eq!(
            normalise_server(" http://192.168.1.20:8080/app ")
                .unwrap()
                .as_str(),
            "http://192.168.1.20:8080/app"
        );
    }

    #[test]
    fn rejects_other_schemes_and_blanks() {
        assert!(normalise_server("").is_err());
        assert!(normalise_server("file:///etc/passwd").is_err());
        assert!(normalise_server("javascript:alert(1)").is_err());
    }
}
