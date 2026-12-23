//! Where the live controls go, given where the subtitle plate is.

use crate::overlay_window::{PlacedPlate, Rect};

const WIDTH_CSS: f64 = 500.0;
const HEIGHT_CSS: f64 = 44.0;
/// Space between the plate and the controls, in CSS pixels.
const GAP_CSS: f64 = 8.0;
/// Space kept between the controls and the edge of the monitor, in CSS pixels.
const EDGE_MARGIN_CSS: f64 = 8.0;

/// Where the controls go: on the side of the plate away from the capture region.
///
/// The region is read from the screen, so controls over it would be read as
/// subtitles. Where that side has no room, they go beside the plate, and over
/// the plate only when the plate spans the monitor.
pub fn beside(placed: &PlacedPlate) -> Rect {
    let scaled = |css: f64| (css * placed.scale).round() as i32;
    let (monitor_x, monitor_y) = placed.anchor.monitor_position;
    let monitor_w = placed.anchor.monitor_size.0 as i32;
    let monitor_h = placed.anchor.monitor_size.1 as i32;
    let margin = scaled(EDGE_MARGIN_CSS);
    let gap = scaled(GAP_CSS);
    let width = scaled(WIDTH_CSS).min(monitor_w);
    let height = scaled(HEIGHT_CSS).min(monitor_h);
    let left = monitor_x + margin;
    let right = (monitor_x + monitor_w - margin - width).max(left);
    let top = monitor_y + margin;
    let bottom = (monitor_y + monitor_h - margin - height).max(top);

    let plate = placed.reserved_rect();
    let centered = (plate.x + (plate.width - width) / 2).clamp(left, right);
    let [_, region_y, _, region_h] = placed.anchor.region;
    let outward = if plate.y >= region_y + region_h {
        plate.y + plate.height + gap
    } else {
        plate.y - gap - height
    };
    let at = |x: i32, y: i32| Rect {
        x,
        y,
        width,
        height,
    };
    if (top..=bottom).contains(&outward) {
        return at(centered, outward);
    }
    let beside_y = (plate.y + (plate.height - height) / 2).clamp(top, bottom);
    [plate.x + plate.width + gap, plate.x - gap - width]
        .into_iter()
        .find(|x| (left..=right).contains(x))
        .map_or_else(
            || at(centered, outward.clamp(top, bottom)),
            |x| at(x, beside_y),
        )
}

/// The middle of `controls` at this width, which is the part a status takes up.
pub fn middle(controls: Rect, width: f64) -> Rect {
    let width = (width.round() as i32).clamp(0, controls.width);
    Rect {
        x: controls.x + (controls.width - width) / 2,
        width,
        ..controls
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
        }
    }

    fn region_rect(placed: &PlacedPlate) -> Rect {
        let [x, y, width, height] = placed.anchor.region;
        Rect {
            x,
            y,
            width,
            height,
        }
    }

    #[test]
    fn open_below_a_plate_that_sits_below_the_region() {
        let placed = placed([500, 700, 920, 90], 600.0);
        let (plate, at) = (placed.visible_rect(), beside(&placed));
        assert_eq!(at.y, plate.y + plate.height + 8);
        assert_eq!(at.x + at.width / 2, plate.x + plate.width / 2);
    }

    #[test]
    fn stay_put_when_a_line_is_shorter_than_an_earlier_one() {
        let mut placed = placed([500, 700, 920, 90], 600.0);
        placed.fit(600.0, 106.0);
        let beside_two_rows = beside(&placed);
        placed.fit(600.0, 70.0);
        assert_eq!(beside(&placed), beside_two_rows);
    }

    #[test]
    fn open_above_a_plate_that_sits_above_the_region() {
        let placed = placed([500, 970, 920, 100], 600.0);
        let (plate, at) = (placed.visible_rect(), beside(&placed));
        assert_eq!(at.y + at.height, plate.y - 8);
    }

    #[test]
    fn open_beside_a_plate_at_the_edge_of_the_screen() {
        let placed = placed([500, 890, 920, 90], 600.0);
        let (plate, at) = (placed.visible_rect(), beside(&placed));
        assert_eq!(at.x, plate.x + plate.width + 8);
        assert!(!at.overlaps(region_rect(&placed)));
    }

    #[test]
    fn open_left_of_a_plate_in_the_bottom_right_corner() {
        let placed = placed([1000, 890, 900, 90], 880.0);
        let (plate, at) = (placed.visible_rect(), beside(&placed));
        assert_eq!(at.x + at.width, plate.x - 8);
    }

    #[test]
    fn stay_off_the_region_when_the_plate_leaves_no_room() {
        let placed = placed([100, 890, 1700, 90], 1700.0);
        let at = beside(&placed);
        assert!(at.y + at.height <= 1080);
        assert!(!at.overlaps(region_rect(&placed)));
    }

    #[test]
    fn scale_and_stay_on_the_monitor_of_the_plate() {
        let mut placed = placed([-1500, 400, 600, 80], 500.0);
        placed.anchor.monitor_position = (-1920, 0);
        placed.scale = 1.5;
        let at = beside(&placed);
        assert_eq!((at.width, at.height), (750, 66));
        assert!(at.x >= -1920 && at.x + at.width <= 0);
    }
}
