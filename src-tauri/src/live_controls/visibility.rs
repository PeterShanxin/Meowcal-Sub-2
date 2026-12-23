//! When the live controls, or only a status, are on screen.

use std::time::{Duration, Instant};

use super::bounds::Part;
use super::{Request, STATUS_PEEK};
use crate::overlay_window::Rect;

/// A pointer crossing the plate on its way elsewhere does not open the controls.
const ARRIVE: Duration = Duration::from_millis(150);
/// Time to come back after slipping off the controls.
const LINGER: Duration = Duration::from_millis(500);
/// A pointer parked on the plate this long is not asking for the controls.
const IDLE: Duration = Duration::from_secs(3);

/// What the watcher reads on each poll.
pub struct Seen {
    pub pointer: Option<(i32, i32)>,
    pub focused: bool,
    pub request: Option<Request>,
    /// Physical pixels per CSS pixel on the monitor of the plate.
    pub scale: f64,
}

/// What is on screen beside the plate.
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
    pointer: Option<(i32, i32)>,
    moved_at: Option<Instant>,
    arrived_at: Option<Instant>,
    left_at: Option<Instant>,
    peek_until: Option<Instant>,
    /// The width of the status on screen, and when it goes.
    status: Option<(f64, Instant)>,
    held: bool,
    /// Unknown until the first poll, so the focus a session starts with is not
    /// taken for the viewer bringing the app forward.
    focused: Option<bool>,
}

impl Visibility {
    /// What should be on screen now, given that the controls go at `controls`.
    pub fn update(&mut self, now: Instant, seen: Seen, plate: Rect, controls: Rect) -> View {
        match seen.request {
            Some(Request::Peek(length)) => self.peek_until = Some(now + length),
            Some(Request::Status(width)) => {
                // A warning on screen covers the status, which then follows it.
                let from = self.peek_until.map_or(now, |until| until.max(now));
                self.status = Some((width, from + STATUS_PEEK));
            }
            Some(Request::Hold) => self.held = true,
            None => {}
        }
        let peeking = self.peek_until.is_some_and(|until| now < until);
        let status = self
            .status
            .filter(|(_, until)| now < *until)
            .map(|(width, _)| width);

        let pill =
            status.map(|width| Part::status(controls, plate, width * seen.scale).of(controls));
        let over = self.pointer_asks(now, seen.pointer, plate, pill, controls);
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
        self.open = self.held
            || peeking
            || (over && (self.open || since(self.arrived_at) >= Some(ARRIVE)))
            || (self.open && since(self.left_at).is_some_and(|gone| gone < LINGER));
        match status {
            _ if self.open => View::Controls,
            Some(width) => View::Status(width),
            None => View::Closed,
        }
    }

