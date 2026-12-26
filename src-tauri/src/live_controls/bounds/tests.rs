use super::*;
use crate::overlay_window::OverlayAnchor;

fn placed(region: [i32; 4], width_css: f64) -> PlacedPlate {
    PlacedPlate {
        anchor: OverlayAnchor {
            region,
            monitor_position: (0, 0),
            monitor_size: (1920, 1080),
        },
        scale: 1.0,
        width_css,
        height_css: 70.0,
        tallest_css: 70.0,
        pin: None,
        recorded: false,
        empty: false,
    }
}

fn pinned(region: [i32; 4], x: i32, y: i32) -> PlacedPlate {
    let mut placed = placed(region, 600.0);
    placed.drag_to(Rect {
        x,
        y,
        width: 600,
        height: 70,
    });
    placed
}

#[test]
fn open_below_a_plate_that_sits_below_the_region() {
    let placed = placed([500, 700, 920, 90], 600.0);
    let (plate, at) = (placed.visible_rect(), beside_plate(&placed).bar);
    assert_eq!(at.y, plate.y + plate.height + 8);
    assert_eq!(at.x + at.width / 2, plate.x + plate.width / 2);
}

#[test]
fn stay_put_when_a_line_is_shorter_than_an_earlier_one() {
    let mut placed = placed([500, 700, 920, 90], 600.0);
    placed.fit(600.0, 106.0);
    let beside_two_rows = beside_plate(&placed);
    placed.fit(600.0, 70.0);
    assert_eq!(beside_plate(&placed), beside_two_rows);
}

#[test]
fn open_above_a_plate_that_sits_above_the_region() {
    let placed = placed([500, 970, 920, 100], 600.0);
    let (plate, at) = (placed.visible_rect(), beside_plate(&placed).bar);
    assert_eq!(at.y + at.height, plate.y - 8);
}

#[test]
fn open_beside_a_plate_at_the_edge_of_the_screen() {
    let placed = placed([700, 890, 520, 90], 520.0);
    let (plate, at) = (placed.visible_rect(), beside_plate(&placed).bar);
    assert_eq!(at.x, plate.x + plate.width + 8);
    assert!(!at.overlaps(placed.anchor.region_rect()));
}

#[test]
fn a_status_stays_next_to_the_plate_wherever_the_controls_go() {
    let gap = |region: [i32; 4], width_css: f64| {
        let placed = placed(region, width_css);
        let (plate, at) = (placed.visible_rect(), beside_plate(&placed));
        let status = Part::status(at, plate, 160.0).of(at);
        assert!(!status.overlaps(plate));
        (status.x - plate.x - plate.width, plate.x - status.x - 160)
    };
    assert_eq!(gap([700, 890, 520, 90], 520.0).0, 8);
    assert_eq!(gap([1380, 890, 520, 90], 520.0).1, 8);
    let below = placed([500, 700, 920, 90], 600.0);
    let (plate, at) = (below.visible_rect(), beside_plate(&below));
    let status = Part::status(at, plate, 160.0).of(at);
    assert_eq!(status.x + 80, plate.x + plate.width / 2);
}

#[test]
fn open_left_of_a_plate_in_the_bottom_right_corner() {
    let placed = placed([1380, 890, 520, 90], 520.0);
    let (plate, at) = (placed.visible_rect(), beside_plate(&placed).bar);
    assert_eq!(at.x + at.width, plate.x - 8);
}

#[test]
fn stay_off_the_region_when_the_plate_leaves_no_room() {
    let placed = placed([100, 890, 1700, 90], 1700.0);
    let at = beside_plate(&placed).bar;
    assert!(at.y + at.height <= 1080);
    assert!(!at.overlaps(placed.anchor.region_rect()));
}

#[test]
fn scale_and_stay_on_the_monitor_of_the_plate() {
    let mut placed = placed([-1500, 400, 600, 80], 500.0);
    placed.anchor.monitor_position = (-1920, 0);
    placed.scale = 1.5;
    let at = beside_plate(&placed).bar;
    assert_eq!((at.width, at.height), (930, 66));
    assert!(at.x >= -1920 && at.x + at.width <= 0);
}

#[test]
fn open_by_the_region_when_the_plate_was_moved_away() {
    let spots = Spots::of(&pinned([500, 700, 920, 90], 100, 100));
    let region = Rect {
        x: 500,
        y: 700,
        width: 920,
        height: 90,
    };
    // There is no room for a panel above this plate.
    assert_eq!(spots.by_plate.bar.x, 100 + 600 + 8);
    assert_eq!(spots.by_region.bar.y + 44, 700 - 10 - 8);
    assert!(!spots.by_region.window().overlaps(region.grown(10)));
}

