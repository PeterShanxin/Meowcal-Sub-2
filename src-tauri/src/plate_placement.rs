//! Where the subtitle plate goes, and how big it is.

use tauri::{PhysicalPosition, PhysicalSize};

#[path = "plate_pin.rs"]
mod plate_pin;
pub use plate_pin::PlatePin;

/// Distance between the capture region and the plate, in CSS pixels.
const GAP_CSS: f64 = 12.0;
/// Space kept between the plate and the edge of the monitor, in CSS pixels.
const EDGE_MARGIN_CSS: f64 = 8.0;
/// Room for two lines at the default font size, until the page measures itself.
const DEFAULT_HEIGHT_CSS: f64 = 116.0;
/// A plate narrower than this wraps short dialogue onto several lines.
const MIN_WIDTH_CSS: f64 = 480.0;
/// The widest the plate may grow, as a fraction of the monitor.
const MAX_WIDTH_FRACTION: f64 = 0.9;

/// The capture region and the monitor it sits on, in physical pixels.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct OverlayAnchor {
    pub region: [i32; 4],
    pub monitor_position: (i32, i32),
    pub monitor_size: (u32, u32),
}

impl OverlayAnchor {
    pub fn region_rect(&self) -> Rect {
        let [x, y, width, height] = self.region;
        Rect {
            x,
            y,
            width,
            height,
        }
    }

    pub fn monitor_rect(&self) -> Rect {
        Rect {
            x: self.monitor_position.0,
            y: self.monitor_position.1,
            width: self.monitor_size.0 as i32,
            height: self.monitor_size.1 as i32,
        }
    }
}

/// A rectangle on the desktop, in physical pixels.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
}

impl Rect {
    pub fn holds(self, (x, y): (i32, i32)) -> bool {
        x >= self.x && x < self.x + self.width && y >= self.y && y < self.y + self.height
    }

    pub fn overlaps(self, other: Self) -> bool {
        self.x < other.x + other.width
            && other.x < self.x + self.width
            && self.y < other.y + other.height
            && other.y < self.y + self.height
    }

    /// The smallest rectangle around both, which includes the gap between them.
    pub fn union(self, other: Self) -> Self {
        let (x, y) = (self.x.min(other.x), self.y.min(other.y));
        Self {
            x,
            y,
            width: (self.x + self.width).max(other.x + other.width) - x,
            height: (self.y + self.height).max(other.y + other.height) - y,
        }
    }
}

/// The plate of the running session, and the size its page last measured.
#[derive(Clone, Copy, Debug)]
pub struct PlacedPlate {
    pub anchor: OverlayAnchor,
    pub scale: f64,
    pub width_css: f64,
    pub height_css: f64,
    /// The most height any line has needed since the plate was placed.
    pub tallest_css: f64,
    /// Where the viewer put it. Without one it goes beside the region.
    pub pin: Option<PlatePin>,
    /// The viewer wants our windows in recordings and streams.
    pub recorded: bool,
    /// Between lines the plate keeps its place, with nothing drawn on it.
    pub empty: bool,
}

impl PlacedPlate {
    pub fn new(anchor: OverlayAnchor, scale: f64, pin: Option<PlatePin>, recorded: bool) -> Self {
        Self {
            anchor,
            scale,
            width_css: MIN_WIDTH_CSS,
            height_css: DEFAULT_HEIGHT_CSS,
            tallest_css: 0.0,
            pin,
            recorded,
            empty: true,
        }
    }

    /// The same plate for another region. Its line has not changed, so neither
    /// has the size its page measured.
    pub fn moved_to(self, (anchor, scale): (OverlayAnchor, f64)) -> Self {
        Self {
            anchor,
            scale,
            ..self
        }
    }

    /// Pin the plate at `to`, which a pointer dragged it to.
    pub fn drag_to(&mut self, to: Rect) {
        let monitor = self.anchor.monitor_rect();
        let region = self.anchor.region_rect();
        self.pin = Some(PlatePin::hold(to.kept_in(monitor), region, monitor));
    }

    pub fn fit(&mut self, width_css: f64, height_css: f64) {
        self.empty = false;
        self.width_css = width_css;
        self.height_css = height_css;
        self.tallest_css = self.tallest_css.max(height_css);
    }

    /// The part of the plate window the viewer sees. The window is as wide as
    /// the region and transparent on both sides of a short line.
    pub fn visible_rect(&self) -> Rect {
        self.rect_for(self.height_css)
    }

    /// The room to leave for the plate, so what sits next to it stays put while
    /// lines of one and two rows alternate.
    pub fn reserved_rect(&self) -> Rect {
        self.rect_for(self.height_css.max(self.tallest_css))
    }

    fn rect_for(&self, height_css: f64) -> Rect {
        let (position, size) = plate_bounds(self.anchor, self.scale, height_css);
        let window_width = size.width as i32;
        let width = ((self.width_css * self.scale).round() as i32).clamp(1, window_width);
        let beside_the_region = Rect {
            x: position.x + (window_width - width) / 2,
            y: position.y,
            width,
            height: size.height as i32,
        };
        let scaled = |css: f64| (css * self.scale).round() as i32;
        let monitor = self.anchor.monitor_rect();
        self.pin
            .and_then(|pin| {
                pin.place(
                    (width, size.height as i32),
                    self.anchor.region_rect(),
                    scaled(GAP_CSS),
                    monitor.grown(-scaled(EDGE_MARGIN_CSS)),
                    monitor,
                )
            })
            .unwrap_or(beside_the_region)
    }

