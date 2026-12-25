//! Where the viewer put the subtitle plate.

use serde::{Deserialize, Serialize};

use super::Rect;

/// Which edge of the plate stays put while lines of one and two rows alternate.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Edge {
    Top,
    Bottom,
}

/// The middle of the plate and one of its edges, as fractions of its monitor, so
/// a saved place still makes sense at another resolution or on another screen.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct PlatePin {
    x: f64,
    y: f64,
    edge: Edge,
}

impl PlatePin {
    /// Keep the plate where it is now. It grows away from the capture region.
    pub fn hold(plate: Rect, region: Rect, monitor: Rect) -> Self {
        let edge = if plate.y + plate.height / 2 < region.y + region.height / 2 {
            Edge::Bottom
        } else {
            Edge::Top
        };
        let y = match edge {
            Edge::Top => plate.y,
            Edge::Bottom => plate.y + plate.height,
        };
        let fraction = |at: i32, from: i32, length: i32| f64::from(at - from) / f64::from(length);
        Self {
            x: fraction(plate.x * 2 + plate.width, monitor.x * 2, monitor.width * 2),
            y: fraction(y, monitor.y, monitor.height),
            edge,
        }
    }

    /// Where a plate this big goes: at the pin, or as near to it as the monitor
    /// and the capture region allow. `None` when nothing beside the region fits.
    pub fn place(
        self,
        (width, height): (i32, i32),
        region: Rect,
        gap: i32,
        within: Rect,
        monitor: Rect,
    ) -> Option<Rect> {
        let on_monitor = |from: i32, length: i32, fraction: f64| {
            from + (f64::from(length) * fraction).round() as i32
        };
        let middle = on_monitor(monitor.x, monitor.width, self.x);
        let edge = on_monitor(monitor.y, monitor.height, self.y);
        let plate = Rect {
            x: middle - width / 2,
            y: match self.edge {
                Edge::Top => edge,
                Edge::Bottom => edge - height,
            },
            width,
            height,
        };
        plate.kept_in(within).beside(region, gap, within)
    }
}

impl Rect {
    /// Moved as little as possible to lie inside `within`, whose top left corner
    /// wins when it is too small.
    pub fn kept_in(self, within: Self) -> Self {
        let keep = |at: i32, length: i32, from: i32, room: i32| {
            at.clamp(from, (from + room - length).max(from))
        };
        Self {
            x: keep(self.x, self.width, within.x, within.width),
            y: keep(self.y, self.height, within.y, within.height),
            ..self
        }
    }

    pub fn contains(self, other: Self) -> bool {
        other.x >= self.x
            && other.y >= self.y
            && other.x + other.width <= self.x + self.width
            && other.y + other.height <= self.y + self.height
    }

    /// Grown by this much on every side.
    pub fn grown(self, by: i32) -> Self {
        Self {
            x: self.x - by,
            y: self.y - by,
            width: self.width + 2 * by,
            height: self.height + 2 * by,
        }
    }

    /// Pushed the shortest way out of `other`, `gap` away from it.
    fn beside(self, other: Self, gap: i32, within: Self) -> Option<Self> {
        let taken = other.grown(gap);
        if !self.overlaps(taken) {
            return Some(self);
        }
        [
            (self.x, taken.y - self.height),
            (self.x, taken.y + taken.height),
            (taken.x - self.width, self.y),
            (taken.x + taken.width, self.y),
        ]
        .into_iter()
        .map(|(x, y)| Self { x, y, ..self })
        .filter(|moved| within.contains(*moved))
        .min_by_key(|moved| (moved.x - self.x).abs() + (moved.y - self.y).abs())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const MONITOR: Rect = rect(-1920, 0, 1920, 1080);
    const REGION: Rect = rect(-1400, 800, 880, 90);

    const fn rect(x: i32, y: i32, width: i32, height: i32) -> Rect {
        Rect {
            x,
            y,
            width,
            height,
        }
    }

    fn place(pin: PlatePin, size: (i32, i32)) -> Option<Rect> {
        pin.place(size, REGION, 12, MONITOR.grown(-8), MONITOR)
    }

    #[test]
    fn a_plate_stays_where_it_was_put() {
        let put = rect(-1200, 200, 480, 70);
        let pin = PlatePin::hold(put, REGION, MONITOR);
        assert_eq!(place(pin, (480, 70)), Some(put));
    }

    #[test]
    fn a_second_row_grows_away_from_the_region() {
        let above = PlatePin::hold(rect(-1200, 600, 480, 70), REGION, MONITOR);
        assert_eq!(place(above, (480, 106)).unwrap().y, 600 - 36);
        let below = PlatePin::hold(rect(-1200, 920, 480, 70), REGION, MONITOR);
        assert_eq!(place(below, (480, 106)).unwrap().y, 920);
    }

    #[test]
    fn a_longer_line_stays_centred_until_the_screen_ends() {
        let pin = PlatePin::hold(rect(-1800, 200, 200, 70), REGION, MONITOR);
        assert_eq!(place(pin, (260, 70)).unwrap().x, -1830);
        assert_eq!(place(pin, (900, 70)).unwrap().x, -1912);
    }

    #[test]
    fn a_plate_put_on_the_region_goes_to_its_nearest_side() {
        let over_the_top = PlatePin::hold(rect(-1200, 770, 480, 70), REGION, MONITOR);
        assert_eq!(
            place(over_the_top, (480, 70)),
            Some(rect(-1200, 718, 480, 70))
        );
        let over_the_bottom = PlatePin::hold(rect(-1200, 850, 480, 70), REGION, MONITOR);
        assert_eq!(
            place(over_the_bottom, (480, 70)),
            Some(rect(-1200, 902, 480, 70))
        );
    }

    #[test]
    fn a_region_filling_the_screen_leaves_no_place() {
        let pin = PlatePin::hold(rect(-1200, 200, 480, 70), MONITOR, MONITOR);
        assert_eq!(
            pin.place((480, 70), MONITOR, 12, MONITOR.grown(-8), MONITOR),
            None
        );
    }

    #[test]
    fn a_saved_place_fits_a_smaller_screen() {
        let pin = PlatePin::hold(rect(-1200, 200, 480, 70), REGION, MONITOR);
        let screen = rect(0, 0, 1280, 720);
        let placed = pin
            .place(
                (480, 70),
                rect(300, 600, 600, 60),
                12,
                screen.grown(-8),
                screen,
            )
            .unwrap();
        assert!(screen.contains(placed));
        assert_eq!(placed.y + placed.height, 180);
    }

    #[test]
    fn saves_as_the_settings_store_it() {
        let pin = PlatePin::hold(rect(-1200, 540, 480, 70), REGION, MONITOR);
        let saved = serde_json::to_value(pin).unwrap();
        assert_eq!(saved["edge"], "bottom");
        assert_eq!(serde_json::from_value::<PlatePin>(saved).unwrap(), pin);
    }
}
