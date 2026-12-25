//! The live controls: what the studio window is while a session runs.
//!
//! The window is clipped to nothing at rest, so the subtitle plate is all that
//! is on screen. The controls open when the pointer moves over the plate or near
//! the capture region, when the viewer brings the app forward, and for a moment
//! when a session starts or reports a warning. While they are open the plate and
//! the region can be dragged. When a session finds or loses its place in the
//! subtitle file, a narrower pill beside the plate says so.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::{
    AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewWindow, WindowEvent,
};

use crate::live_edit::{LiveEdit, SharedPlate};
use crate::overlay_window::{cursor_position, raise_topmost, Rect};
use crate::{capture_exclusion, log_shell_event};

mod bounds;
mod visibility;
mod window;
use bounds::{Part, Spots};
use visibility::{Seen, View, Visibility};
use window::{clip, is_covered, restore_without_focus};
pub use window::{come_in_front, unclip};

/// How long the controls stay up after the capture selector closes.
pub const RESELECT_PEEK: Duration = Duration::from_secs(4);
/// How long they stay up on their own to show a new warning.
pub const WARNING_PEEK: Duration = Duration::from_secs(8);

/// How long they show at the start of a session, with what can be dragged.
const WELCOME_PEEK: Duration = Duration::from_secs(4);
/// Time to read one short status.
const STATUS_PEEK: Duration = Duration::from_secs(3);
const POLL: Duration = Duration::from_millis(90);
const FRAME: Duration = Duration::from_millis(12);
const FRAMES: u32 = 12;
/// Time for the page to draw what is about to be uncovered.
const DRAW: Duration = Duration::from_millis(40);

/// What asks for the controls other than the pointer.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Request {
    /// Show them for this long.
    Peek(Duration),
    /// Show them for this long as a session starts, status included.
    Welcome(Duration),
    /// Show only the session's status, which needs this width in CSS pixels.
    Status(f64),
    /// Keep them up until the app loses focus or the pointer visits and leaves.
    Hold,
}

/// Shared by the shell's commands and the watcher of the current session.
#[derive(Clone, Default)]
pub struct LiveControls {
    /// Which live session the watcher belongs to. Ending a session bumps it,
    /// which is how the watcher started by the previous one knows to stop.
    generation: Arc<Mutex<u64>>,
    request: Arc<Mutex<Option<Request>>>,
    live: Arc<AtomicBool>,
    /// The capture selector is open, and nothing else may be on screen.
    selecting: Arc<AtomicBool>,
    edit: LiveEdit,
}

impl LiveControls {
    /// Ask while a session runs. Outside one there is nothing to show, and the
    /// next session must not open with it.
    pub fn show(&self, request: Request) {
        if self.live.load(Ordering::SeqCst) {
            self.request(request);
        }
    }

    /// Ask for this session or the one about to start: the page can report a
    /// status or a warning before the shell has turned the window into controls.
    pub fn request(&self, request: Request) {
        if let Ok(mut slot) = self.request.lock() {
            *slot = Some(request);
        }
    }

    /// Clear the screen for the capture selector, or come back from it. The
    /// selector draws on a still of the screen, which must not have them in it.
    pub fn select_region(&self, app: &AppHandle, selecting: bool) {
        self.selecting.store(selecting, Ordering::SeqCst);
        if selecting {
            let edit = self.edit.clone();
            let _ = app.run_on_main_thread(move || edit.hide());
        }
    }

    /// Runs on the UI thread, like `start`.
    pub fn stop(&self) {
        self.live.store(false, Ordering::SeqCst);
        let _ = self.retire_watcher();
        self.edit.hide();
        if let Ok(mut slot) = self.request.lock() {
            *slot = None;
        }
    }

    /// Undo `come_in_front` when the viewer goes back to the player.
    pub fn yield_when_left(&self, window: &WebviewWindow) {
        let (live, studio) = (Arc::clone(&self.live), window.clone());
        window.on_window_event(move |event| {
            if matches!(event, WindowEvent::Focused(false)) && !live.load(Ordering::SeqCst) {
                let _ = studio.set_always_on_top(false);
            }
        });
    }

    /// Ends the current watcher and returns the ticket of the next one.
    fn retire_watcher(&self) -> Result<u64, String> {
        let mut generation = self
            .generation
            .lock()
            .map_err(|_| "live controls generation lock poisoned")?;
        *generation += 1;
        Ok(*generation)
    }

    fn is_current(&self, ticket: u64) -> bool {
        self.generation
            .lock()
            .map(|latest| *latest == ticket)
            .unwrap_or(false)
    }

