use super::*;
use std::sync::{Arc, Mutex};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpListener;

const SIZE: usize = 8 * MIN_PROGRESS;
const READ_TIMEOUT: Duration = Duration::from_millis(300);

fn package() -> Vec<u8> {
    (0..SIZE).map(|index| (index % 251) as u8).collect()
}

/// One reply: its head, the body it sends, and what it does between chunks.
struct Reply {
    head: String,
    body: Vec<u8>,
    /// Pause before each quarter of the body.
    pace: Duration,
    /// Hold the connection open, silent, once the body is sent.
    stall: bool,
}

fn reply(head: String, body: &[u8]) -> Reply {
    Reply {
        head,
        body: body.to_vec(),
        pace: Duration::ZERO,
        stall: false,
    }
}

/// The whole file is announced; `sent` bytes of it arrive.
fn whole(body: &[u8], sent: usize) -> Reply {
    reply(
        format!(
            "200 OK\r\nContent-Length: {}\r\nETag: \"package-1\"",
            body.len()
        ),
        &body[..sent],
    )
}

fn rest(body: &[u8], start: usize, sent: usize) -> Reply {
    reply(
        format!(
            "206 Partial Content\r\nContent-Length: {}\r\nContent-Range: bytes {start}-{}/{}",
            body.len() - start,
            body.len() - 1,
            body.len()
        ),
        &body[start..start + sent],
    )
}

fn status(line: &str) -> Reply {
    reply(format!("{line}\r\nContent-Length: 0"), &[])
}

fn range_start(request: &str) -> Option<usize> {
    let value = request
        .lines()
        .find_map(|line| line.strip_prefix("range: bytes="))?;
    value.trim_end_matches('-').parse().ok()
}

/// Answers request number `n` with `answer(n, head)`. Returns the source and
/// the head of every request it receives.
async fn serve(
    answer: impl Fn(usize, &str) -> Reply + Send + 'static,
) -> (Source, Arc<Mutex<Vec<String>>>) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/setup.exe", listener.local_addr().unwrap());
    let requests = Arc::new(Mutex::new(Vec::new()));
    let seen = requests.clone();
    tokio::spawn(async move {
        loop {
            let (mut socket, _) = listener.accept().await.unwrap();
            let mut head = Vec::new();
            while !head.ends_with(b"\r\n\r\n") {
                match socket.read_u8().await {
                    Ok(byte) => head.push(byte),
                    Err(_) => break,
                }
            }
            let request = String::from_utf8_lossy(&head).to_ascii_lowercase();
            let index = seen.lock().unwrap().len();
            seen.lock().unwrap().push(request.clone());
            let reply = answer(index, &request);
            tokio::spawn(async move {
                let head = format!("HTTP/1.1 {}\r\nConnection: close\r\n\r\n", reply.head);
                let _ = socket.write_all(head.as_bytes()).await;
                for chunk in reply.body.chunks(reply.body.len().div_ceil(4).max(1)) {
                    tokio::time::sleep(reply.pace).await;
                    let _ = socket.write_all(chunk).await;
                }
                if reply.stall {
                    tokio::time::sleep(Duration::from_secs(30)).await;
                }
            });
        }
    });
    (Source::new(url.parse().unwrap()), requests)
}

fn client() -> Client {
    Client::builder()
        .read_timeout(READ_TIMEOUT)
        .build()
        .unwrap()
}

async fn fetch(sources: &mut [Source]) -> Result<Vec<u8>, DownloadError> {
    fetch_verified(
        &client(),
        sources,
        |bytes| bytes == package().as_slice(),
        |_, _| {},
    )
    .await
}

#[tokio::test]
async fn a_dropped_connection_resumes_from_the_last_byte() {
    let (source, requests) = serve(|_, request| match range_start(request) {
        None => whole(&package(), SIZE / 2),
        Some(start) => rest(&package(), start, SIZE - start),
    })
    .await;
    let mut progress = Vec::new();

    let result = fetch_verified(
        &client(),
        &mut [source],
        |bytes| bytes == package().as_slice(),
        |received, total| progress.push((received, total)),
    )
    .await;

    assert_eq!(result, Ok(package()));
    assert!(progress.is_sorted());
    assert_eq!(progress.last(), Some(&(SIZE, Some(SIZE))));
    let requests = requests.lock().unwrap();
    assert_eq!(requests.len(), 2);
    assert_eq!(range_start(&requests[1]), Some(SIZE / 2));
    assert!(requests[1].contains("if-range: \"package-1\""));
}

