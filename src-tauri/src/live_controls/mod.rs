//! The live controls: what the studio window is while a session runs.
//!
//! The window is clipped to nothing at rest, so the subtitle plate is all that
//! is on screen. The controls open when the pointer moves over the plate or near
//! the capture region, when the viewer brings the app forward, and for a moment
//! when a session starts or reports a warning. While they are open the plate and
//! the region can be dragged. The subtitle style and the language are changed in a
//! panel that opens next to them. When a session finds or loses its place in the
//! subtitle file, a narrower pill beside the plate says so.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Manager, WebviewWindow, WindowEvent};

use tokio::sync::Notify;

use crate::live_edit::{LiveEdit, SharedPlate};
use crate::overlay_window::cursor_position;

mod apply;
mod bounds;
mod studio;
mod visibility;
mod window;
use apply::{animate, edit_in_place, keep_in_place, Near};
use bounds::{Part, Place, Spots};
pub use studio::{give_back, take_over, StudioBounds};
use visibility::{Seen, View, Visibility};
use window::{button_is_down, clip};

/// How long the controls stay up after the capture selector closes.
pub const RESELECT_PEEK: Duration = Duration::from_secs(4);
/// How long they stay up on their own to show a new warning.
pub const WARNING_PEEK: Duration = Duration::from_secs(8);

/// How long they show at the start of a session, with what can be dragged.
const WELCOME_PEEK: Duration = Duration::from_secs(4);
/// Time to read one short status.
const STATUS_PEEK: Duration = Duration::from_secs(3);
const POLL: Duration = Duration::from_millis(90);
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
    /// The height of the open panel in CSS pixels, or zero.
    panel: Arc<Mutex<f64>>,
    /// Ends the wait for the next poll, so that a click is answered at once.
    wake: Arc<Notify>,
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

    /// Open a panel this high next to the controls, or close it.
    pub fn set_panel(&self, height_css: f64) {
        if let Ok(mut panel) = self.panel.lock() {
            *panel = height_css.max(0.0);
        }
        self.wake.notify_one();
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
        self.set_panel(0.0);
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
        clip(window, None)?;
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
    let mut shown: Option<Place> = None;
    let mut view = View::Closed;
    let mut uncovered = Part::default();
    let mut editing = false;
    while controls.is_current(ticket) {
        let placed = plate.lock().ok().and_then(|plate| *plate);
        if let (Some(placed), Some(window)) = (placed, app.get_webview_window("main")) {
            let pointer = cursor_position();
            let panel_css = controls.panel.lock().map_or(0.0, |panel| *panel);
            let panel = (panel_css * placed.scale).round() as i32;
            let mut spots = Spots::of(&placed);
            // They follow a plate that changes size, except out from under the
            // pointer or while a panel is open. A panel the plate has grown under
            // moves too, but never away from a slider that is being dragged.
            if let Some(at) = shown.filter(|at| {
                panel > 0 || pointer.is_some_and(|point| uncovered.of(*at).holds(point))
            }) {
                let at = if panel > 0 { at.clear_of(&placed) } else { at };
                if panel == 0 || !at.bar.overlaps(spots.plate) || button_is_down() {
                    (spots.by_plate, spots.by_region) = (at, at);
                }
            }
            let seen = Seen {
                pointer,
                focused: window.is_focused().unwrap_or(false),
                scale: placed.scale,
                dragging: controls.edit.is_held(),
                panel,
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
                View::Controls => Part::whole(at, panel),
            };
            if view == View::Closed {
                uncovered = part.shut();
            }
            let moved = shown != Some(at);
            if next != View::Closed {
                let region = placed.anchor.region_rect();
                let widest = Part {
                    panel: part.panel.max(uncovered.panel),
                    ..Part::whole(at, 0)
                };
                let near = Near {
                    plate: spots.plate,
                    region,
                    reach: widest.of(at),
                    recorded: placed.recorded,
                };
                keep_in_place(&app, &controls, ticket, at, near, uncovered);
                shown = Some(at);
            }
            if (next, part) != (view, uncovered) || (moved && next != View::Closed) {
                let css = |pixels: i32| f64::from(pixels) / placed.scale;
                let shape = serde_json::json!({
                    "view": next.name(),
                    "leftCss": css(part.left),
                    "upward": at.upward,
                    "panelCss": css(at.reach),
                });
                let _ = app.emit("live-controls-view", shape);
                if next != View::Closed && part != uncovered {
                    tokio::time::sleep(DRAW).await;
                }
            }
            if part != uncovered {
                let at = if next == View::Closed {
                    shown
                } else {
                    Some(at)
                };
                if let Some(at) = at {
                    animate(&app, &controls, ticket, at, (uncovered, part)).await;
                }
            }
            if next == View::Closed {
                shown = None;
                // The page closes its panel when it hears that they are gone.
                if view != View::Closed {
                    controls.set_panel(0.0);
                }
            }
            (view, uncovered) = (next, part);
        }
        let _ = tokio::time::timeout(POLL, controls.wake.notified()).await;
    }
}
