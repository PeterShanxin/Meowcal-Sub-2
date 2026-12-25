//! Native changes to the window that holds the live controls.

use tauri::WebviewWindow;

use super::bounds::Part;
#[cfg(windows)]
use crate::capture_exclusion;
use crate::overlay_window::{raise_topmost, Rect};

/// A minimized window cannot open over the video, and `unminimize` would take
/// the keyboard from the player.
#[cfg(windows)]
pub fn restore_without_focus(window: &WebviewWindow) -> Result<(), String> {
    use windows::Win32::UI::WindowsAndMessaging::{IsIconic, ShowWindow, SW_SHOWNOACTIVATE};

    let hwnd = window.hwnd().map_err(|error| error.to_string())?;
    unsafe {
        if IsIconic(hwnd).as_bool() {
            let _ = ShowWindow(hwnd, SW_SHOWNOACTIVATE);
        }
    }
    Ok(())
}

#[cfg(not(windows))]
pub fn restore_without_focus(_window: &WebviewWindow) -> Result<(), String> {
    Ok(())
}

/// Whether another window, such as a topmost player, is over any of the controls.
#[cfg(windows)]
pub fn is_covered(window: &WebviewWindow, at: Rect) -> Result<bool, String> {
    use windows::Win32::Foundation::POINT;
    use windows::Win32::UI::WindowsAndMessaging::{GetAncestor, WindowFromPoint, GA_ROOT};

    let hwnd = window.hwnd().map_err(|error| error.to_string())?;
    Ok((1..=3).any(|quarter| {
        let point = POINT {
            x: at.x + at.width * quarter / 4,
            y: at.y + at.height / 2,
        };
        unsafe { GetAncestor(WindowFromPoint(point), GA_ROOT) != hwnd }
    }))
}

#[cfg(not(windows))]
pub fn is_covered(_window: &WebviewWindow, _at: Rect) -> Result<bool, String> {
    Ok(false)
}

/// Put the studio in front of a topmost player that would hide the settings the
/// viewer just opened from the controls.
pub fn come_in_front(window: &WebviewWindow) -> Result<(), String> {
    let at = window.inner_position().map_err(|e| e.to_string())?;
    let size = window.inner_size().map_err(|e| e.to_string())?;
    let studio = Rect {
        x: at.x,
        y: at.y,
        width: size.width as i32,
        height: size.height as i32,
    };
    if window.is_focused().unwrap_or(false) && is_covered(window, studio)? {
        window.set_always_on_top(true).map_err(|e| e.to_string())?;
        raise_topmost(window)?;
    }
    Ok(())
}

/// Cut the window down to a pill over this part of the controls.
///
/// The studio window is created with decorations, and a decorated window on this
/// platform does not take a transparent frame. What falls outside a native window
/// region is neither drawn nor clickable, so a width of zero leaves nothing on
/// screen while the page stays loaded.
#[cfg(windows)]
pub fn clip(window: &WebviewWindow, part: Part) -> Result<(), String> {
    use windows::Win32::Graphics::Gdi::{
        CreateRectRgn, CreateRoundRectRgn, DeleteObject, SetWindowRgn,
    };

    let hwnd = window.hwnd().map_err(|error| error.to_string())?;
    // A window without decorations still carries an invisible resize frame, and
    // the region is measured from the outer edge of it. Cutting the pill from
    // the outer size leaves that frame inside the shape as a pale rim, so the
    // shape is cut from the webview's own rect.
    let outer = window.outer_position().map_err(|error| error.to_string())?;
    let inner = window.inner_position().map_err(|error| error.to_string())?;
    let size = window.inner_size().map_err(|error| error.to_string())?;
    let (width, height) = (size.width as i32, size.height as i32);
    let visible = part.width.clamp(0, width);
    let left = inner.x - outer.x + part.left;
    let top = inner.y - outer.y;
    // SetWindowRgn takes ownership of the region on success, and the rectangle
    // is exclusive of its right and bottom edge.
    unsafe {
        let region = if visible == 0 {
            CreateRectRgn(0, 0, 0, 0)
        } else {
            CreateRoundRectRgn(
                left,
                top,
                left + visible + 1,
                top + height + 1,
                height,
                height,
            )
        };
        if region.is_invalid() {
            return Err("the window region could not be created".to_string());
        }
        if SetWindowRgn(hwnd, Some(region), true) == 0 {
            let _ = DeleteObject(region.into());
            return Err("SetWindowRgn failed".to_string());
        }
    }
    Ok(())
}

#[cfg(not(windows))]
pub fn clip(_window: &WebviewWindow, _part: Part) -> Result<(), String> {
    Ok(())
}

/// Give the window its whole shape back, and its place in screenshots, for when
/// it is the studio again.
pub fn unclip(window: &WebviewWindow) -> Result<(), String> {
    #[cfg(windows)]
    {
        use windows::Win32::Graphics::Gdi::SetWindowRgn;
        let hwnd = window.hwnd().map_err(|error| error.to_string())?;
        unsafe {
            SetWindowRgn(hwnd, None, true);
        }
        capture_exclusion::exclude(hwnd, false);
    }
    #[cfg(not(windows))]
    let _ = window;
    Ok(())
}
