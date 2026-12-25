//! The lines drawn around what can be dragged, and what each part of them does.

use crate::overlay_window::Rect;

/// How far outside the region a pointer still takes hold of its frame, in CSS
/// pixels. Nothing is drawn or clickable inside the region.
pub const BAND_CSS: f64 = 10.0;
/// The smallest region the frame can be dragged to, in CSS pixels.
const MIN_REGION_CSS: (f64, f64) = (50.0, 24.0);
/// How far along each side a corner reaches, in CSS pixels.
const CORNER_CSS: f64 = 18.0;
/// Half the length of the handle in the middle of a side, in CSS pixels.
const MIDDLE_CSS: f64 = 14.0;

/// What a pointer on the frame drags.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Grab {
    Move,
    /// The sides that follow the pointer: -1 for left or top, 1 for right or
    /// bottom, 0 for neither.
    Resize(i32, i32),
}

/// What `point` takes hold of on the frame of `region`.
pub fn grab_at(region: Rect, scale: f64, (x, y): (i32, i32)) -> Grab {
    let near = |at: i32, from: i32, length: i32| {
        let corner = (CORNER_CSS * scale).min(f64::from(length) / 3.0);
        let along = f64::from(at - from);
        if along < corner {
            -1
        } else if along >= f64::from(length) - corner {
            1
        } else {
            0
        }
    };
    let middle = |at: i32, from: i32, length: i32| {
        (f64::from(at - from) - f64::from(length) / 2.0).abs() <= MIDDLE_CSS * scale
    };
    let outside =
        |at: i32, from: i32, length: i32| i32::from(at >= from + length) - i32::from(at < from);
    let corner = (
        near(x, region.x, region.width),
        near(y, region.y, region.height),
    );
    if corner.0 != 0 && corner.1 != 0 {
        return Grab::Resize(corner.0, corner.1);
    }
    let side = (
        outside(x, region.x, region.width),
        outside(y, region.y, region.height),
    );
    match side {
        (0, vertical) if middle(x, region.x, region.width) => Grab::Resize(0, vertical),
        (horizontal, 0) if middle(y, region.y, region.height) => Grab::Resize(horizontal, 0),
        _ => Grab::Move,
    }
}

/// `region` after the pointer went `by` from where it took hold.
pub fn dragged(region: Rect, grab: Grab, by: (i32, i32), monitor: Rect, scale: f64) -> Rect {
    let Grab::Resize(horizontal, vertical) = grab else {
        return Rect {
            x: region.x + by.0,
            y: region.y + by.1,
            ..region
        }
        .kept_in(monitor);
    };
    let along = |side: i32, by: i32, (from, length): (i32, i32), least: f64, (start, room)| {
        let least = (least * scale).round() as i32;
        let end = from + length;
        match side {
            -1 => {
                let from = (from + by).min(end - least).max(start);
                (from, end - from)
            }
            1 => (from, (length + by).max(least).min(start + room - from)),
            _ => (from, length),
        }
    };
    let (x, width) = along(
        horizontal,
        by.0,
        (region.x, region.width),
        MIN_REGION_CSS.0,
        (monitor.x, monitor.width),
    );
    let (y, height) = along(
        vertical,
        by.1,
        (region.y, region.height),
        MIN_REGION_CSS.1,
        (monitor.y, monitor.height),
    );
    Rect {
        x,
        y,
        width,
        height,
    }
}

/// Pixels of a layered window, premultiplied, and where it goes.
pub struct Picture {
    pub at: Rect,
    pub pixels: Vec<u32>,
}

/// The least a layered window must hold for a click to land on it.
const CLICKABLE: u32 = 0x0100_0000;
const LINE: [f64; 3] = [232.0, 238.0, 247.0];
const LINE_ALPHA: f64 = 0.92;
const SHADE_ALPHA: f64 = 0.45;

