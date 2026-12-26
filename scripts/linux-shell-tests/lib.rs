//! Runs the shell's own unit tests on Linux, from the production sources.
//!
//! The shell depends on the `windows` crate, which does not compile here, so this
//! takes the modules that do without it. `backend_process` and `process_lifetime`
//! stay out because their tests start and look up Windows processes.
#![allow(dead_code)]

#[path = "../../src-tauri/src/capture_exclusion.rs"]
mod capture_exclusion;
#[path = "../../src-tauri/src/config_port.rs"]
mod config_port;
#[path = "../../src-tauri/src/live_controls/mod.rs"]
mod live_controls;
#[path = "../../src-tauri/src/live_edit/mod.rs"]
mod live_edit;
#[path = "../../src-tauri/src/overlay_window.rs"]
mod overlay_window;
#[path = "../../src-tauri/src/ui_language.rs"]
mod ui_language;
#[path = "../../src-tauri/src/updater"]
mod updater {
    mod download;
}

fn log_shell_event(_event: &str, _fields: serde_json::Value) {}
