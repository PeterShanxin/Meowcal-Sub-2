use crate::backend_probe::{probe, wait_for_backend, Boot, Probe};
use crate::backend_process::{spawn_backend, BackendProcess};
use crate::{log_shell_event, navigate_main_to_backend, ShellState};
use std::sync::{atomic::Ordering, mpsc};
use std::time::{Duration, Instant};
use tauri::{Emitter, Listener, Manager};

// Setup can unwind while the worker is between CreateProcess and job attachment.
// Stop takes the spawn lock so that interval ends before main returns.
struct StopOnExit(BackendProcess);

impl Drop for StopOnExit {
    fn drop(&mut self) {
        let _ = self.0.stop();
    }
}

pub(crate) fn run(app: tauri::App) {
    let _cleanup = StopOnExit(app.state::<BackendProcess>().inner().clone());
    let (windows, ready) = mpsc::channel();
    let (splash, listening) = mpsc::channel();
    let status = app.handle().clone();
    app.once_any("splash-ready", move |_| {
        let _ = status.emit_to(
            "main",
            "splash-status",
            serde_json::json!({"key":"splash.waiting"}),
        );
        let _ = splash.send(());
    });
    let handle = app.handle().clone();
    std::thread::spawn(move || {
        let running = || {
            !handle
                .state::<ShellState>()
                .shutdown_requested
                .load(Ordering::SeqCst)
        };
        let success = run_attempts(
            ready,
            listening,
            || boot(&handle.state::<BackendProcess>(), || spawn_backend(&handle)),
            || {
                if probe() == Probe::Ready {
                    return true;
                }
                log_shell_event(
                    "backend.boot.failed",
                    serde_json::json!({"reason": "lost_before_navigation"}),
                );
                false
            },
            || {
                if !running() {
                    return false;
                }
                let (retry, requested) = mpsc::channel();
                handle.once_any("splash-retry", move |_| {
                    let _ = retry.send(());
                });
                let _ = handle.emit_to("main", "splash-error", serde_json::json!({}));
                if requested.recv().is_err() || !running() {
                    return false;
                }
                log_shell_event("backend.boot.retry_requested", serde_json::json!({}));
                true
            },
        );
        if success && running() {
            navigate_main_to_backend(&handle);
        }
    });
    app.run(move |_, event| {
        if matches!(event, tauri::RunEvent::Ready) {
            let _ = windows.send(());
        }
    });
}

fn run_attempts(
    windows: mpsc::Receiver<()>,
    splash: mpsc::Receiver<()>,
    boot: impl Fn() -> bool,
    recheck: impl FnOnce() -> bool,
    retry: impl Fn() -> bool,
) -> bool {
    let ready = boot();
    // Only a result held across window creation can have gone stale.
    let windows_ready = windows.try_recv().is_ok();
    if !windows_ready && windows.recv().is_err() {
        return false;
    }
    if ready && (windows_ready || recheck()) {
        return true;
    }
    // Missing Python can fail before splash.html registers its error listener.
    if splash.recv().is_err() {
        return false;
    }
    while retry() {
        if boot() {
            return true;
        }
    }
    false
}

