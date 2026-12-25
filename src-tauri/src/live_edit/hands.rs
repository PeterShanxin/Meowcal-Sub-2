//! What a drag does, from the first press until the result is saved.
//!
//! Everything here runs on the UI thread, which owns the windows. Moving a
//! window can call back into it, so the state is taken out of its cell for the
//! length of a change and a call that finds the cell empty does nothing.

use std::cell::RefCell;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use tauri::{AppHandle, Emitter};

use super::frame::{dragged, grab_at, plate_outline, region_frame, Grab};
use super::window::Layer;
use super::{Handle, Pointer, SharedPlate};
use crate::overlay_window::{self, PlacedPlate, PlatePin, Rect};
use crate::{capture_region, log_shell_event};

/// A press that moves less than this, in CSS pixels, is not a drag.
const THRESHOLD_CSS: f64 = 4.0;

thread_local! {
    static HANDS: RefCell<Option<Hands>> = const { RefCell::new(None) };
}

struct Hands {
    app: AppHandle,
    plate: SharedPlate,
    held: Arc<AtomicBool>,
    region: Layer,
    outline: Layer,
    /// What the windows show now: the region, and the plate unless it is empty.
    drawn: Option<(Rect, Option<Rect>)>,
    press: Option<Press>,
}

#[derive(Clone, Copy)]
struct Press {
    handle: Handle,
    at: (i32, i32),
    moving: bool,
    grab: Grab,
    /// The region or plate when it was pressed, and where the drag has it now.
    from: Rect,
    to: Rect,
    pin: Option<PlatePin>,
}

fn with_hands(change: impl FnOnce(&mut Hands) -> Result<(), String>) {
    let Some(mut hands) = HANDS.with(|cell| cell.take()) else {
        return;
    };
    if let Err(error) = change(&mut hands) {
        log_shell_event("live_edit.failed", serde_json::json!({ "error": error }));
    }
    HANDS.with(|cell| cell.replace(Some(hands)));
}

pub fn show(app: &AppHandle, plate: &SharedPlate, held: &Arc<AtomicBool>) -> Result<(), String> {
    if HANDS.with(|cell| cell.borrow().is_none()) {
        let hands = Hands {
            app: app.clone(),
            plate: Arc::clone(plate),
            held: Arc::clone(held),
            region: Layer::new(Handle::Region)?,
            outline: Layer::new(Handle::Plate)?,
            drawn: None,
            press: None,
        };
        HANDS.with(|cell| cell.replace(Some(hands)));
    }
    with_hands(|hands| {
        // A press may still become a drag, and a drag draws for itself.
        if hands.press.is_some() || hands.held.load(Ordering::SeqCst) {
            return Ok(());
        }
        hands.refresh()
    });
    Ok(())
}

pub fn hide() {
    // Not in the cell while its windows go, which reports the pointer as lost.
    let hands = HANDS.with(|cell| cell.take());
    if let Some(mut hands) = hands {
        // The page must not go on holding its line.
        let _ = hands.cancel();
    }
}

/// What the pointer would drag from here.
pub fn grab(handle: Handle, point: (i32, i32)) -> Grab {
    let mut grab = Grab::Move;
    with_hands(|hands| {
        grab = match hands.press {
            Some(press) => press.grab,
            None => hands.grab(handle, point)?,
        };
        Ok(())
    });
    grab
}

pub fn on_pointer(handle: Handle, pointer: Pointer, point: (i32, i32)) {
    with_hands(|hands| match pointer {
        Pointer::Down => hands.press(handle, point),
        Pointer::Moved => hands.drag(point),
        Pointer::Up => hands.release(),
        Pointer::Lost => hands.cancel(),
        Pointer::DoubleClick if handle == Handle::Plate => {
            capture_region::reset_plate(&hands.app, &hands.plate)
        }
        Pointer::DoubleClick => Ok(()),
    });
}

impl Hands {
    fn placed(&self) -> Result<PlacedPlate, String> {
        self.plate
            .lock()
            .map_err(|_| "plate lock poisoned")?
            .ok_or_else(|| "no subtitle plate to drag".to_string())
    }

    fn grab(&self, handle: Handle, point: (i32, i32)) -> Result<Grab, String> {
        let placed = self.placed()?;
        Ok(match handle {
            Handle::Region => grab_at(placed.anchor.region_rect(), placed.scale, point),
            Handle::Plate => Grab::Move,
        })
    }