    /// Turn the undecorated studio window into the controls of a new session.
    pub fn start(
        &self,
        app: &AppHandle,
        window: &WebviewWindow,
        plate: SharedPlate,
    ) -> Result<(), String> {
        let ticket = self.retire_watcher()?;
        clip(window, Part::default())?;
        // A warning that is already waiting shows them for longer.
        if let Ok(mut slot) = self.request.lock() {
            if !matches!(*slot, Some(Request::Peek(_))) {
                *slot = Some(Request::Welcome(WELCOME_PEEK));
            }
        }
        self.live.store(true, Ordering::SeqCst);
        tauri::async_runtime::spawn(watch(app.clone(), self.clone(), ticket, plate));
        Ok(())
    }
}

/// Follow the pointer and the plate until the session ends.
///
/// The pointer is polled because the plate lets clicks through to the player
/// and never hears about it, and because webview leave events can be missed.
async fn watch(app: AppHandle, controls: LiveControls, ticket: u64, plate: SharedPlate) {
    let mut visibility = Visibility::default();
    let mut shown: Option<Rect> = None;
    let mut view = View::Closed;
    let mut uncovered = Part::default();
    let mut editing = false;
    while controls.is_current(ticket) {
        let placed = plate.lock().ok().and_then(|plate| *plate);
        if let (Some(placed), Some(window)) = (placed, app.get_webview_window("main")) {
            let pointer = cursor_position();
            let mut spots = Spots::of(&placed);
            // They follow a plate that changes size, except out from under the pointer.
            if let Some(at) = shown.filter(|at| pointer.is_some_and(|point| at.holds(point))) {
                (spots.by_plate, spots.by_region) = (at, at);
            }
            let seen = Seen {
                pointer,
                focused: window.is_focused().unwrap_or(false),
                scale: placed.scale,
                dragging: controls.edit.is_held(),
                request: controls
                    .request
                    .lock()
                    .ok()
                    .and_then(|mut slot| slot.take()),
            };
            let next = if controls.selecting.load(Ordering::SeqCst) {
                visibility.close();
                View::Closed
            } else {
                visibility.update(Instant::now(), seen, &spots)
            };
            edit_in_place(
                &app,
                &controls,
                ticket,
                &plate,
                editing,
                visibility.is_open(),
            );
            editing = visibility.is_open();
            let at = match next {
                View::Controls => visibility.controls(&spots),
                _ => spots.by_plate,
            };
            let part = match next {
                View::Closed => uncovered.shut(),
                View::Status(css) => Part::status(at, spots.plate, css * placed.scale),
                View::Controls => Part::whole(at),
            };
            if view == View::Closed {
                uncovered = part.shut();
            }
            if next != View::Closed {
                let region = placed.anchor.region_rect();
                keep_in_place(
                    &app,
                    &controls,
                    ticket,
                    at,
                    (spots.plate, region),
                    uncovered,
                );
                shown = Some(at);
            }
            if (next, part) != (view, uncovered) {
                let left_css = f64::from(part.left) / placed.scale;
                let shape = serde_json::json!({ "view": next.name(), "leftCss": left_css });
                let _ = app.emit("live-controls-view", shape);
                if next != View::Closed {
                    tokio::time::sleep(DRAW).await;
                }
            }
            if part != uncovered {
                animate(&app, &controls, ticket, uncovered, part).await;
            }
            if next == View::Closed {
                shown = None;
            }
            (view, uncovered) = (next, part);
        }
        tokio::time::sleep(POLL).await;
    }
}

/// Keep what can be dragged outlined for as long as the controls are open.
fn edit_in_place(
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
async fn animate(app: &AppHandle, controls: &LiveControls, ticket: u64, from: Part, to: Part) {
    for frame in 1..=FRAMES {
        let part = from.toward(to, ease_out(f64::from(frame) / f64::from(FRAMES)));
        on_window(app, controls, ticket, "clip", move |window| {
            clip(window, part)
        });
        tokio::time::sleep(FRAME).await;
    }
}

/// Quintic: almost all of the travel is immediate and the last pixels settle.
fn ease_out(t: f64) -> f64 {
    1.0 - (1.0 - t.clamp(0.0, 1.0)).powi(5)
}

fn keep_in_place(
    app: &AppHandle,
    controls: &LiveControls,
    ticket: u64,
    at: Rect,
    (plate, region): (Rect, Rect),
    uncovered: Part,
) {
    on_window(app, controls, ticket, "place", move |window| {
        restore_without_focus(window)?;
        let size = PhysicalSize {
            width: at.width as u32,
            height: at.height as u32,
        };
        // The invisible resize frame is outside the controls the viewer sees.
        let outer = window.outer_position().map_err(|e| e.to_string())?;
        let inner = window.inner_position().map_err(|e| e.to_string())?;
        if (inner.x, inner.y) != (at.x, at.y) {
            let position = PhysicalPosition {
                x: at.x - (inner.x - outer.x),
                y: at.y - (inner.y - outer.y),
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
                clip(window, uncovered)?;
            }
        }
        capture_exclusion::keep_from_motion(window, at, region)?;
        let visible = uncovered.of(at);
        if uncovered.width == 0 || visible.overlaps(plate) || is_covered(window, visible)? {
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
