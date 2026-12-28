use std::time::Duration;
use tauri::plugin::{Builder, Plugin, TauriPlugin};
use tauri::{AppHandle, Runtime};
use windows::core::{Owned, HSTRING};
use windows::Win32::Foundation::{
    ERROR_FILE_NOT_FOUND, HWND, LPARAM, WAIT_ABANDONED, WAIT_OBJECT_0, WPARAM,
};
use windows::Win32::System::DataExchange::COPYDATASTRUCT;
use windows::Win32::System::Threading::{
    CreateMutexW, OpenMutexW, ReleaseMutex, WaitForSingleObject, SYNCHRONIZATION_SYNCHRONIZE,
};
use windows::Win32::UI::WindowsAndMessaging::{
    AllowSetForegroundWindow, FindWindowW, GetWindowThreadProcessId, SendMessageTimeoutW,
    SMTO_ERRORONEXIT, WM_COPYDATA,
};

pub(crate) fn single_instance<R: Runtime>(
    callback: impl FnMut(&AppHandle<R>, Vec<String>, String) + Send + Sync + 'static,
) -> TauriPlugin<R> {
    Builder::new("single-instance")
        .setup(move |app, _| {
            let id = &app.config().identifier;
            // Serialize the check through plugin registration so two relaunches
            // cannot keep a closing owner's mutex alive for each other.
            let name = HSTRING::from(format!("{id}-launch"));
            let gate = unsafe { Owned::new(CreateMutexW(None, false, &name)?) };
            match unsafe { WaitForSingleObject(*gate, 12_000) } {
                WAIT_OBJECT_0 | WAIT_ABANDONED => {}
                _ => return Err("Could not check for a running window.".into()),
            }
            let result = match forward_launch(id) {
                Ok(false) => tauri_plugin_single_instance::init(callback)
                    .initialize(app, serde_json::Value::Null),
                Ok(true) => {
                    unsafe { ReleaseMutex(*gate)? };
                    app.cleanup_before_exit();
                    std::process::exit(0);
                }
                Err(error) => Err(error.into()),
            };
            unsafe { ReleaseMutex(*gate)? };
            result
        })
        .build()
}

fn forward_launch(id: &str) -> windows::core::Result<bool> {
    let mutex = HSTRING::from(format!("{id}-sim"));
    let class = HSTRING::from(format!("{id}-sic"));
    let title = HSTRING::from(format!("{id}-siw"));
    let mut attempted_focus = false;
    for attempt in 0..=40 {
        if attempt > 0 {
            std::thread::sleep(Duration::from_millis(25));
        }
        // Close the probe before looking for the window. Only the plugin can
        // claim the name, and only after the previous handle is gone.
        match unsafe { OpenMutexW(SYNCHRONIZATION_SYNCHRONIZE, false, &mutex) } {
            Ok(handle) => drop(unsafe { Owned::new(handle) }),
            Err(error) if error.code() == ERROR_FILE_NOT_FOUND.to_hresult() => return Ok(false),
            Err(error) => return Err(error),
        }
        if attempted_focus {
            continue;
        }
        if let Ok(hwnd) = unsafe { FindWindowW(&class, &title) } {
            attempted_focus = true;
            if request_focus(hwnd) {
                return Ok(true);
            }
        }
    }
    // A slow primary still owns startup even if it cannot take focus yet.
    Ok(true)
}

fn request_focus(hwnd: HWND) -> bool {
    // Both plugin versions accept 1542. The shell ignores cwd and arguments.
    let bytes = b"|\0";
    let data = COPYDATASTRUCT {
        dwData: 1542,
        cbData: bytes.len() as u32,
        lpData: bytes.as_ptr().cast_mut().cast(),
    };
    unsafe {
        let mut pid = 0;
        GetWindowThreadProcessId(hwnd, Some(&mut pid));
        if pid != 0 {
            let _ = AllowSetForegroundWindow(pid);
        }
        SendMessageTimeoutW(
            hwnd,
            WM_COPYDATA,
            WPARAM(0),
            LPARAM(&raw const data as isize),
            SMTO_ERRORONEXIT,
            10_000,
            None,
        )
        .0 != 0
    }
}
