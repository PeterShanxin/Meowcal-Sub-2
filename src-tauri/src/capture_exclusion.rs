//! Keep our windows out of the pixels a session reads.
//!
//! Nothing of ours is ever placed over the capture region. The backend also
//! watches the picture above it, to tell a paused video from a playing one, and
//! a line changing there looks like the video moving.

use tauri::WebviewWindow;

use crate::overlay_window::Rect;

/// Whether `ours` is over the picture the backend watches for motion.
///
/// For a desktop player that is all of `player`, and for a browser the part of
/// it that `context_region` in `player_window.py` picks. Which one applies is
/// decided there, so both count. `PlaybackObserver.observe` crops them alike.
fn over_watched_picture(ours: Rect, region: Rect, player: Option<Rect>) -> bool {
    let height = region.height.max(region.width * 9 / 16);
    let bottom = region.y + region.height;
    let top = (bottom - height).max(player.map_or(i32::MIN, |player| player.y));
    let nearby = Rect {
        y: top,
        height: bottom - top,
        ..region
    };
    [Some(nearby), player].into_iter().flatten().any(|picture| {
        ours.overlaps(Rect {
            x: picture.x + picture.width / 10,
            y: picture.y + picture.height / 10,
            width: picture.width * 8 / 10,
            height: picture.height * 35 / 100,
        })
    })
}

/// The inside of the window behind the capture region, where nothing of ours is.
#[cfg(windows)]
fn player_behind(region: Rect) -> Option<Rect> {
    use windows::Win32::Foundation::{POINT, RECT};
    use windows::Win32::Graphics::Gdi::ClientToScreen;
    use windows::Win32::UI::WindowsAndMessaging::{
        GetAncestor, GetClientRect, WindowFromPoint, GA_ROOT,
    };

    let middle = POINT {
        x: region.x + region.width / 2,
        y: region.y + region.height / 2,
    };
    let (mut inside, mut corner) = (RECT::default(), POINT::default());
    unsafe {
        let window = GetAncestor(WindowFromPoint(middle), GA_ROOT);
        GetClientRect(window, &mut inside).ok()?;
        ClientToScreen(window, &mut corner).ok().ok()?;
    }
    Some(Rect {
        x: corner.x,
        y: corner.y,
        width: inside.right,
        height: inside.bottom,
    })
}

/// Take the window out of screen capture while it is over that picture.
///
/// Elsewhere it stays in, so that a screenshot of the video shows the subtitles.
/// Over the region itself it goes too, which only a region without any space
/// around it leads to.
pub fn keep_from_motion(window: &WebviewWindow, ours: Rect, region: Rect) -> Result<(), String> {
    #[cfg(windows)]
    {
        let hwnd = window.hwnd().map_err(|error| error.to_string())?;
        let watched = over_watched_picture(ours, region, player_behind(region));
        exclude(hwnd, watched || ours.overlaps(region));
    }
    #[cfg(not(windows))]
    let _ = (window, over_watched_picture(ours, region, None));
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

    const SCREEN: Rect = Rect {
        x: 0,
        y: 0,
        width: 1920,
        height: 1080,
    };

    #[test]
    fn a_plate_dragged_into_the_picture_is_not_seen_as_motion() {
        assert!(over_watched_picture(plate_at(500), REGION, None));
        assert!(over_watched_picture(plate_at(200), REGION, Some(SCREEN)));
    }

    #[test]
    fn a_plate_next_to_the_region_stays_in_screenshots() {
        for player in [None, Some(SCREEN)] {
            assert!(!over_watched_picture(plate_at(698), REGION, player));
            assert!(!over_watched_picture(plate_at(872), REGION, player));
        }
    }
}