fn boot(process: &BackendProcess, spawn: impl FnMut() -> bool) -> bool {
    let started = Instant::now();
    log_shell_event("backend.boot.start", serde_json::json!({}));
    let result = wait_for_backend(
        || process.has_live_child(),
        spawn,
        probe,
        Duration::from_secs(60),
    );
    let event = match result {
        Boot::Failed => "backend.boot.failed",
        Boot::Reused => "backend.boot.ready_existing",
        Boot::Started => "backend.boot.ready",
    };
    log_shell_event(
        event,
        serde_json::json!({ "duration_ms": started.elapsed().as_millis() }),
    );
    result != Boot::Failed
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{backend_probe::is_listening, overlay_port};
    use std::net::{Ipv4Addr, TcpListener};

    #[test]
    fn retry_replaces_a_frozen_owned_listener() {
        let process = BackendProcess::new();
        let _cleanup = StopOnExit(process.clone());
        let child = || {
            std::process::Command::new("ping")
                .args(["-n", "10", "127.0.0.1"])
                .stdout(std::process::Stdio::null())
                .spawn()
                .map_err(|e| e.to_string())
        };
        process.replace(child).unwrap();
        let mut states = [Probe::Busy, Probe::Ready].into_iter();
        let result = wait_for_backend(
            || process.has_live_child(),
            || process.replace(child).is_ok(),
            || states.next().unwrap(),
            Duration::ZERO,
        );
        assert_eq!(
            result,
            Boot::Started,
            "Retry left a frozen owned backend in place"
        );
    }

    #[test]
    fn early_success_that_expires_before_windows_open_returns_to_recovery() {
        let (windows, ready) = mpsc::channel();
        let (splash, listening) = mpsc::channel();
        splash.send(()).unwrap();
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let (finished, result) = mpsc::channel();
        let worker = std::thread::spawn(move || {
            let recovered = std::cell::Cell::new(false);
            let navigate = run_attempts(
                ready,
                listening,
                || {
                    assert!(is_listening(port));
                    finished.send(()).unwrap();
                    true
                },
                || is_listening(port),
                || {
                    recovered.set(true);
                    false
                },
            );
            (navigate, recovered.get())
        });
        result.recv_timeout(Duration::from_secs(5)).unwrap();
        drop(listener);
        assert!(!is_listening(port));
        windows.send(()).unwrap();
        assert_eq!(
            worker.join().unwrap(),
            (false, true),
            "stale success opened a dead page"
        );
    }

    #[test]
    fn windows_ready_first_skip_a_second_probe() {
        let (windows, ready) = mpsc::channel();
        windows.send(()).unwrap();
        assert!(run_attempts(
            ready,
            mpsc::channel().1,
            || true,
            || panic!("redundant check"),
            || panic!("retry")
        ));
    }

    #[test]
    fn early_spawn_failure_reaches_the_splash_then_retry_can_navigate() {
        let (windows, ready) = mpsc::channel();
        let (splash, listening) = mpsc::channel();
        let (tx, rx) = mpsc::channel();
        let worker = std::thread::spawn(move || {
            let retrying = std::cell::Cell::new(false);
            run_attempts(
                ready,
                listening,
                || {
                    let mut states = [Probe::Free, Probe::Ready].into_iter();
                    let result = wait_for_backend(
                        || false,
                        || {
                            tx.send("spawn").unwrap();
                            retrying.get()
                        },
                        || states.next().unwrap(),
                        Duration::ZERO,
                    );
                    if result == Boot::Started {
                        tx.send("ready").unwrap();
                    }
                    result == Boot::Started
                },
                || panic!("failed spawn needs no recheck"),
                || {
                    tx.send("error").unwrap();
                    !retrying.replace(true)
                },
            )
        });
        assert_eq!(rx.recv_timeout(Duration::from_secs(5)).unwrap(), "spawn");
        windows.send(()).unwrap();
        assert!(rx.try_recv().is_err());
        splash.send(()).unwrap();
        assert!(worker.join().unwrap());
        assert_eq!(
            rx.into_iter().collect::<Vec<_>>(),
            ["error", "spawn", "ready"]
        );
    }

    #[test]
    fn failed_window_setup_discards_success_and_blocks_late_spawn() {
        let process = BackendProcess::new();
        let guard = StopOnExit(process.clone());
        let (windows, ready) = mpsc::channel();
        drop(windows);
        assert!(!run_attempts(
            ready,
            mpsc::channel().1,
            || true,
            || panic!("no windows"),
            || panic!("retry")
        ));
        drop(guard);
        assert!(process.replace(|| panic!("late spawn")).is_err());
    }

    #[test]
    fn reuse_authenticates_on_the_profile_port_and_logs_the_result() {
        use std::io::{BufRead, BufReader, Write};
        const FIXTURE: &str = "MEOWCAL_TEST_LISTENER_PORT";
        if let Ok(port) = std::env::var(FIXTURE) {
            assert_eq!(overlay_port().to_string(), port);
            assert!(boot(&BackendProcess::new(), || panic!("duplicate backend")));
            return;
        }

        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let root = std::env::temp_dir().join(format!("meowcal-boot-{}", std::process::id()));
        let profile = root.join("meowcal-sub-2");
        let log = root.join("events.jsonl");
        std::fs::create_dir_all(&profile).unwrap();
        std::fs::write(
            profile.join("config.toml"),
            format!("[overlay]\nport = {port}\n"),
        )
        .unwrap();
        std::fs::write(profile.join("runtime.json"), r#"{"token":"fictional"}"#).unwrap();
        let server = std::thread::spawn(move || {
            for stream in listener.incoming() {
                let mut stream = stream.unwrap();
                stream
                    .set_read_timeout(Some(Duration::from_secs(3)))
                    .unwrap();
                let request = BufReader::new(&stream)
                    .lines()
                    .map(Result::unwrap)
                    .take_while(|line| !line.is_empty())
                    .collect::<Vec<_>>();
                if request.is_empty() {
                    continue;
                }
                stream
                    .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
                    .unwrap();
                return request.join("\n");
            }
            unreachable!()
        });
        let result = std::process::Command::new(std::env::current_exe().unwrap())
            .arg("reuse_authenticates_on_the_profile_port_and_logs_the_result")
            .env(FIXTURE, port.to_string())
            .env("APPDATA", &root)
            .env("MEOCOSUB2_EVENT_LOG_PATH", &log)
            .env("NO_PROXY", "127.0.0.1")
            .output()
            .unwrap();
        assert!(
            result.status.success(),
            "{}",
            String::from_utf8_lossy(&result.stdout)
        );
        let request = server.join().unwrap().to_ascii_lowercase();
        assert!(request.starts_with("get /api/state "));
        assert!(request.contains("x-meowcal-token: fictional"));
        let records = std::fs::read_to_string(log).unwrap();
        std::fs::remove_dir_all(root).unwrap();
        let events: Vec<_> = records
            .lines()
            .map(|line| serde_json::from_str::<serde_json::Value>(line).unwrap()["event"].clone())
            .collect();
        assert_eq!(
            events,
            ["backend.boot.start", "backend.boot.ready_existing"]
        );
    }

    #[cfg(windows)]
    #[test]
    fn second_launch_exits_even_before_the_focus_window_exists() {
        use std::os::windows::process::CommandExt;
        use tauri::test::{mock_builder, mock_context, noop_assets};
        use windows::core::HSTRING;
        use windows::Win32::System::Threading::CreateMutexW;

        const CHILD: &str = "MEOWCAL_TEST_SECOND_INSTANCE";
        if std::env::var_os(CHILD).is_some() {
            let mut context = mock_context(noop_assets());
            let id = format!("com.meowcal.test.p{}", std::process::id());
            context.config_mut().identifier = id.clone();
            // The first process has claimed the name, but cannot receive focus yet.
            let _mutex =
                unsafe { CreateMutexW(None, false, &HSTRING::from(format!("{id}-sim"))) }.unwrap();
            println!("checking instance");
            let _app = mock_builder()
                .plugin(tauri_plugin_single_instance::init(|_, _, _| {}))
                .build(context)
                .unwrap();
            panic!("second launch reached backend startup");
        }
        let result = std::process::Command::new(std::env::current_exe().unwrap())
            .args([
                "second_launch_exits_even_before_the_focus_window_exists",
                "--nocapture",
            ])
            .env(CHILD, "1")
            .creation_flags(0x08000000)
            .output()
            .unwrap();
        assert!(String::from_utf8_lossy(&result.stdout).contains("checking instance"));
        assert!(
            result.status.success(),
            "{}",
            String::from_utf8_lossy(&result.stderr)
        );
    }
}

#[cfg(all(test, windows))]
mod launch_tests;
