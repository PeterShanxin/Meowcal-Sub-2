//! What a poll of the live controls changes on screen, on the UI thread.

use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::Duration;
use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, WebviewWindow};

use super::bounds::{Part, Place};
use super::window::{clip, is_covered, restore_without_focus};
use super::LiveControls;
use crate::live_edit::SharedPlate;
use crate::overlay_window::{raise_topmost, Rect};
use crate::{capture_exclusion, log_shell_event};

const FRAME: Duration = Duration::from_millis(12);
const FRAMES: u32 = 12;

/// Keep what can be dragged outlined for as long as the controls are open.
pub fn edit_in_place(
    app: &AppHandle,
    controls: &LiveControls,
    ticket: u64,
    plate: &SharedPlate,
    was_open: bool,
    open: bool,
) {
    if !open && !was_open {
        return;
    }
    let (handle, plate) = (app.clone(), Arc::clone(plate));
    let shared = controls.clone();
    on_window(app, controls, ticket, "edit", move |_| {
        if open && !shared.selecting.load(Ordering::SeqCst) {
            shared.edit.show(&handle, &plate)
        } else {
            shared.edit.hide();
            Ok(())
        }
    });
}

/// Change how much of the window is uncovered, a frame at a time.
///
/// Only the clip changes. Resizing a webview window once per frame tears it.
pub async fn animate(
    app: &AppHandle,
    controls: &LiveControls,
    ticket: u64,
    at: Place,
    (from, to): (Part, Part),
) {
    for frame in 1..=FRAMES {
        let part = from.toward(to, ease_out(f64::from(frame) / f64::from(FRAMES)));
        on_window(app, controls, ticket, "clip", move |window| {
            clip(window, Some((part, at)))
        });
        tokio::time::sleep(FRAME).await;
    }
}

/// Quintic: almost all of the travel is immediate and the last pixels settle.
fn ease_out(t: f64) -> f64 {
    1.0 - (1.0 - t.clamp(0.0, 1.0)).powi(5)
}

/// What the controls stay clear of, and the most of the screen they take.
#[derive(Clone, Copy)]
pub struct Near {
    pub plate: Rect,
    pub region: Rect,
    pub reach: Rect,
    /// The viewer wants our windows in recordings and streams.
    pub recorded: bool,
}

pub fn keep_in_place(
    app: &AppHandle,
    controls: &LiveControls,
    ticket: u64,
    at: Place,
    near: Near,
    uncovered: Part,
) {
    on_window(app, controls, ticket, "place", move |window| {
        restore_without_focus(window)?;
        let whole = at.window();
        let size = PhysicalSize {
            width: whole.width as u32,
            height: whole.height as u32,
        };
        // The invisible resize frame is outside the controls the viewer sees.
        let outer = window.outer_position().map_err(|e| e.to_string())?;
        let inner = window.inner_position().map_err(|e| e.to_string())?;
        if (inner.x, inner.y) != (whole.x, whole.y) {
            let position = PhysicalPosition {
                x: whole.x - (inner.x - outer.x),
                y: whole.y - (inner.y - outer.y),
            };
            window.set_position(position).map_err(|e| e.to_string())?;
        }
        if window.inner_size().map_err(|e| e.to_string())? != size {
            window
                .set_min_size(Some(size))
                .and_then(|()| window.set_size(size))
                .map_err(|e| e.to_string())?;
            // The clip keeps the old size, for example after a move to a monitor
            // with another scale. On the way to opening, `animate` sets it.
            if uncovered.width > 0 {
                clip(window, Some((uncovered, at)))?;
            }
        }
        capture_exclusion::apply(window, near.reach, near.region, near.recorded)?;
        let visible = uncovered.of(at);
        if uncovered.width == 0 || visible.overlaps(near.plate) || is_covered(window, visible)? {
            raise_topmost(window)?;
        }
        Ok(())
    });
}

/// Run a change on the UI thread, where the synchronous exit-live command also
/// runs. The ticket is checked there, so a change queued before the session
/// ended cannot reshape the studio after it.
fn on_window(
    app: &AppHandle,
    controls: &LiveControls,
    ticket: u64,
    change: &'static str,
    apply: impl FnOnce(&WebviewWindow) -> Result<(), String> + Send + 'static,
) {
    let handle = app.clone();
    let controls = controls.clone();
    let queued = app.run_on_main_thread(move || {
        if !controls.is_current(ticket) {
            return;
        }
        let Some(window) = handle.get_webview_window("main") else {
            return;
        };
        if let Err(error) = apply(&window) {
            log_failure(change, &error);
        }
    });
    if let Err(error) = queued {
        log_failure(change, &error.to_string());
    }
}

fn log_failure(change: &str, error: &str) {
    log_shell_event(
        "live_controls.failed",
        serde_json::json!({ "change": change, "error": error }),
    );
}
