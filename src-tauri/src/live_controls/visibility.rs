//! When the live controls, or only a status, are on screen.

use std::time::{Duration, Instant};

use super::bounds::{Part, Place, Spots};
use super::{Request, STATUS_PEEK};
use crate::overlay_window::Rect;

/// A pointer crossing on its way elsewhere does not open the controls.
const ARRIVE: Duration = Duration::from_millis(150);
/// Time to come back after slipping off the controls.
const LINGER: Duration = Duration::from_millis(1200);
/// A pointer parked on the plate or by the region this long is not asking for the controls.
const IDLE: Duration = Duration::from_secs(3);

/// What the watcher reads on each poll.
pub struct Seen {
    pub pointer: Option<(i32, i32)>,
    pub focused: bool,
    pub request: Option<Request>,
    /// The viewer is dragging the plate or the region.
    pub dragging: bool,
    /// The height of the open panel in physical pixels, or zero.
    pub panel: i32,
    /// Physical pixels per CSS pixel on the monitor of the plate.
    pub scale: f64,
}

/// What is on screen of the studio window.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum View {
    Closed,
    /// Only the status, this wide in CSS pixels.
    Status(f64),
    Controls,
}

impl View {
    /// What the page calls it.
    pub fn name(self) -> &'static str {
        match self {
            Self::Closed => "closed",
            Self::Status(_) => "status",
            Self::Controls => "controls",
        }
    }
}

#[derive(Default)]
pub struct Visibility {
    open: bool,
    /// The pointer opened them from the region rather than from the plate.
    by_region: bool,
    pointer: Option<(i32, i32)>,
    moved_at: Option<Instant>,
    arrived_at: Option<Instant>,
    left_at: Option<Instant>,
    peek_until: Option<Instant>,
    /// When the look at the controls that opens a session ends.
    welcome_until: Option<Instant>,
    /// The width of the status on screen, and when it goes.
    status: Option<(f64, Instant)>,
    held: bool,
    /// Unknown until the first poll, so the focus a session starts with is not
    /// taken for the viewer bringing the app forward.
    focused: Option<bool>,
}

impl Visibility {
    /// Whether the plate and the region can be dragged, which is while the
    /// controls are open and while they are out of the way of a drag.
    pub fn is_open(&self) -> bool {
        self.open
    }

    /// Where the controls are, or would be.
    pub fn controls(&self, spots: &Spots) -> Place {
        if self.by_region {
            spots.by_region
        } else {
            spots.by_plate
        }
    }

    /// Start over, as when the capture selector covers the screen.
    pub fn close(&mut self) {
        *self = Self {
            pointer: self.pointer,
            focused: self.focused,
            ..Self::default()
        };
    }

    /// What should be on screen now.
    pub fn update(&mut self, now: Instant, seen: Seen, spots: &Spots) -> View {
        match seen.request {
            Some(Request::Welcome(length)) => self.welcome_until = Some(now + length),
            Some(Request::Peek(length)) => self.peek_until = Some(now + length),
            // The controls say the same as the status. They stay for a change.
            Some(Request::Status(_)) if self.welcome_until.is_some_and(|until| now < until) => {
                self.welcome_until = self.welcome_until.max(Some(now + STATUS_PEEK));
            }
            Some(Request::Status(width)) => {
                // A warning on screen covers the status, which then follows it.
                let from = self.peek_until.map_or(now, |until| until.max(now));
                self.status = Some((width, from + STATUS_PEEK));
            }
            Some(Request::Hold) => self.held = true,
            None => {}
        }
        if seen.dragging {
            self.moved_at = Some(now);
            self.left_at = Some(now);
            return View::Closed;
        }
        let peeking = [self.peek_until, self.welcome_until]
            .into_iter()
            .flatten()
            .any(|until| now < until);
        let status = self
            .status
            .filter(|(_, until)| now < *until)
            .map(|(width, _)| width);

        let pill = status.map(|width| {
            Part::status(spots.by_plate, spots.plate, width * seen.scale).of(spots.by_plate)
        });
        let over = self.pointer_asks(now, &seen, pill, spots);
        let left = self.arrived_at.is_some() && !over;
        if over {
            self.arrived_at.get_or_insert(now);
        } else if self.arrived_at.take().is_some() {
            self.left_at = Some(now);
        }

        let was_focused = self.focused.replace(seen.focused);
        let came_forward = was_focused == Some(false) && seen.focused;
        if came_forward && !peeking && status.is_none() && !over {
            self.held = true;
        }
        if left || (was_focused == Some(true) && !seen.focused) {
            self.held = false;
        }

        let since = |at: Option<Instant>| at.map(|at| now.duration_since(at));
        let was_open = self.open;
        self.open = self.held
            || peeking
            || (over && (self.open || since(self.arrived_at) >= Some(ARRIVE)))
            || (self.open && since(self.left_at).is_some_and(|gone| gone < LINGER))
            // The viewer is choosing something, and looks at the plate for it.
            || (self.open && seen.panel > 0 && seen.focused);
        if !was_open {
            // From here on they stay put, also when the pointer goes to the other.
            self.by_region = over
                && seen.pointer.is_some_and(|point| {
                    spots.near_region.holds(point) && !spots.plate.holds(point)
                });
        }
        match status {
            _ if self.open => View::Controls,
            Some(width) => View::Status(width),
            None => View::Closed,
        }
    }

    fn pointer_asks(
        &mut self,
        now: Instant,
        seen: &Seen,
        status: Option<Rect>,
        spots: &Spots,
    ) -> bool {
        let previous = std::mem::replace(&mut self.pointer, seen.pointer);
        let Some(point) = seen.pointer else {
            return false;
        };
        if previous.is_some_and(|previous| previous != point) {
            self.moved_at = Some(now);
        }
        let controls = self.controls(spots).with_panel(seen.panel);
        if self.open && controls.holds(point) {
            return true;
        }
        let next_to = if self.by_region {
            spots.near_region
        } else {
            spots.plate
        };
        // Includes the gap the pointer crosses on its way to the controls.
        let on_the_way = self.open && next_to.union(controls).holds(point);
        (on_the_way
            || spots.plate.holds(point)
            || spots.near_region.holds(point)
            || status.is_some_and(|status| status.holds(point)))
            && self
                .moved_at
                .is_some_and(|moved| now.duration_since(moved) < IDLE)
    }
}

#[cfg(test)]
mod tests;
