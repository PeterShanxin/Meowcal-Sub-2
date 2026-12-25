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
/// The most height a panel takes, in CSS pixels. A longer one scrolls.
const PANEL_CSS: f64 = 236.0;
/// The height that shows the subtitle style without scrolling, in CSS pixels.
const PANEL_ROOM_CSS: f64 = 132.0;

/// Where the controls are, and the side of them their panels open on.
///
/// The window always takes the whole space, clipped to what is on screen. Opening
/// a panel then moves neither the window nor the button that was pressed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Place {
    pub bar: Rect,
    pub upward: bool,
    /// The most height a panel can take here.
    pub reach: i32,
}

impl Place {
    /// `bar` with its panels on the side that has more room.
    fn at(placed: &PlacedPlate, bar: Rect) -> Self {
        let (above, below) = (room(placed, bar, true), room(placed, bar, false));
        Self {
            bar,
            upward: above > below,
            reach: above.max(below),
        }
    }

    pub fn with_panel(self, height: i32) -> Rect {
        let height = height.clamp(0, self.reach);
        Rect {
            y: self.bar.y - if self.upward { height } else { 0 },
            height: self.bar.height + height,
            ..self.bar
        }
    }

    pub fn window(self) -> Rect {
        self.with_panel(self.reach)
    }

    fn shows_a_panel(self, placed: &PlacedPlate) -> bool {
        self.reach >= (PANEL_ROOM_CSS * placed.scale).round() as i32
    }

    /// The same place, next to a plate that has grown towards it.
    pub fn clear_of(self, placed: &PlacedPlate) -> Self {
        let gap = (GAP_CSS * placed.scale).round() as i32;
        let plate = placed.reserved_rect();
        if !self.bar.overlaps(plate.grown(gap - 1)) {
            return self;
        }
        let y = if self.upward {
            plate.y - gap - self.bar.height
        } else {
            plate.y + plate.height + gap
        };
        let bar = Rect { y, ..self.bar };
        let moved = Self {
            bar,
            upward: self.upward,
            reach: room(placed, bar, self.upward),
        };
        let fits = inside_the_edge(placed).contains(bar)
            && !bar.overlaps(placed.anchor.region_rect())
            && moved.shows_a_panel(placed);
        if fits {
            moved
        } else {
            self
        }
    }
}

/// How far a panel can open from `bar` before it meets the edge of the monitor,
/// the plate or the region.
fn room(placed: &PlacedPlate, bar: Rect, upward: bool) -> i32 {
    let scaled = |css: f64| (css * placed.scale).round() as i32;
    let within = inside_the_edge(placed);
    let bottom = bar.y + bar.height;
    let in_the_way = [
        (placed.anchor.region_rect(), scaled(BAND_CSS + GAP_CSS)),
        (placed.reserved_rect(), scaled(GAP_CSS)),
    ]
    .into_iter()
    .filter(|(it, _)| it.x < bar.x + bar.width && bar.x < it.x + it.width)
    .map(|(it, space)| it.grown(space));
    let free = if upward {
        let edge = in_the_way
            .filter(|it| it.y < bar.y)
            .map(|it| it.y + it.height)
            .fold(within.y, i32::max);
        bar.y - edge
    } else {
        let edge = in_the_way
            .filter(|it| it.y + it.height > bottom)
            .map(|it| it.y)
            .fold(within.y + within.height, i32::min);
        edge - bottom
    };
    free.clamp(0, scaled(PANEL_CSS))
}

/// What the pointer can reach on the monitor of the session.
#[derive(Clone, Copy, Debug)]
pub struct Spots {
    pub plate: Rect,
    /// The region and the space around it.
    pub near_region: Rect,
    /// The controls when they open next to the plate.
    pub by_plate: Place,
    /// The controls when the pointer came to the region. The same place, unless
    /// the viewer moved the plate somewhere else.
    pub by_region: Place,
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
/// when nothing else is left they cover the plate. A place where the panels fit
/// comes before one where they do not.
fn beside_plate(placed: &PlacedPlate) -> Place {
    let plate = placed.reserved_rect();
    let below = plate.y >= placed.anchor.region_rect().y;
    let places = around(placed, plate, below);
    first_free(placed, places)
        .filter(|place| place.shows_a_panel(placed))
        .or_else(|| beside_region(placed).filter(|place| place.shows_a_panel(placed)))
        .or_else(|| first_free(placed, places))
        .or_else(|| beside_region(placed))
        .unwrap_or_else(|| Place::at(placed, off_the_region(placed, places)))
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
fn beside_region(placed: &PlacedPlate) -> Option<Place> {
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
///
/// One with room for a panel comes before the others.
fn first_free(placed: &PlacedPlate, places: [Rect; 4]) -> Option<Place> {
    let within = inside_the_edge(placed);
    let plate = placed.reserved_rect();
    let region = placed.anchor.region_rect();
    let band = (BAND_CSS * placed.scale).round() as i32;
    [region.grown(band), region].into_iter().find_map(|region| {
        let free: Vec<Place> = places
            .into_iter()
            .filter(|at| within.contains(*at) && !at.overlaps(region) && !at.overlaps(plate))
            .map(|at| Place::at(placed, at))
            .collect();
        let roomy = free.iter().find(|place| place.shows_a_panel(placed));
        roomy.or(free.first()).copied()
    })
}

/// How much of the controls is on screen, measured from their left edge.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Part {
    pub left: i32,
    pub width: i32,
    /// The height of the panel next to the bar.
    pub panel: i32,
}

impl Part {
    pub fn whole(at: Place, panel: i32) -> Self {
        Self {
            left: 0,
            width: at.bar.width,
            panel: panel.clamp(0, at.reach),
        }
    }

    /// What a status this wide takes up. It stays as close to the middle of the
    /// plate as the controls do, also when they are beside it.
    pub fn status(at: Place, plate: Rect, width: f64) -> Self {
        let width = (width.round() as i32).clamp(0, at.bar.width);
        let centered = plate.x + (plate.width - width) / 2 - at.bar.x;
        Self {
            left: centered.clamp(0, at.bar.width - width),
            width,
            panel: 0,
        }
    }

    /// Nothing, at the middle of what was on screen.
    pub fn shut(self) -> Self {
        Self {
            left: self.left + self.width / 2,
            width: 0,
            ..self
        }
    }

    /// This far on the way from here to `to`.
    pub fn toward(self, to: Self, progress: f64) -> Self {
        let between = |from: i32, to: i32| from + (f64::from(to - from) * progress).round() as i32;
        Self {
            left: between(self.left, to.left),
            width: between(self.width, to.width),
            panel: between(self.panel, to.panel),
        }
    }

    pub fn of(self, at: Place) -> Rect {
        Rect {
            x: at.bar.x + self.left,
            width: self.width,
            ..at.with_panel(self.panel)
        }
    }
}

#[cfg(test)]
mod tests;
