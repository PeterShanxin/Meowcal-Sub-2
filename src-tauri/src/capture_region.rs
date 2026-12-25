//! Changes to the capture region and the plate's place that outlive a session.

use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager, State};

use crate::live_controls::{Request, RESELECT_PEEK};
use crate::live_edit::SharedPlate;
use crate::overlay_window::{self, PlatePin};
use crate::{
    log_shell_event, release_selector_backdrop, save_config, CaptureRegionPayload, ShellState,
};

/// Two frames at 30 Hz, for a hidden window to leave the screen, and longer than
/// a read of the region takes.
const OFF_SCREEN: Duration = Duration::from_millis(60);

/// The capture selector was confirmed.
#[tauri::command]
pub async fn set_capture_region(
    app: AppHandle,
    shell: State<'_, ShellState>,
    x: i32,
    y: i32,
    width: i32,
    height: i32,
) -> Result<(), String> {
    // The selector reports CSS pixels inside its own fullscreen window. Screen
    // capture wants physical pixels on the virtual desktop, so the monitor's
    // scale factor and its origin both have to be applied - on a second monitor
    // the origin is not zero, and it can be negative.
    let selector = app
        .get_webview_window("selector")
        .ok_or("Selector window not found")?;
    let monitor = selector
        .current_monitor()
        .map_err(|error| error.to_string())?
        .ok_or_else(|| "no monitor".to_string())?;
    let scale = monitor.scale_factor();
    let origin = monitor.position();
    log_shell_event(
        "capture_region.set_requested",
        serde_json::json!({
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "scale_factor": scale,
            "monitor_origin": [origin.x, origin.y],
        }),
    );
    let region = [
        origin.x + (x as f64 * scale).round() as i32,
        origin.y + (y as f64 * scale).round() as i32,
        (width as f64 * scale).round() as i32,
        (height as f64 * scale).round() as i32,
    ];

    // During a session the plate moves with the region, and the controls follow it.
    change(&app, &shell.plate, region).await?;
    shell.live_controls.select_region(&app, false);
    shell.live_controls.show(Request::Peek(RESELECT_PEEK));

    app.emit(
        "capture-region-selected",
        CaptureRegionPayload {
            x,
            y,
            width,
            height,
        },
    )
    .map_err(|error| error.to_string())?;

    release_selector_backdrop(&shell);
    if let Some(selector) = app.get_webview_window("selector") {
        let _ = selector.hide();
    }
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.show();
        let _ = main.set_focus();
    }

    Ok(())
}

/// Read from `region` from now on, and take the plate of a running session along.
///
/// The new region may be where the plate is, and the plate's new place may be in
/// the old one. So a plate that has to move is off the screen while the backend
/// goes from one to the other, or its line would be read as the video's.
pub async fn change(app: &AppHandle, plate: &SharedPlate, region: [i32; 4]) -> Result<(), String> {
    let before = *plate.lock().map_err(|_| "plate lock poisoned")?;
    let Some(before) = before else {
        return save(region).await;
    };
    let after = before.moved_to(overlay_window::anchor_for(app, region)?);
    let moves = after.visible_rect() != before.visible_rect();
    if moves {
        overlay_window::hide(app)?;
        tokio::time::sleep(OFF_SCREEN).await;
    }
    let saved = save(region).await;
    if moves {
        // A read of the old region may have begun just before.
        tokio::time::sleep(OFF_SCREEN).await;
    }
    // A line can have come or gone meanwhile, and the session can have ended.
    let placed = {
        let mut slot = plate.lock().map_err(|_| "plate lock poisoned")?;
        if let (Ok(()), Some(current)) = (&saved, slot.as_mut()) {
            *current = current.moved_to((after.anchor, after.scale));
        }
        *slot
    };
    if let Some(placed) = placed {
        overlay_window::show_at(app, &placed)?;
    }
    saved
}

async fn save(region: [i32; 4]) -> Result<(), String> {
    let patch = serde_json::json!({ "capture": { "region": region } });
    let saved = tauri::async_runtime::spawn_blocking(move || save_config(&patch))
        .await
        .map_err(|error| error.to_string())
        .and_then(|saved| saved);
    if let Err(error) = &saved {
        log_shell_event(
            "capture_region.save_failed",
            serde_json::json!({ "error": error }),
        );
    }
    saved
}

/// Put the plate back where it goes by itself.
pub fn reset_plate(app: &AppHandle, plate: &SharedPlate) -> Result<(), String> {
    let placed = {
        let mut slot = plate.lock().map_err(|_| "plate lock poisoned")?;
        slot.as_mut().map(|placed| {
            placed.pin = None;
            *placed
        })
    };
    save_pin(None);
    placed.map_or(Ok(()), |placed| overlay_window::place(app, &placed))
}

/// Remember the plate's place for the next session. It holds for this one even
/// when it cannot be saved.
pub fn save_pin(pin: Option<PlatePin>) {
    let patch = serde_json::json!({ "plate": { "position": pin } });
    tauri::async_runtime::spawn_blocking(move || {
        if let Err(error) = save_config(&patch) {
            log_shell_event(
                "plate_position.save_failed",
                serde_json::json!({ "error": error }),
            );
        }
    });
}