    /// Draw around the region and the plate as they are, in front of the player.
    fn refresh(&mut self) -> Result<(), String> {
        let placed = self.placed()?;
        let region = placed.anchor.region_rect();
        let plate = (!placed.empty).then(|| placed.visible_rect());
        if self.drawn != Some((region, plate)) {
            overlay_window::raise(&self.app)?;
            self.draw_region(region, &placed)?;
            self.region.show();
            match plate {
                Some(plate) => {
                    self.draw_plate(plate, &placed)?;
                    self.outline.show();
                }
                None => self.outline.hide(),
            }
            self.drawn = Some((region, plate));
        }
        // A click brings a topmost player in front of them and of the plate.
        let monitor = placed.anchor.monitor_rect();
        let on_the_band = [
            (region.x + region.width / 4, region.y - 3),
            (region.x + region.width / 4, region.y + region.height + 2),
        ];
        let covered = on_the_band
            .into_iter()
            .find(|point| monitor.holds(*point))
            .is_some_and(|point| !self.region.is_at(point));
        if covered {
            overlay_window::raise(&self.app)?;
            self.region.raise();
            self.outline.raise();
        }
        Ok(())
    }

    fn draw_region(&self, region: Rect, placed: &PlacedPlate) -> Result<(), String> {
        let monitor = placed.anchor.monitor_rect();
        self.region
            .draw(&region_frame(region, monitor, placed.scale))
    }

    fn draw_plate(&self, plate: Rect, placed: &PlacedPlate) -> Result<(), String> {
        let monitor = placed.anchor.monitor_rect();
        self.outline
            .draw(&plate_outline(plate, monitor, placed.scale))
    }

    fn press(&mut self, handle: Handle, at: (i32, i32)) -> Result<(), String> {
        if self.held.load(Ordering::SeqCst) {
            return Ok(());
        }
        let placed = self.placed()?;
        let from = match handle {
            Handle::Region => placed.anchor.region_rect(),
            Handle::Plate => placed.visible_rect(),
        };
        self.press = Some(Press {
            handle,
            at,
            moving: false,
            grab: self.grab(handle, at)?,
            from,
            to: from,
            pin: placed.pin,
        });
        Ok(())
    }

    fn drag(&mut self, point: (i32, i32)) -> Result<(), String> {
        let Some(mut press) = self.press else {
            return Ok(());
        };
        let mut placed = self.placed()?;
        let by = (point.0 - press.at.0, point.1 - press.at.1);
        if !press.moving {
            let threshold = THRESHOLD_CSS * placed.scale;
            if f64::from(by.0.abs().max(by.1.abs())) < threshold {
                return Ok(());
            }
            press.moving = true;
            self.held.store(true, Ordering::SeqCst);
            if press.handle == Handle::Plate {
                self.tell_plate(true);
            }
        }
        let monitor = placed.anchor.monitor_rect();
        press.to = dragged(press.from, press.grab, by, monitor, placed.scale);
        self.press = Some(press);
        self.drawn = None;
        match press.handle {
            Handle::Region => self.draw_region(press.to, &placed),
            Handle::Plate => {
                placed.drag_to(press.to);
                self.move_plate(placed.pin)
            }
        }
    }

    fn release(&mut self) -> Result<(), String> {
        let Some(press) = self.press.take().filter(|press| press.moving) else {
            return Ok(());
        };
        match press.handle {
            Handle::Region => {
                let region = [press.to.x, press.to.y, press.to.width, press.to.height];
                let (app, plate) = (self.app.clone(), Arc::clone(&self.plate));
                let held = Arc::clone(&self.held);
                // The plate is about to move out from under it.
                self.outline.hide();
                tauri::async_runtime::spawn(async move {
                    // It is logged there, and the frame goes back to the region
                    // that is in use.
                    let _ = capture_region::change(&app, &plate, region).await;
                    held.store(false, Ordering::SeqCst);
                });
                Ok(())
            }
            Handle::Plate => {
                // Where it ended up, which is beside the region when it was let
                // go of on top of it.
                let mut placed = self.placed()?;
                placed.drag_to(placed.visible_rect());
                let moved = self.move_plate(placed.pin);
                self.tell_plate(false);
                self.held.store(false, Ordering::SeqCst);
                capture_region::save_pin(placed.pin);
                moved
            }
        }
    }

    /// Put things back as they were before the press.
    fn cancel(&mut self) -> Result<(), String> {
        let Some(press) = self.press.take().filter(|press| press.moving) else {
            return Ok(());
        };
        self.held.store(false, Ordering::SeqCst);
        match press.handle {
            Handle::Region => Ok(()),
            Handle::Plate => {
                self.tell_plate(false);
                self.move_plate(press.pin)
            }
        }
    }

    fn move_plate(&self, pin: Option<PlatePin>) -> Result<(), String> {
        let placed = {
            let mut slot = self.plate.lock().map_err(|_| "plate lock poisoned")?;
            let placed = slot.as_mut().ok_or("no subtitle plate to drag")?;
            placed.pin = pin;
            *placed
        };
        overlay_window::place(&self.app, &placed)?;
        self.draw_plate(placed.visible_rect(), &placed)
    }

    /// The page keeps its line until the viewer lets go of it.
    fn tell_plate(&self, held: bool) {
        let _ = self.app.emit_to("overlay", "plate-held", held);
    }
}
