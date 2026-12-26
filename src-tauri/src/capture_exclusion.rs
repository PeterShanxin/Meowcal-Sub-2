//! Keep our windows out of screen capture, so that a session reads only the video.
//!
//! The viewer can choose to have them in recordings and streams. The backend
//! then leaves them out of the picture it watches for motion, see
//! `captured_windows` in `player_window.py`.

use tauri::WebviewWindow;

use crate::overlay_window::Rect;

/// Over the region itself our own line would be read as the video's, whatever
/// the viewer chose. Only a region without any space around it leads to that.
fn stays_out(ours: Rect, region: Rect, recorded: bool) -> bool {
    !recorded || ours.overlaps(region)
}

pub fn apply(
    window: &WebviewWindow,
    ours: Rect,
    region: Rect,
    recorded: bool,
) -> Result<(), String> {
    let excluded = stays_out(ours, region, recorded);
    #[cfg(windows)]
    exclude(window.hwnd().map_err(|error| error.to_string())?, excluded);
    #[cfg(not(windows))]
    let _ = (window, excluded);
    Ok(())
}

/// Windows before 10 version 2004 refuse this. The window then stays in capture,
/// as it does when the viewer chose that.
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
    fn the_setting_alone_decides_wherever_the_plate_is_dragged() {
        for y in [40, 200, 500, 698, 872] {
            assert!(stays_out(plate_at(y), REGION, false));
            assert!(!stays_out(plate_at(y), REGION, true));
        }
    }

    #[test]
    fn a_plate_over_the_region_is_never_read() {
        assert!(stays_out(plate_at(790), REGION, true));
    }
}
