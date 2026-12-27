use crate::{api_base, authorized, overlay_port};
use reqwest::blocking::Client;
use std::net::{Ipv4Addr, TcpStream};
use std::time::{Duration, Instant};

/// Windows takes two seconds to refuse a connection to a local port without a
/// listener. The kernel accepts one for a listener at once, also when the
/// process behind it is busy.
const CONNECT_TIMEOUT: Duration = Duration::from_millis(200);

pub(crate) fn is_listening(port: u16) -> bool {
    TcpStream::connect_timeout(&(Ipv4Addr::LOCALHOST, port).into(), CONNECT_TIMEOUT).is_ok()
}

/// Whether a backend of this app answers with this run's token.
fn backend_ready() -> bool {
    if !is_listening(overlay_port()) {
        return false;
    }
    Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
        .ok()
        .and_then(|client| {
            authorized(client.get(format!("{}/api/state", api_base())))
                .send()
                .ok()
        })
        .map(|response| response.status().is_success())
        .unwrap_or(false)
}

pub(crate) fn wait_for_backend(timeout: Duration) -> bool {
    let start = Instant::now();
    while start.elapsed() < timeout {
        if backend_ready() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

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
