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
/// The plate was moved away from this region.
const REGION: Rect = Rect {
    x: 600,
    y: 300,
    width: 600,
    height: 160,
};
const BY_REGION: Rect = Rect {
    x: 710,
    y: 240,
    width: 384,
    height: 44,
};
const fn place(bar: Rect) -> Place {
    Place {
        bar,
        upward: false,
        reach: 200,
    }
}
const SPOTS: Spots = Spots {
    plate: PLATE,
    near_region: REGION,
    by_plate: place(CONTROLS),
    by_region: place(BY_REGION),
};
const ON_REGION: (i32, i32) = (900, 380);
const AWAY: (i32, i32) = (50, 50);
const ON_PLATE: (i32, i32) = (900, 830);
const ON_CONTROLS: (i32, i32) = (900, 900);

struct Session {
    visibility: Visibility,
    now: Instant,
    pointer: (i32, i32),
    focused: bool,
    dragging: bool,
    panel: i32,
}

impl Session {
    /// A session whose opening peek is over, with the player in front.
    fn new() -> Self {
        let mut session = Self {
            visibility: Visibility::default(),
            now: Instant::now(),
            pointer: AWAY,
            focused: false,
            dragging: false,
            panel: 0,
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
            dragging: self.dragging,
            panel: self.panel,
        };
        self.visibility.update(self.now, seen, &SPOTS)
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
    assert!(session.after(1100));
    assert!(!session.after(200));
}

#[test]
fn the_pointer_opens_them_from_the_region() {
    let mut session = Session::new();
    session.move_to(ON_REGION);
    assert!(session.after(160));
    assert_eq!(session.visibility.controls(&SPOTS).bar, BY_REGION);
    assert!(session.move_to((900, 260)));
    assert!(session.after(20_000));
}

#[test]
fn open_controls_stay_put_when_the_pointer_goes_on_to_the_plate() {
    let mut session = Session::new();
    session.move_to(ON_REGION);
    session.after(160);
    assert!(session.move_to(ON_PLATE));
    assert_eq!(session.visibility.controls(&SPOTS).bar, BY_REGION);
}

#[test]
fn a_drag_hides_them_and_letting_go_brings_them_back() {
    let mut session = Session::new();
    session.open_from_the_plate();
    session.dragging = true;
    session.pointer = AWAY;
    assert!(!session.after(90));
    assert!(!session.after(10_000));
    assert!(session.visibility.is_open());
    session.dragging = false;
    assert!(session.after(90));
    assert!(!session.after(1300));
    assert!(!session.visibility.is_open());
}

#[test]
fn a_session_opens_with_them_and_does_not_repeat_the_status() {
    let mut session = Session::new();
    assert!(session.ask(90, Some(Request::Welcome(Duration::from_secs(4)))));
    assert!(session.ask(90, Some(Request::Status(200.0))));
    assert!(session.after(3800));
    assert_eq!(session.view(200, None), View::Closed);
}

#[test]
fn a_match_found_as_they_are_about_to_close_can_still_be_read() {
    let mut session = Session::new();
    session.ask(90, Some(Request::Welcome(Duration::from_secs(4))));
    assert!(session.ask(3800, Some(Request::Status(200.0))));
    assert!(session.after(2900));
    assert_eq!(session.view(200, None), View::Closed);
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
    assert!(!session.after(1300));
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
    assert!(!session.after(1300));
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
    assert_eq!(session.view(1300, None), View::Status(200.0));
}

#[test]
fn focus_returning_during_a_peek_does_not_hold_them() {
    let mut session = Session::new();
    session.ask(90, Some(Request::Peek(Duration::from_secs(4))));
    session.focused = true;
    assert!(session.after(90));
    assert!(!session.after(4000));
}

#[test]
fn an_open_panel_keeps_them_up_until_the_viewer_goes_back_to_the_player() {
    let mut session = Session::new();
    session.open_from_the_plate();
    session.move_to(ON_CONTROLS);
    session.focused = true;
    session.panel = 130;
    // The panel is under the pointer too.
    assert!(session.move_to((900, 1000)));
    session.move_to(AWAY);
    assert!(session.after(60_000));
    session.focused = false;
    assert!(!session.after(1300));
}

#[test]
fn a_panel_goes_away_with_a_drag() {
    let mut session = Session::new();
    session.open_from_the_plate();
    (session.focused, session.panel) = (true, 130);
    session.dragging = true;
    assert_eq!(session.view(90, None), View::Closed);
}
