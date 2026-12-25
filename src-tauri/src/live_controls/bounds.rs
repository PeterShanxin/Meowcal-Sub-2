//! Where the live controls go, given where the subtitle plate and region are.

use crate::live_edit::BAND_CSS;
use crate::overlay_window::{PlacedPlate, Rect};

const WIDTH_CSS: f64 = 620.0;
const HEIGHT_CSS: f64 = 44.0;
/// Space between the controls and what they are next to, in CSS pixels.
const GAP_CSS: f64 = 8.0;
/// Space kept between the controls and the edge of the monitor, in CSS pixels.
const EDGE_MARGIN_CSS: f64 = 8.0;
/// How near the region a pointer opens the controls, in CSS pixels.
const NEAR_CSS: f64 = 40.0;

/// What the pointer can reach on the monitor of the session.
#[derive(Clone, Copy, Debug)]
pub struct Spots {
    pub plate: Rect,
    /// The region and the space around it.
    pub near_region: Rect,
    /// The controls when they open next to the plate.
    pub by_plate: Rect,
    /// The controls when the pointer came to the region. The same place, unless
    /// the viewer moved the plate somewhere else.
    pub by_region: Rect,
}

impl Spots {
    pub fn of(placed: &PlacedPlate) -> Self {
        let scaled = |css: f64| (css * placed.scale).round() as i32;
        let near_region = placed.anchor.region_rect().grown(scaled(NEAR_CSS));
        let by_plate = beside_plate(placed);
        let together = near_region.overlaps(placed.reserved_rect());
        Self {
            plate: placed.visible_rect(),
            near_region,
            by_plate,
            by_region: if together {
                by_plate
            } else {
                beside_region(placed).unwrap_or(by_plate)
            },
        }
    }
}

/// On the side of the plate away from the capture region, or beside the plate
/// where that side has no room. Without room there they go beside the region, and
/// when nothing else is left they cover the plate.
fn beside_plate(placed: &PlacedPlate) -> Rect {
    let plate = placed.reserved_rect();
    let below = plate.y >= placed.anchor.region_rect().y;
    let places = around(placed, plate, below);
    first_free(placed, places)
        .or_else(|| beside_region(placed))
        .unwrap_or_else(|| off_the_region(placed, places))
}

/// Over the plate, or at the top or bottom of the screen. Only a region that
/// leaves no row free is covered.
fn off_the_region(placed: &PlacedPlate, places: [Rect; 4]) -> Rect {
    let within = inside_the_edge(placed);
    let level = places[0].kept_in(within);
    let top = Rect {
        y: within.y,
        ..level
    };
    let bottom = Rect {
        y: within.y + within.height - level.height,
        ..level
    };
    let region = placed.anchor.region_rect();
    places
        .map(|at| at.kept_in(within))
        .into_iter()
        .chain([top, bottom])
        .find(|at| !at.overlaps(region))
        .unwrap_or(level)
}

/// Above the region, clear of the player's own controls, or where there is room.
fn beside_region(placed: &PlacedPlate) -> Option<Rect> {
    let band = (BAND_CSS * placed.scale).round() as i32;
    let region = placed.anchor.region_rect().grown(band);
    first_free(placed, around(placed, region, false))
}

fn inside_the_edge(placed: &PlacedPlate) -> Rect {
    let margin = (EDGE_MARGIN_CSS * placed.scale).round() as i32;
    placed.anchor.monitor_rect().grown(-margin)
}

/// The places next to `target`, the best one first.
fn around(placed: &PlacedPlate, target: Rect, below_first: bool) -> [Rect; 4] {
    let scaled = |css: f64| (css * placed.scale).round() as i32;
    let monitor = placed.anchor.monitor_rect();
    let gap = scaled(GAP_CSS);
    let width = scaled(WIDTH_CSS).min(monitor.width);
    let height = scaled(HEIGHT_CSS).min(monitor.height);
    let level = Rect {
        x: target.x + (target.width - width) / 2,
        y: target.y + (target.height - height) / 2,
        width,
        height,
    }
    .kept_in(inside_the_edge(placed));
    let row = |y: i32| Rect { y, ..level };
    let column = |x: i32| Rect { x, ..level };
    let above = row(target.y - gap - height);
    let below = row(target.y + target.height + gap);
    let right = column(target.x + target.width + gap);
    let left = column(target.x - gap - width);
    if below_first {
        [below, right, left, above]
    } else {
        [above, right, left, below]
    }
}