    /// The window around the plate. A pinned plate near the side of the screen
    /// has part of this off it, which is transparent either way.
    pub fn window_rect(&self) -> Rect {
        let (_, size) = plate_bounds(self.anchor, self.scale, self.height_css);
        let plate = self.visible_rect();
        let width = size.width as i32;
        Rect {
            x: plate.x - (width - plate.width) / 2,
            width,
            ..plate
        }
    }
}

/// Where the plate goes, given the room its content needs.
///
/// Below the capture region when the monitor has room for it, above when it does
/// not: the region is where the burned-in subtitles are, so the plate has to
/// clear it either way.
pub fn plate_bounds(
    anchor: OverlayAnchor,
    scale: f64,
    height_css: f64,
) -> (PhysicalPosition<i32>, PhysicalSize<u32>) {
    let [region_x, region_y, region_w, region_h] = anchor.region;
    let (monitor_x, monitor_y) = anchor.monitor_position;
    let (monitor_w, monitor_h) = anchor.monitor_size;

    let gap = (GAP_CSS * scale).round() as i32;
    let margin = (EDGE_MARGIN_CSS * scale).round() as i32;
    let height = (height_css * scale).round().max(1.0) as i32;

    let max_width = (monitor_w as f64 * MAX_WIDTH_FRACTION).round() as i32;
    let min_width = ((MIN_WIDTH_CSS * scale).round() as i32).min(max_width);
    let width = region_w.clamp(min_width, max_width);

    let monitor_right = monitor_x + monitor_w as i32;
    let monitor_bottom = monitor_y + monitor_h as i32;
    let centered_x = region_x + (region_w - width) / 2;
    let x = centered_x.clamp(
        monitor_x + margin,
        (monitor_right - width - margin).max(monitor_x),
    );

    let below = region_y + region_h + gap;
    let above = region_y - gap - height;
    let y = if below + height <= monitor_bottom - margin {
        below
    } else if above >= monitor_y + margin {
        above
    } else {
        // Neither side has room, which means the region nearly fills the screen.
        // Sitting on the bottom edge still leaves the plate readable.
        (monitor_bottom - height - margin).max(monitor_y)
    };

    (
        PhysicalPosition { x, y },
        PhysicalSize {
            width: width.max(1) as u32,
            height: height.max(1) as u32,
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    const MONITOR: OverlayAnchor = OverlayAnchor {
        region: [700, 700, 520, 90],
        monitor_position: (0, 0),
        monitor_size: (1920, 1080),
    };

    #[test]
    fn sits_below_the_region_when_the_screen_has_room() {
        let (position, size) = plate_bounds(MONITOR, 1.0, 100.0);
        assert_eq!(position.y, 700 + 90 + 12);
        assert_eq!(size.height, 100);
        // Centred on the region, which is already wider than the minimum.
        assert_eq!(size.width, 520);
        assert_eq!(position.x, 700);
    }

    #[test]
    fn sits_above_a_region_that_reaches_the_bottom_of_the_screen() {
        let anchor = OverlayAnchor {
            region: [700, 960, 520, 110],
            ..MONITOR
        };
        let (position, _) = plate_bounds(anchor, 1.0, 100.0);
        assert_eq!(position.y, 960 - 12 - 100);
    }

    #[test]
    fn a_narrow_region_still_gets_a_readable_plate() {
        let anchor = OverlayAnchor {
            region: [900, 900, 120, 60],
            ..MONITOR
        };
        let (position, size) = plate_bounds(anchor, 1.0, 100.0);
        assert_eq!(size.width, 480);
        // Still centred on the region rather than pinned to its left edge.
        assert_eq!(position.x + size.width as i32 / 2, 900 + 60);
    }

    #[test]
    fn stays_on_screen_when_the_region_hugs_an_edge() {
        let anchor = OverlayAnchor {
            region: [1850, 900, 60, 60],
            ..MONITOR
        };
        let (position, size) = plate_bounds(anchor, 1.0, 100.0);
        assert!(position.x >= 0);
        assert!(position.x + size.width as i32 <= 1920);
    }

    #[test]
    fn follows_the_region_onto_a_monitor_left_of_the_primary_one() {
        let anchor = OverlayAnchor {
            region: [-1500, 400, 600, 80],
            monitor_position: (-1920, 0),
            monitor_size: (1920, 1080),
        };
        let (position, _) = plate_bounds(anchor, 1.0, 100.0);
        assert_eq!(position.y, 400 + 80 + 12);
        assert!(position.x < 0);
    }

    #[test]
    fn scales_its_spacing_with_the_display() {
        let (position, size) = plate_bounds(MONITOR, 1.25, 100.0);
        assert_eq!(size.height, 125);
        assert_eq!(position.y, 700 + 90 + 15);
    }

    #[test]
    fn the_visible_plate_is_the_middle_of_its_window() {
        let mut plate = PlacedPlate::new(MONITOR, 1.25, None, false);
        plate.width_css = 200.0;
        plate.height_css = 70.0;
        let (position, size) = plate_bounds(MONITOR, 1.25, 70.0);
        let visible = plate.visible_rect();
        assert_eq!((visible.width, visible.height), (250, 88));
        assert_eq!(
            visible.x + visible.width / 2,
            position.x + size.width as i32 / 2
        );
        plate.width_css = 9999.0;
        assert_eq!(plate.visible_rect().width, size.width as i32);
    }

    #[test]
    fn a_region_filling_the_screen_leaves_the_plate_on_the_bottom_edge() {
        let anchor = OverlayAnchor {
            region: [0, 0, 1920, 1080],
            ..MONITOR
        };
        let (position, size) = plate_bounds(anchor, 1.0, 100.0);
        assert_eq!(position.y + size.height as i32, 1080 - 8);
    }
}