/// The frame around the region, with heavier lines where it can be resized.
pub fn region_frame(region: Rect, monitor: Rect, scale: f64) -> Picture {
    let band = (BAND_CSS * scale).round();
    picture(region.grown(band as i32), monitor, |x, y| {
        let from_side = |at: f64, from: i32, length: i32| {
            (f64::from(from) - at)
                .max(at - f64::from(from + length))
                .max(0.0)
        };
        let away =
            from_side(x, region.x, region.width).hypot(from_side(y, region.y, region.height));
        if away == 0.0 || away > band {
            return 0;
        }
        let handle = grab_at(region, scale, (x.floor() as i32, y.floor() as i32)) != Grab::Move;
        let width = if handle { 4.0 } else { 2.0 };
        line(away, 1.0 * scale, width * scale, scale)
    })
}

/// The outline around the plate, all of which can be dragged.
pub fn plate_outline(plate: Rect, monitor: Rect, scale: f64) -> Picture {
    /// The plate's own corners, and the space between it and the line.
    const RADIUS_CSS: f64 = 28.0;
    const SPACE_CSS: f64 = 2.0;
    let radius = (RADIUS_CSS * scale).min(f64::from(plate.height.min(plate.width)) / 2.0);
    let half = (
        f64::from(plate.width) / 2.0 - radius,
        f64::from(plate.height) / 2.0 - radius,
    );
    let middle = (
        f64::from(plate.x) + f64::from(plate.width) / 2.0,
        f64::from(plate.y) + f64::from(plate.height) / 2.0,
    );
    let room = ((SPACE_CSS + 3.0) * scale).ceil() as i32;
    picture(plate.grown(room), monitor, |x, y| {
        let dx = ((x - middle.0).abs() - half.0).max(0.0);
        let dy = ((y - middle.1).abs() - half.1).max(0.0);
        let away = dx.hypot(dy) - radius;
        if away <= 0.0 {
            CLICKABLE
        } else {
            line(away, SPACE_CSS * scale, 1.5 * scale, scale)
        }
    })
}

/// A light line with a dark one along each side, so it shows on any picture.
fn line(away: f64, from: f64, width: f64, scale: f64) -> u32 {
    let covered = |from: f64, to: f64| ((away + 0.5).min(to) - (away - 0.5).max(from)).max(0.0);
    let light = covered(from, from + width) * LINE_ALPHA;
    let dark = covered(from - scale, from + width + scale) * SHADE_ALPHA;
    let alpha = light + dark * (1.0 - light);
    let level = |value: f64| (value.round() as u32).min(255);
    LINE.iter()
        .fold(level(alpha * 255.0), |pixel, channel| {
            (pixel << 8) | level(channel * light)
        })
        .max(CLICKABLE)
}

/// Paint what of `at` is on the monitor, asking for the pixel at each middle.
fn picture(at: Rect, monitor: Rect, pixel: impl Fn(f64, f64) -> u32) -> Picture {
    let x = at.x.max(monitor.x);
    let y = at.y.max(monitor.y);
    let at = Rect {
        x,
        y,
        width: (at.x + at.width).min(monitor.x + monitor.width) - x,
        height: (at.y + at.height).min(monitor.y + monitor.height) - y,
    };
    let pixels = (0..at.height)
        .flat_map(|row| (0..at.width).map(move |column| (column, row)))
        .map(|(column, row)| pixel(f64::from(x + column) + 0.5, f64::from(y + row) + 0.5))
        .collect();
    Picture { at, pixels }
}

#[cfg(test)]
mod tests {
    use super::*;

    const MONITOR: Rect = Rect {
        x: 0,
        y: 0,
        width: 1920,
        height: 1080,
    };
    const REGION: Rect = Rect {
        x: 600,
        y: 800,
        width: 700,
        height: 90,
    };

    fn alpha(picture: &Picture, x: i32, y: i32) -> u32 {
        let at = picture.at;
        assert!(at.holds((x, y)));
        picture.pixels[((y - at.y) * at.width + x - at.x) as usize] >> 24
    }

