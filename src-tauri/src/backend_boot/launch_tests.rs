use std::io::{BufRead, BufReader};
use std::os::windows::process::CommandExt;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};
use tauri::test::{mock_builder, mock_context, noop_assets};
use windows::core::{HSTRING, PCWSTR};
use windows::Win32::Foundation::{CloseHandle, HWND, LPARAM, LRESULT, WPARAM};
use windows::Win32::System::DataExchange::COPYDATASTRUCT;
use windows::Win32::System::Threading::{CreateMutexW, ReleaseMutex};
use windows::Win32::UI::WindowsAndMessaging::*;

const CHILD: &str = "MEOWCAL_TEST_LAUNCH_ID";
static LEGACY_FOCUS: AtomicBool = AtomicBool::new(false);

fn id(case: &str) -> String {
    format!("com.meowcal.test.p{}.{case}", std::process::id())
}

fn launch(name: &str) -> Child {
    Command::new(std::env::current_exe().unwrap())
        .args(["launch_tests::launch_child", "--nocapture"])
        .env(CHILD, name)
        .creation_flags(0x08000000)
        .stdout(Stdio::piped())
        .spawn()
        .unwrap()
}

fn pump_until(mut done: impl FnMut() -> bool) {
    let deadline = Instant::now() + Duration::from_secs(4);
    while !done() && Instant::now() < deadline {
        unsafe {
            let _ = PeekMessageW(&mut MSG::default(), None, 0, 0, PM_NOREMOVE);
        }
        std::thread::sleep(Duration::from_millis(5));
    }
}

#[test]
fn launch_child() {
    let Ok(name) = std::env::var(CHILD) else {
        return;
    };
    static FOCUSED: AtomicBool = AtomicBool::new(false);
    let mut context = mock_context(noop_assets());
    context.config_mut().identifier = name.clone();
    println!("entering build");
    let app = mock_builder()
        .plugin(super::single_instance(|_, _, _| {
            FOCUSED.store(true, Ordering::SeqCst);
        }))
        .build(context)
        .unwrap();
    println!("primary started");
    if name.ends_with("pair") {
        pump_until(|| FOCUSED.load(Ordering::SeqCst));
        assert!(FOCUSED.load(Ordering::SeqCst));
    }
    app.cleanup_before_exit();
}

fn reached_startup(child: Child) -> bool {
    let output = child.wait_with_output().unwrap();
    let stdout = String::from_utf8_lossy(&output.stdout);
    assert!(output.status.success(), "{stdout}");
    assert!(stdout.contains("entering build"), "{stdout}");
    stdout.contains("primary started")
}

#[test]
fn second_launch_exits_even_before_the_focus_window_exists() {
    let name = id("starting");
    let mutex = unsafe { CreateMutexW(None, true, &HSTRING::from(format!("{name}-sim"))) }.unwrap();
    let started = reached_startup(launch(&name));
    unsafe {
        ReleaseMutex(mutex).unwrap();
        CloseHandle(mutex).unwrap();
    }
    assert!(!started);
}

#[test]
fn simultaneous_launches_start_one_backend_and_request_focus() {
    let name = id("pair");
    let first = launch(&name);
    let second = launch(&name);
    assert_ne!(reached_startup(first), reached_startup(second));
}

#[test]
fn relaunch_takes_over_when_the_owner_closes_during_window_lookup() {
    let name = id("closing");
    let mutex = unsafe { CreateMutexW(None, true, &HSTRING::from(format!("{name}-sim"))) }.unwrap();
    let mut child = launch(&name);
    let mut reader = BufReader::new(child.stdout.take().unwrap());
    assert!((&mut reader)
        .lines()
        .any(|line| line.unwrap().contains("entering build")));
    std::thread::sleep(Duration::from_millis(250));
    unsafe {
        ReleaseMutex(mutex).unwrap();
        CloseHandle(mutex).unwrap();
    }
    let started = (&mut reader)
        .lines()
        .any(|line| line.unwrap().contains("primary started"));
    assert!(child.wait().unwrap().success());
    assert!(started, "relaunch exited after the previous owner closed");
}

unsafe extern "system" fn legacy_window(hwnd: HWND, msg: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    if msg == WM_COPYDATA {
        let data = &*(l.0 as *const COPYDATASTRUCT);
        if data.dwData == 1542 {
            let bytes = std::slice::from_raw_parts(data.lpData.cast::<u8>(), data.cbData as usize);
            LEGACY_FOCUS.store(
                bytes.ends_with(&[0]) && bytes.contains(&b'|'),
                Ordering::SeqCst,
            );
        }
        return LRESULT(1);
    }
    DefWindowProcW(hwnd, msg, w, l)
}

#[test]
fn second_launch_focuses_a_legacy_window() {
    let name = id("legacy");
    let class = HSTRING::from(format!("{name}-sic"));
    let title = HSTRING::from(format!("{name}-siw"));
    unsafe {
        let mutex = CreateMutexW(None, true, &HSTRING::from(format!("{name}-sim"))).unwrap();
        let wc = WNDCLASSW {
            lpszClassName: PCWSTR(class.as_ptr()),
            lpfnWndProc: Some(legacy_window),
            ..Default::default()
        };
        assert_ne!(RegisterClassW(&wc), 0);
        let hwnd = CreateWindowExW(
            Default::default(),
            &class,
            &title,
            Default::default(),
            0,
            0,
            0,
            0,
            None,
            None,
            None,
            None,
        )
        .unwrap();
        let mut child = launch(&name);
        pump_until(|| child.try_wait().unwrap().is_some());
        let started = reached_startup(child);
        DestroyWindow(hwnd).unwrap();
        UnregisterClassW(&class, None).unwrap();
        ReleaseMutex(mutex).unwrap();
        CloseHandle(mutex).unwrap();
        assert!(!started);
        assert!(
            LEGACY_FOCUS.load(Ordering::SeqCst),
            "old window ignored the focus message"
        );
    }
}

#[test]
fn running_instance_accepts_a_normal_launch_and_the_new_message_format() {
    let name = id("current");
    let mut context = mock_context(noop_assets());
    context.config_mut().identifier = name.clone();
    let (send, receive) = std::sync::mpsc::channel();
    let app = mock_builder()
        .plugin(super::single_instance(move |_, args, _| {
            send.send(args).unwrap();
        }))
        .build(context)
        .unwrap();
    let mut child = launch(&name);
    pump_until(|| child.try_wait().unwrap().is_some());
    assert!(!reached_startup(child));
    receive.try_recv().unwrap();
    let bytes = b"folder\0studio\0one|two";
    let data = COPYDATASTRUCT {
        dwData: 1543,
        cbData: bytes.len() as u32,
        lpData: bytes.as_ptr().cast_mut().cast(),
    };
    unsafe {
        let hwnd = FindWindowW(
            &HSTRING::from(format!("{name}-sic")),
            &HSTRING::from(format!("{name}-siw")),
        )
        .unwrap();
        SendMessageW(
            hwnd,
            WM_COPYDATA,
            Some(WPARAM(0)),
            Some(LPARAM(&raw const data as isize)),
        );
    }
    assert_eq!(receive.try_recv().unwrap(), ["studio", "one|two"]);
    app.cleanup_before_exit();
}