/// The first of `places` that is on the monitor and off the plate and region.
///
/// The region is read from the screen, so controls over it would be read as
/// subtitles. The band it is dragged by stays free too where that is possible.
fn first_free(placed: &PlacedPlate, places: [Rect; 4]) -> Option<Rect> {
    let within = inside_the_edge(placed);
    let plate = placed.reserved_rect();
    let region = placed.anchor.region_rect();
    let band = (BAND_CSS * placed.scale).round() as i32;
    [region.grown(band), region].into_iter().find_map(|region| {
        places
            .into_iter()
            .find(|at| within.contains(*at) && !at.overlaps(region) && !at.overlaps(plate))
    })
}

/// How much of the controls is on screen, measured from their left edge.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Part {
    pub left: i32,
    pub width: i32,
}

impl Part {
    pub fn whole(controls: Rect) -> Self {
        Self {
            left: 0,
            width: controls.width,
        }
    }

    /// What a status this wide takes up. It stays as close to the middle of the
    /// plate as the controls do, also when they are beside it.
    pub fn status(controls: Rect, plate: Rect, width: f64) -> Self {
        let width = (width.round() as i32).clamp(0, controls.width);
        let centered = plate.x + (plate.width - width) / 2 - controls.x;
        Self {
            left: centered.clamp(0, controls.width - width),
            width,
        }
    }

    /// Nothing, at the middle of what was on screen.
    pub fn shut(self) -> Self {
        Self {
            left: self.left + self.width / 2,
            width: 0,
        }
    }

    /// This far on the way from here to `to`.
    pub fn toward(self, to: Self, progress: f64) -> Self {
        let between = |from: i32, to: i32| from + (f64::from(to - from) * progress).round() as i32;
        Self {
            left: between(self.left, to.left),
            width: between(self.width, to.width),
        }
    }

    pub fn of(self, controls: Rect) -> Rect {
        Rect {
            x: controls.x + self.left,
            width: self.width,
            ..controls
        }
    }
}

#[cfg(test)]
mod tests {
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
        let (plate, at) = (placed.visible_rect(), beside_plate(&placed));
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
        let (plate, at) = (placed.visible_rect(), beside_plate(&placed));
        assert_eq!(at.y + at.height, plate.y - 8);
    }

    #[test]
    fn open_beside_a_plate_at_the_edge_of_the_screen() {
        let placed = placed([500, 890, 920, 90], 600.0);
        let (plate, at) = (placed.visible_rect(), beside_plate(&placed));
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
        assert_eq!(gap([500, 890, 920, 90], 600.0).0, 8);
        assert_eq!(gap([1000, 890, 900, 90], 880.0).1, 8);
        let below = placed([500, 700, 920, 90], 600.0);
        let (plate, at) = (below.visible_rect(), beside_plate(&below));
        let status = Part::status(at, plate, 160.0).of(at);
        assert_eq!(status.x + 80, plate.x + plate.width / 2);
    }

    #[test]
    fn open_left_of_a_plate_in_the_bottom_right_corner() {
        let placed = placed([1000, 890, 900, 90], 880.0);
        let (plate, at) = (placed.visible_rect(), beside_plate(&placed));
        assert_eq!(at.x + at.width, plate.x - 8);
    }

    #[test]
    fn stay_off_the_region_when_the_plate_leaves_no_room() {
        let placed = placed([100, 890, 1700, 90], 1700.0);
        let at = beside_plate(&placed);
        assert!(at.y + at.height <= 1080);
        assert!(!at.overlaps(placed.anchor.region_rect()));
    }

    #[test]
    fn scale_and_stay_on_the_monitor_of_the_plate() {
        let mut placed = placed([-1500, 400, 600, 80], 500.0);
        placed.anchor.monitor_position = (-1920, 0);
        placed.scale = 1.5;
        let at = beside_plate(&placed);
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
        assert_eq!(spots.by_plate.y, 100 - 8 - 44);
        assert_eq!(spots.by_region.y + 44, 700 - 10 - 8);
        assert!(!spots.by_region.overlaps(region.grown(10)));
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
        for controls in [spots.by_plate, spots.by_region] {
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
                    for controls in [spots.by_plate, spots.by_region] {
                        assert!(!controls.overlaps(region), "controls at {x},{y}");
                        assert!(!controls.overlaps(spots.plate), "controls at {x},{y}");
                    }
                }
            }
        }
    }
}
