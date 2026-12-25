//! Dragging the subtitle plate and the capture region while a session runs.
//!
//! Both can be dragged only while the live controls are open. The rest of the
//! time these windows do not exist, and every click belongs to the player.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use tauri::AppHandle;

use crate::overlay_window::PlacedPlate;

mod frame;
#[cfg(windows)]
mod hands;
#[cfg(windows)]
mod window;
pub use frame::BAND_CSS;
#[cfg(windows)]
use hands::{grab, on_pointer};

pub type SharedPlate = Arc<Mutex<Option<PlacedPlate>>>;

/// What can be dragged.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Handle {
    Region = 1,
    Plate,
}

/// What the pointer did on one of the windows.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Pointer {
    Down,
    Moved,
    Up,
    DoubleClick,
    /// Something else took the pointer in the middle of a drag.
    Lost,
}

#[derive(Clone, Default)]
pub struct LiveEdit {
    /// Set from the first movement of a drag until its result is on screen.
    held: Arc<AtomicBool>,
}

impl LiveEdit {
    pub fn is_held(&self) -> bool {
        self.held.load(Ordering::SeqCst)
    }

    /// Let the region and the plate be dragged. Runs on the UI thread, like `hide`.
    pub fn show(&self, app: &AppHandle, plate: &SharedPlate) -> Result<(), String> {
        #[cfg(windows)]
        hands::show(app, plate, &self.held)?;
        #[cfg(not(windows))]
        let _ = (app, plate);
        Ok(())
    }

    /// Give the plate and the space around the region back to the player.
    pub fn hide(&self) {
        #[cfg(windows)]
        hands::hide();
        self.held.store(false, Ordering::SeqCst);
    }
}
