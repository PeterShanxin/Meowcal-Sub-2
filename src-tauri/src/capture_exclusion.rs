//! Keep our windows out of the pixels a session reads.
//!
//! Nothing of ours is ever placed over the capture region. The backend also
//! watches the picture above it, to tell a paused video from a playing one, and
//! a line changing there looks like the video moving.

use tauri::WebviewWindow;

use crate::overlay_window::Rect;

/// Whether `ours` is over the picture the backend watches for motion.
///
/// This is `context_region` in `player_window.py`, less the crop that
/// `PlaybackObserver.observe` takes from it.
fn over_watched_picture(ours: Rect, region: Rect) -> bool {
    let height = region.height.max(region.width * 9 / 16);
    let top = region.y + region.height - height;
    ours.overlaps(Rect {
        x: region.x + region.width / 10,
        y: top + height / 10,
        width: region.width * 8 / 10,
        height: height * 35 / 100,
    })
}

/// Take the window out of screen capture while it is over that picture.
///
/// Elsewhere it stays in, so that a screenshot of the video shows the subtitles.
pub fn keep_from_motion(window: &WebviewWindow, ours: Rect, region: Rect) -> Result<(), String> {
    #[cfg(windows)]
    {
        let hwnd = window.hwnd().map_err(|error| error.to_string())?;
        exclude(hwnd, over_watched_picture(ours, region));
    }
    #[cfg(not(windows))]
    let _ = (window, over_watched_picture(ours, region));
    Ok(())
}

/// Windows before 10 version 2004 refuse this. The window then stays in capture,
/// which costs a pause noticed late rather than a wrong subtitle.
#[cfg(windows)]
pub fn exclude(hwnd: windows::Win32::Foundation::HWND, excluded: bool) {
    use windows::Win32::UI::WindowsAndMessaging::{
        SetWindowDisplayAffinity, WDA_EXCLUDEFROMCAPTURE, WDA_NONE,
    };

    let affinity = if excluded {
        WDA_EXCLUDEFROMCAPTURE
    } else {
        WDA_NONE
    };
    let _ = unsafe { SetWindowDisplayAffinity(hwnd, affinity) };
}

#[cfg(test)]
mod tests {
    use super::*;

    const REGION: Rect = Rect {
        x: 560,
        y: 780,
        width: 800,
        height: 80,
    };

    fn plate_at(y: i32) -> Rect {
        Rect {
            x: 700,
            y,
            width: 500,
            height: 70,
        }
    }

    #[test]
    fn a_plate_dragged_into_the_picture_is_not_seen_as_motion() {
        assert!(over_watched_picture(plate_at(500), REGION));
    }

    #[test]
    fn a_plate_next_to_the_region_stays_in_screenshots() {
        assert!(!over_watched_picture(plate_at(698), REGION));
        assert!(!over_watched_picture(plate_at(872), REGION));
    }
}