    #[test]
    fn nothing_is_drawn_or_clickable_inside_the_region() {
        for scale in [1.0, 1.25, 2.0] {
            let picture = region_frame(REGION, MONITOR, scale);
            for y in REGION.y..REGION.y + REGION.height {
                for x in REGION.x..REGION.x + REGION.width {
                    assert_eq!(alpha(&picture, x, y), 0, "{x},{y} at {scale}");
                }
            }
        }
    }

    #[test]
    fn the_band_around_the_region_can_be_clicked() {
        let picture = region_frame(REGION, MONITOR, 1.0);
        for away in 1..=9 {
            assert!(alpha(&picture, 700, REGION.y - away) > 0);
            assert!(alpha(&picture, REGION.x + REGION.width - 1 + away, 830) > 0);
        }
        assert!(alpha(&picture, 700, REGION.y - 2) > 200);
    }

    #[test]
    fn the_frame_ends_at_the_side_of_the_screen() {
        let region = Rect {
            x: 0,
            y: 1000,
            width: 1920,
            height: 80,
        };
        let picture = region_frame(region, MONITOR, 1.0);
        assert!(MONITOR.contains(picture.at));
        assert_eq!(
            picture.pixels.len(),
            (picture.at.width * picture.at.height) as usize
        );
    }

    #[test]
    fn the_whole_plate_can_be_dragged() {
        let picture = plate_outline(REGION, MONITOR, 1.5);
        assert!(alpha(&picture, 950, 845) > 0);
        assert!(alpha(&picture, 950, 845) < 3);
        assert!(alpha(&picture, 950, REGION.y - 4) > 200);
    }

    #[test]
    fn corners_and_middles_resize_and_the_rest_moves() {
        let at = |x, y| grab_at(REGION, 1.0, (x, y));
        assert_eq!(at(595, 795), Grab::Resize(-1, -1));
        assert_eq!(at(1303, 893), Grab::Resize(1, 1));
        assert_eq!(at(1303, 795), Grab::Resize(1, -1));
        assert_eq!(at(950, 795), Grab::Resize(0, -1));
        assert_eq!(at(950, 893), Grab::Resize(0, 1));
        assert_eq!(at(595, 845), Grab::Resize(-1, 0));
        assert_eq!(at(700, 795), Grab::Move);
        assert_eq!(at(1200, 893), Grab::Move);
    }

    #[test]
    fn moving_stops_at_the_side_of_the_screen() {
        let moved = dragged(REGION, Grab::Move, (-900, 500), MONITOR, 1.0);
        assert_eq!((moved.x, moved.y), (0, 1080 - 90));
        assert_eq!((moved.width, moved.height), (700, 90));
    }

    #[test]
    fn resizing_moves_only_the_sides_taken_hold_of() {
        let wider = dragged(REGION, Grab::Resize(1, 0), (40, 25), MONITOR, 1.0);
        assert_eq!(
            wider,
            Rect {
                width: 740,
                ..REGION
            }
        );
        let taller = dragged(REGION, Grab::Resize(-1, -1), (-10, -20), MONITOR, 1.0);
        assert_eq!((taller.x, taller.y), (590, 780));
        assert_eq!((taller.width, taller.height), (710, 110));
    }

    #[test]
    fn a_region_keeps_a_readable_size_and_stays_on_the_screen() {
        let small = dragged(REGION, Grab::Resize(-1, -1), (900, 900), MONITOR, 2.0);
        assert_eq!((small.width, small.height), (100, 48));
        assert_eq!((small.x, small.y), (1200, 842));
        let large = dragged(REGION, Grab::Resize(1, 1), (9000, 9000), MONITOR, 1.0);
        assert_eq!(
            (large.x + large.width, large.y + large.height),
            (1920, 1080)
        );
    }
}
