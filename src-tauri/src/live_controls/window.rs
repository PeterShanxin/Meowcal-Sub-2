//! Native changes to the window that holds the live controls.

use tauri::WebviewWindow;

use crate::overlay_window::Rect;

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

/// Cut the window down to a pill `visible_width` wide at its middle.
///
/// The studio window is created with decorations, and a decorated window on this
/// platform does not take a transparent frame. What falls outside a native window
/// region is neither drawn nor clickable, so a width of zero leaves nothing on
/// screen while the page stays loaded.
#[cfg(windows)]
pub fn clip(window: &WebviewWindow, visible_width: i32) -> Result<(), String> {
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
    let visible = visible_width.clamp(0, width);
    let left = inner.x - outer.x + (width - visible) / 2;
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
pub fn clip(_window: &WebviewWindow, _visible_width: i32) -> Result<(), String> {
    Ok(())
}

/// Give the window its whole shape back, for when it is the studio again.
pub fn unclip(window: &WebviewWindow) -> Result<(), String> {
    #[cfg(windows)]
    {
        use windows::Win32::Graphics::Gdi::SetWindowRgn;
        let hwnd = window.hwnd().map_err(|error| error.to_string())?;
        unsafe {
            SetWindowRgn(hwnd, None, true);
        }
    }
    #[cfg(not(windows))]
    let _ = window;
    Ok(())
}
