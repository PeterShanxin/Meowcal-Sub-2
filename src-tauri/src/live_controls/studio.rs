//! Turning the studio window into the live controls and back.

use tauri::{PhysicalPosition, PhysicalSize, WebviewWindow};

use super::window::{clip, come_in_front, restore_without_focus, unclip};

/// The studio window as the viewer left it.
#[derive(Clone, Copy)]
pub struct StudioBounds {
    position: PhysicalPosition<i32>,
    size: PhysicalSize<u32>,
    maximized: bool,
}

/// Take the frame off, and return what `give_back` needs.
pub fn take_over(window: &WebviewWindow) -> Result<StudioBounds, String> {
    let read = || -> tauri::Result<StudioBounds> {
        if window.is_minimized()? {
            // It has no size until it is restored, and a place off every screen.
            // Clipped first, it does not appear over the video.
            let _ = clip(window, None);
            let _ = restore_without_focus(window);
        }
        let maximized = window.is_maximized()?;
        if maximized {
            window.unmaximize()?;
        }
        let bounds = StudioBounds {
            position: window.outer_position()?,
            size: window.inner_size()?,
            maximized,
        };
        window.set_decorations(false)?;
        window.set_always_on_top(true)?;
        window.set_resizable(false)?;
        Ok(bounds)
    };
    read().map_err(|error| error.to_string())
}

/// Make the window the studio again. `quietly` leaves it in the taskbar, so the
/// viewer who stopped a session next to the video keeps seeing the video.
///
/// Without bounds the window never held the controls, and stays where it is.
pub fn give_back(
    window: &WebviewWindow,
    bounds: Option<StudioBounds>,
    quietly: bool,
) -> Result<(), String> {
    let _ = if quietly {
        clip(window, None)
    } else {
        unclip(window)
    };
    let restore = || -> tauri::Result<()> {
        let _ = window.set_min_size(None::<PhysicalSize<u32>>);
        window.set_always_on_top(false)?;
        window.set_decorations(true)?;
        window.set_resizable(true)?;
        if let Some(bounds) = bounds {
            // Moving to a display with another scale resizes the window. One that
            // straddles two displays may only change over as it grows.
            window.set_position(bounds.position)?;
            window.set_size(bounds.size)?;
            if window.inner_size()? != bounds.size {
                window.set_size(bounds.size)?;
            }
            if bounds.maximized {
                window.maximize()?;
            }
        }
        if quietly {
            window.minimize()?;
        }
        Ok(())
    };
    let restored = restore().map_err(|error| error.to_string());
    if quietly {
        // Whatever failed, a studio cut down to nothing could not be opened again.
        return unclip(window).and(restored);
    }
    restored?;
    come_in_front(window)
}
