//! The subtitle plate window: where it goes, and how big it is.
//!
//! The plate is its own small window rather than a full-screen transparent one.
//! A window that covers the player is free to make the player stop painting -
//! that is what turned the capture selector's backdrop black - and it would also
//! sit over the burned-in subtitles the session is reading. A window the size of
//! the plate does neither.

use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, WebviewWindow};

use crate::capture_exclusion;

#[path = "overlay_zorder.rs"]
mod overlay_zorder;
#[path = "plate_placement.rs"]
mod plate_placement;
pub(crate) use overlay_zorder::raise_topmost;
pub use overlay_zorder::{show, show_at};
pub use plate_placement::{OverlayAnchor, PlacedPlate, PlatePin, Rect};

/// Where the pointer is on the desktop, whichever window is under it.
#[cfg(windows)]
pub fn cursor_position() -> Option<(i32, i32)> {
    use windows::Win32::Foundation::POINT;
    use windows::Win32::UI::WindowsAndMessaging::GetCursorPos;

    let mut point = POINT::default();
    unsafe { GetCursorPos(&mut point).ok()? };
    Some((point.x, point.y))
}

#[cfg(not(windows))]
pub fn cursor_position() -> Option<(i32, i32)> {
    None
}

fn overlay_window(app: &AppHandle) -> Result<WebviewWindow, String> {
    app.get_webview_window("overlay")
        .ok_or_else(|| "Overlay window not found".to_string())
}

/// The monitor holding the middle of the capture region, so a region on a second
/// screen puts its plate on that screen too.
pub fn anchor_for(app: &AppHandle, region: [i32; 4]) -> Result<(OverlayAnchor, f64), String> {
    let window = overlay_window(app)?;
    let center_x = region[0] + region[2] / 2;
    let center_y = region[1] + region[3] / 2;
    let monitor = window
        .monitor_from_point(center_x as f64, center_y as f64)
        .map_err(|error| error.to_string())?
        .or(window
            .current_monitor()
            .map_err(|error| error.to_string())?)
        .ok_or_else(|| "no monitor".to_string())?;
    let position = *monitor.position();
    let size = *monitor.size();
    Ok((
        OverlayAnchor {
            region,
            monitor_position: (position.x, position.y),
            monitor_size: (size.width, size.height),
        },
        monitor.scale_factor(),
    ))
}

pub fn place(app: &AppHandle, plate: &PlacedPlate) -> Result<(), String> {
    let window = overlay_window(app)?;
    let at = plate.window_rect();
    window
        .set_size(PhysicalSize::new(at.width, at.height))
        .and_then(|()| window.set_position(PhysicalPosition::new(at.x, at.y)))
        .map_err(|error| error.to_string())?;
    capture_exclusion::apply(
        &window,
        plate.visible_rect(),
        plate.anchor.region_rect(),
        plate.recorded,
    )?;
    // The player may have moved itself to the front since the previous line.
    // The overlay page calls this again when its visible text changes.
    overlay_zorder::raise_topmost(&window)?;
    Ok(())
}

/// Put the plate back in front of a player that came over it.
pub fn raise(app: &AppHandle) -> Result<(), String> {
    raise_topmost(&overlay_window(app)?)
}

pub fn hide(app: &AppHandle) -> Result<(), String> {
    overlay_window(app)?
        .hide()
        .map_err(|error| error.to_string())
}