    fn pointer_asks(
        &mut self,
        now: Instant,
        pointer: Option<(i32, i32)>,
        plate: Rect,
        status: Option<Rect>,
        controls: Rect,
    ) -> bool {
        let previous = std::mem::replace(&mut self.pointer, pointer);
        let Some(point) = pointer else {
            return false;
        };
        if previous.is_some_and(|previous| previous != point) {
            self.moved_at = Some(now);
        }
        if self.open && controls.holds(point) {
            return true;
        }
        let area = if self.open {
            plate.union(controls)
        } else {
            plate
        };
        (area.holds(point) || status.is_some_and(|status| status.holds(point)))
            && self
                .moved_at
                .is_some_and(|moved| now.duration_since(moved) < IDLE)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const PLATE: Rect = Rect {
        x: 600,
        y: 800,
        width: 600,
        height: 70,
    };
    const CONTROLS: Rect = Rect {
        x: 710,
        y: 878,
        width: 384,
        height: 44,
    };
    const AWAY: (i32, i32) = (50, 50);
    const ON_PLATE: (i32, i32) = (900, 830);
    const ON_CONTROLS: (i32, i32) = (900, 900);

    struct Session {
        visibility: Visibility,
        now: Instant,
        pointer: (i32, i32),
        focused: bool,
    }

    impl Session {
        /// A session whose opening peek is over, with the player in front.
        fn new() -> Self {
            let mut session = Self {
                visibility: Visibility::default(),
                now: Instant::now(),
                pointer: AWAY,
                focused: false,
            };
            assert!(!session.after(0));
            session
        }

        fn ask(&mut self, millis: u64, request: Option<Request>) -> bool {
            self.view(millis, request) == View::Controls
        }

        fn view(&mut self, millis: u64, request: Option<Request>) -> View {
            self.now += Duration::from_millis(millis);
            let seen = Seen {
                pointer: Some(self.pointer),
                focused: self.focused,
                request,
                scale: 1.0,
            };
            self.visibility.update(self.now, seen, PLATE, CONTROLS)
        }

        fn after(&mut self, millis: u64) -> bool {
            self.ask(millis, None)
        }

        fn move_to(&mut self, pointer: (i32, i32)) -> bool {
            self.pointer = pointer;
            self.after(90)
        }

        fn open_from_the_plate(&mut self) {
            self.move_to(ON_PLATE);
            assert!(self.after(160));
        }
    }

    #[test]
    fn the_pointer_opens_them_from_the_plate_and_leaving_closes_them() {
        let mut session = Session::new();
        session.open_from_the_plate();
        assert!(session.move_to(ON_CONTROLS));
        assert!(session.move_to(AWAY));
        assert!(session.after(400));
        assert!(!session.after(200));
    }

    #[test]
    fn a_pointer_passing_over_the_plate_does_not_open_them() {
        let mut session = Session::new();
        assert!(!session.move_to(ON_PLATE));
        assert!(!session.move_to(AWAY));
        assert!(!session.after(500));
    }

    #[test]
    fn a_pointer_parked_on_the_plate_lets_them_close_until_it_moves() {
        let mut session = Session::new();
        session.open_from_the_plate();
        session.after(3000);
        assert!(!session.after(600));
        assert!(!session.after(5000));
        session.pointer.0 += 1;
        session.after(90);
        assert!(session.after(160));
    }

    #[test]
    fn a_pointer_resting_on_the_controls_keeps_them_open() {
        let mut session = Session::new();
        session.open_from_the_plate();
        session.move_to(ON_CONTROLS);
        assert!(session.after(20_000));
    }

    #[test]
    fn a_plate_appearing_under_a_still_pointer_does_not_open_them() {
        let mut session = Session::new();
        session.visibility = Visibility::default();
        session.pointer = ON_PLATE;
        assert!(!session.after(90));
        assert!(!session.after(1000));
    }

    #[test]
    fn a_peek_ends_by_itself() {
        let mut session = Session::new();
        assert!(session.ask(90, Some(Request::Peek(Duration::from_secs(4)))));
        assert!(session.after(3900));
        assert!(!session.after(200));
    }

    #[test]
    fn bringing_the_app_forward_holds_them_until_it_loses_focus() {
        let mut session = Session::new();
        session.focused = true;
        assert!(session.after(90));
        assert!(session.after(60_000));
        session.focused = false;
        assert!(!session.after(90));
    }

    #[test]
    fn asking_from_the_tray_holds_them_when_the_app_already_has_focus() {
        let mut session = Session::new();
        session.focused = true;
        session.after(90);
        session.visibility.held = false;
        assert!(!session.after(90));
        assert!(session.ask(90, Some(Request::Hold)));
        assert!(session.after(60_000));
        session.focused = false;
        assert!(!session.after(90));
    }

    #[test]
    fn clicking_a_control_does_not_hold_them_after_the_pointer_leaves() {
        let mut session = Session::new();
        session.open_from_the_plate();
        session.move_to(ON_CONTROLS);
        session.focused = true;
        assert!(session.after(90));
        session.move_to(AWAY);
        assert!(!session.after(600));
    }

    #[test]
    fn a_status_shows_alone_and_goes_by_itself() {
        let mut session = Session::new();
        let status = View::Status(200.0);
        assert_eq!(session.view(90, Some(Request::Status(200.0))), status);
        assert_eq!(session.view(2900, None), status);
        assert_eq!(session.view(200, None), View::Closed);
    }

    #[test]
    fn a_status_during_a_warning_shows_after_it() {
        let mut session = Session::new();
        assert!(session.ask(90, Some(Request::Peek(Duration::from_secs(8)))));
        assert!(session.ask(2000, Some(Request::Status(200.0))));
        assert_eq!(session.view(6100, None), View::Status(200.0));
        assert_eq!(session.view(3000, None), View::Closed);
    }

    #[test]
    fn the_pointer_opens_the_controls_from_a_status() {
        let mut session = Session::new();
        session.view(90, Some(Request::Status(200.0)));
        // Beside the status, where nothing is on screen.
        session.pointer = (CONTROLS.x + 10, 900);
        assert_eq!(session.view(400, None), View::Status(200.0));
        session.pointer = ON_CONTROLS;
        session.view(90, None);
        assert_eq!(session.view(160, None), View::Controls);
    }

    #[test]
    fn a_status_does_not_replace_open_controls() {
        let mut session = Session::new();
        session.open_from_the_plate();
        assert!(session.ask(90, Some(Request::Status(200.0))));
        session.move_to(AWAY);
        assert_eq!(session.view(600, None), View::Status(200.0));
    }

    #[test]
    fn focus_returning_during_a_peek_does_not_hold_them() {
        let mut session = Session::new();
        session.ask(90, Some(Request::Peek(Duration::from_secs(4))));
        session.focused = true;
        assert!(session.after(90));
        assert!(!session.after(4000));
    }
}