#[tokio::test]
async fn a_quiet_connection_is_dropped_and_resumed() {
    let (source, requests) = serve(|_, request| match range_start(request) {
        None => Reply {
            stall: true,
            ..whole(&package(), SIZE / 2)
        },
        Some(start) => rest(&package(), start, SIZE - start),
    })
    .await;

    assert_eq!(fetch(&mut [source]).await, Ok(package()));
    assert_eq!(requests.lock().unwrap().len(), 2);
}

#[tokio::test]
async fn a_slow_download_continues_while_data_arrives() {
    let (source, requests) = serve(|_, _| Reply {
        pace: READ_TIMEOUT / 2,
        ..whole(&package(), SIZE)
    })
    .await;

    assert_eq!(fetch(&mut [source]).await, Ok(package()));
    assert_eq!(requests.lock().unwrap().len(), 1);
}

#[tokio::test]
async fn a_link_that_keeps_dropping_finishes_while_each_request_adds_data() {
    let (source, requests) = serve(|_, request| match range_start(request) {
        None => whole(&package(), MIN_PROGRESS),
        Some(start) => rest(&package(), start, MIN_PROGRESS),
    })
    .await;

    assert_eq!(fetch(&mut [source]).await, Ok(package()));
    assert_eq!(requests.lock().unwrap().len(), SIZE / MIN_PROGRESS);
}

#[tokio::test]
async fn a_server_without_ranges_that_keeps_dropping_gives_up() {
    let (source, requests) = serve(|_, _| whole(&package(), SIZE / 2)).await;

    assert_eq!(fetch(&mut [source]).await, Err(DownloadError::Unavailable));
    assert!(requests.lock().unwrap().len() <= 1 + 2 * ATTEMPTS as usize);
}

#[tokio::test]
async fn a_range_from_the_wrong_offset_is_discarded() {
    let (source, requests) = serve(|index, _| match index {
        0 => whole(&package(), SIZE / 2),
        1 => rest(&package(), SIZE / 4, SIZE / 4),
        _ => whole(&package(), SIZE),
    })
    .await;

    assert_eq!(fetch(&mut [source]).await, Ok(package()));
    assert_eq!(range_start(&requests.lock().unwrap()[2]), None);
}

#[tokio::test]
async fn an_unreachable_source_hands_over_after_one_connection() {
    let (first, first_requests) = serve(|_, _| status("503 Service Unavailable")).await;
    let (second, _) = serve(|_, _| whole(&package(), SIZE)).await;

    assert_eq!(fetch(&mut [first, second]).await, Ok(package()));
    assert_eq!(first_requests.lock().unwrap().len(), 1);
}

#[tokio::test]
async fn a_missing_mirror_does_not_stop_the_first_source_from_recovering() {
    let (first, _) = serve(|index, _| match index {
        0 | 1 => status("503 Service Unavailable"),
        _ => whole(&package(), SIZE),
    })
    .await;
    let (mirror, mirror_requests) = serve(|_, _| status("404 Not Found")).await;

    assert_eq!(fetch(&mut [first, mirror]).await, Ok(package()));
    assert_eq!(mirror_requests.lock().unwrap().len(), 1);
}

#[tokio::test]
async fn a_damaged_package_is_replaced_by_the_other_source() {
    let (first, _) = serve(|_, _| whole(&vec![7; SIZE], SIZE)).await;
    let (second, requests) = serve(|_, _| whole(&package(), SIZE)).await;

    assert_eq!(fetch(&mut [first, second]).await, Ok(package()));
    assert_eq!(range_start(&requests.lock().unwrap()[0]), None);
}

#[tokio::test]
async fn a_package_no_source_can_prove_is_rejected() {
    let (first, _) = serve(|_, _| whole(&vec![7; SIZE], SIZE)).await;
    let (mirror, _) = serve(|_, _| status("404 Not Found")).await;

    assert_eq!(
        fetch(&mut [first, mirror]).await,
        Err(DownloadError::Rejected)
    );
}

#[tokio::test]
async fn a_failed_download_continues_the_next_time() {
    let (source, requests) = serve(|index, request| match (index, range_start(request)) {
        (0, _) => whole(&package(), SIZE / 2),
        (index, Some(start)) if index > 2 * ATTEMPTS as usize => {
            rest(&package(), start, SIZE - start)
        }
        _ => status("503 Service Unavailable"),
    })
    .await;
    let mut sources = [source];

    assert_eq!(fetch(&mut sources).await, Err(DownloadError::Unavailable));
    assert_eq!(sources[0].received(), SIZE / 2);
    assert_eq!(fetch(&mut sources).await, Ok(package()));
    assert_eq!(
        range_start(requests.lock().unwrap().last().unwrap()),
        Some(SIZE / 2)
    );
}