#[test]
fn stay_off_a_wide_region_next_to_a_narrow_plate() {
    let mut placed = placed([0, 400, 1400, 300], 200.0);
    placed.drag_to(Rect {
        x: 1500,
        y: 500,
        width: 200,
        height: 70,
    });
    let spots = Spots::of(&placed);
    for controls in [spots.by_plate.window(), spots.by_region.window()] {
        assert!(!controls.overlaps(placed.anchor.region_rect()));
        assert!(!controls.overlaps(spots.plate));
    }
}

#[test]
fn open_in_one_place_while_the_plate_is_next_to_the_region() {
    let spots = Spots::of(&placed([500, 700, 920, 90], 600.0));
    assert_eq!(spots.by_plate, spots.by_region);
}

#[test]
fn stay_off_the_region_wherever_the_plate_is_put() {
    for region in [[500, 700, 920, 90], [40, 960, 1800, 100]] {
        for x in (0..1320).step_by(60) {
            for y in (0..1010).step_by(30) {
                let placed = pinned(region, x, y);
                let spots = Spots::of(&placed);
                let region = placed.anchor.region_rect();
                assert!(!spots.plate.overlaps(region), "plate at {x},{y}");
                for controls in [spots.by_plate.window(), spots.by_region.window()] {
                    assert!(!controls.overlaps(region), "controls at {x},{y}");
                    assert!(!controls.overlaps(spots.plate), "controls at {x},{y}");
                }
            }
        }
    }
}

#[test]
fn a_panel_opens_away_from_the_plate_and_leaves_the_bar_in_place() {
    for (region, upward) in [([500, 500, 920, 90], false), ([500, 970, 920, 100], true)] {
        let placed = placed(region, 600.0);
        let at = beside_plate(&placed);
        assert_eq!(at.upward, upward);
        let open = at.with_panel(130);
        assert_eq!(open.height, 44 + 130);
        assert!(open.contains(at.bar));
        assert!(!open.overlaps(placed.reserved_rect()));
    }
}

#[test]
fn open_above_the_region_when_the_plate_is_under_it_at_the_bottom() {
    let placed = placed([500, 890, 920, 90], 600.0);
    let at = beside_plate(&placed);
    assert_eq!(at.bar.y + at.bar.height, 890 - 10 - 8);
    assert!(at.upward);
}

#[test]
fn go_where_a_panel_fits_when_there_is_no_room_for_one_below_the_plate() {
    // Below this plate there is room for the bar alone.
    let placed = placed([500, 830, 920, 80], 600.0);
    let at = beside_plate(&placed);
    assert!(at.reach >= 132);
    assert!(!at.window().overlaps(placed.anchor.region_rect()));
    assert!(!at.window().overlaps(placed.reserved_rect()));
}

#[test]
fn step_back_from_a_plate_whose_text_grows() {
    let mut placed = placed([500, 500, 920, 90], 600.0);
    let at = beside_plate(&placed);
    assert_eq!(at.clear_of(&placed), at);
    placed.fit(600.0, 110.0);
    let moved = at.clear_of(&placed);
    assert_eq!(moved.bar.y, at.bar.y + 40);
    assert_eq!(moved.bar.x, at.bar.x);
}

/// Moving down does not help next to a plate. The places are worked out again.
#[test]
fn beside_a_plate_that_grows_wider_there_is_a_place_clear_of_it() {
    let mut placed = placed([660, 780, 600, 70], 400.0);
    let at = beside_plate(&placed);
    assert_eq!(at.bar.x, placed.visible_rect().x + 400 + 8);
    placed.fit(592.0, 103.0);
    assert!(at.clear_of(&placed).bar.overlaps(placed.visible_rect()));
    assert!(!beside_plate(&placed)
        .window()
        .overlaps(placed.visible_rect()));
}

#[test]
fn a_panel_scales_and_never_leaves_the_monitor() {
    for scale in [1.0, 1.25, 1.75, 2.0] {
        for y in (0..1000).step_by(20) {
            let mut placed = placed([500, y, 920, 80], 600.0);
            placed.scale = scale;
            let at = beside_plate(&placed);
            let monitor = placed.anchor.monitor_rect();
            assert!(monitor.contains(at.window()), "{scale} at {y}");
            assert!(
                !at.window().overlaps(placed.anchor.region_rect()),
                "{scale} at {y}"
            );
        }
    }
}
