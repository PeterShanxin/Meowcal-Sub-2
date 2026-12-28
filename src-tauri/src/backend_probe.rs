use crate::{api_base, authorized, overlay_port};
use reqwest::blocking::Client;
use std::net::{Ipv4Addr, TcpStream};
use std::time::{Duration, Instant};

/// Windows takes two seconds to refuse a connection to a local port without a
/// listener. The kernel accepts one for a listener at once, also when the
/// process behind it is busy.
const CONNECT_TIMEOUT: Duration = Duration::from_millis(200);

pub(super) fn is_listening(port: u16) -> bool {
    TcpStream::connect_timeout(&(Ipv4Addr::LOCALHOST, port).into(), CONNECT_TIMEOUT).is_ok()
}

#[derive(PartialEq, Eq)]
pub(super) enum Probe {
    Free,
    Busy,
    Ready,
}

pub(super) fn probe() -> Probe {
    if !is_listening(overlay_port()) {
        return Probe::Free;
    }
    let ready = Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
        .ok()
        .and_then(|client| {
            authorized(client.get(format!("{}/api/state", api_base())))
                .send()
                .ok()
        })
        .is_some_and(|response| response.status().is_success());
    if ready {
        Probe::Ready
    } else {
        Probe::Busy
    }
}

#[derive(Debug, PartialEq, Eq)]
pub(super) enum Boot {
    Reused,
    Started,
    Failed,
}

pub(super) fn wait_for_backend(
    has_live_child: impl Fn() -> bool,
    mut spawn: impl FnMut() -> bool,
    mut check: impl FnMut() -> Probe,
    timeout: Duration,
) -> Boot {
    let mut started = Instant::now();
    let mut spawned = false;
    loop {
        let state = check();
        if state == Probe::Ready {
            return if spawned { Boot::Started } else { Boot::Reused };
        }
        // An occupied port alone never gives us permission to replace its listener.
        if !spawned && (state == Probe::Free || has_live_child()) {
            if !spawn() {
                return Boot::Failed;
            }
            spawned = true;
            started = Instant::now();
            continue;
        }
        if started.elapsed() >= timeout {
            return Boot::Failed;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn a_listener_that_leaves_during_startup_triggers_one_spawn() {
        let mut states = [Probe::Busy, Probe::Free, Probe::Free, Probe::Ready].into_iter();
        let mut spawns = 0;
        let result = wait_for_backend(
            || false,
            || {
                spawns += 1;
                true
            },
            || states.next().unwrap(),
            Duration::from_secs(5),
        );
        assert_eq!(spawns, 1, "the port became free during the wait");
        assert_eq!(result, Boot::Started);
    }

    #[test]
    fn a_busy_listener_is_never_replaced_even_on_timeout() {
        let result = wait_for_backend(
            || false,
            || panic!("duplicate backend"),
            || Probe::Busy,
            Duration::ZERO,
        );
        assert_eq!(result, Boot::Failed);
    }

    #[test]
    fn retry_reuses_an_owned_backend_that_recovered() {
        let result = wait_for_backend(
            || true,
            || panic!("replaced healthy child"),
            || Probe::Ready,
            Duration::ZERO,
        );
        assert_eq!(result, Boot::Reused);
    }

    #[test]
    fn a_free_port_is_reported_without_the_refusal_delay() {
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).expect("fixture listener");
        let port = listener.local_addr().expect("fixture address").port();
        drop(listener);
        let start = Instant::now();
        assert!(!is_listening(port));
        assert!(start.elapsed() < Duration::from_secs(1));
    }

    #[test]
    fn a_backend_too_busy_to_accept_is_still_found() {
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).expect("fixture listener");
        assert!(is_listening(
            listener.local_addr().expect("fixture address").port()
        ));
    }
}
