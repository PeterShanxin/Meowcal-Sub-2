//! Fetches one signed package from whichever source delivers it.
//!
//! A connection that drops or goes quiet resumes from the last byte received.
//! Each source keeps its own bytes, so a damaged copy never ends up inside
//! another source's package, and a caller that holds on to the sources can
//! continue a failed download later.

use reqwest::header::{
    HeaderValue, ACCEPT_ENCODING, CONTENT_RANGE, ETAG, IF_RANGE, LAST_MODIFIED, RANGE,
};
use reqwest::{Client, Response, StatusCode};
use std::time::Duration;
use url::Url;

/// Requests in a row that bring nothing new before a source is left for the next.
const ATTEMPTS: u32 = 4;
/// Below this, a request counts as bringing nothing new. A server that ignores
/// `Range` and keeps dropping the connection would otherwise never end.
const MIN_PROGRESS: usize = 64 * 1024;
const FIRST_RETRY_DELAY: Duration = if cfg!(test) {
    Duration::from_millis(5)
} else {
    Duration::from_secs(2)
};

#[derive(Debug, PartialEq)]
pub(super) enum DownloadError {
    Unavailable,
    /// A whole package arrived and failed verification.
    Rejected,
}

enum Step {
    Complete,
    Interrupted,
    Refused,
}

pub(super) struct Source {
    pub(super) url: Url,
    bytes: Vec<u8>,
    total: Option<usize>,
    validator: Option<HeaderValue>,
    pub(super) last_error: String,
}

impl Source {
    pub(super) fn new(url: Url) -> Self {
        Self {
            url,
            bytes: Vec::new(),
            total: None,
            validator: None,
            last_error: String::new(),
        }
    }

    pub(super) fn received(&self) -> usize {
        self.bytes.len()
    }

    fn restart(&mut self) {
        self.bytes.clear();
        self.total = None;
        self.validator = None;
    }

    /// Whether the whole file arrived. A source that has delivered nothing gets
    /// `patience` requests; one that holds part of the file gets all of them.
    async fn fetch(
        &mut self,
        client: &Client,
        patience: u32,
        report: &mut impl FnMut(usize, Option<usize>),
    ) -> bool {
        let mut best = self.bytes.len();
        let mut failures = 0;
        let mut delay = FIRST_RETRY_DELAY;
        loop {
            match self.request(client, report).await {
                Step::Complete => return true,
                Step::Refused => return false,
                Step::Interrupted => {}
            }
            if self.bytes.len() >= best + MIN_PROGRESS {
                best = self.bytes.len();
                failures = 0;
                delay = FIRST_RETRY_DELAY;
            } else {
                failures += 1;
            }
            let limit = if self.bytes.is_empty() {
                patience
            } else {
                ATTEMPTS
            };
            if failures >= limit {
                return false;
            }
            tokio::time::sleep(delay).await;
            delay *= 2;
        }
    }

    async fn request(
        &mut self,
        client: &Client,
        report: &mut impl FnMut(usize, Option<usize>),
    ) -> Step {
        let offset = self.bytes.len();
        let mut request = client
            .get(self.url.clone())
            .header(ACCEPT_ENCODING, "identity");
        if offset > 0 {
            request = request.header(RANGE, format!("bytes={offset}-"));
            if let Some(validator) = &self.validator {
                request = request.header(IF_RANGE, validator.clone());
            }
        }
        let mut response = match request.send().await {
            Ok(response) => response,
            Err(error) => {
                self.last_error = error.without_url().to_string();
                return Step::Interrupted;
            }
        };
        let status = response.status();
        match status {
            StatusCode::OK => {
                self.restart();
                self.total = response
                    .content_length()
                    .and_then(|length| usize::try_from(length).ok());
                self.validator = validator(&response);
            }
            StatusCode::PARTIAL_CONTENT if self.continued_by(&response) => {}
            StatusCode::PARTIAL_CONTENT | StatusCode::RANGE_NOT_SATISFIABLE => {
                self.last_error = "The server sent a range that does not continue the file".into();
                self.restart();
                return Step::Interrupted;
            }
            _ => {
                self.last_error = format!("HTTP {}", status.as_u16());
                let temporary = status.is_server_error()
                    || matches!(
                        status,
                        StatusCode::REQUEST_TIMEOUT | StatusCode::TOO_MANY_REQUESTS
                    );
                return if temporary {
                    Step::Interrupted
                } else {
                    Step::Refused
                };
            }
        }
        loop {
            match response.chunk().await {
                Ok(Some(chunk)) => {
                    self.bytes.extend_from_slice(&chunk);
                    report(self.bytes.len(), self.total);
                }
                Ok(None) => break,
                Err(error) => {
                    self.last_error = error.without_url().to_string();
                    return Step::Interrupted;
                }
            }
        }
        match self.total {
            Some(total) if self.bytes.len() != total => {
                self.last_error = "The file ended early".into();
                Step::Interrupted
            }
            _ => Step::Complete,
        }
    }

    /// Whether a partial response starts at the held bytes and ends the same file.
    fn continued_by(&self, response: &Response) -> bool {
        let Some(total) = self.total else {
            return false;
        };
        let expected = format!(
            "bytes {}-{}/{total}",
            self.bytes.len(),
            total.saturating_sub(1)
        );
        response
            .headers()
            .get(CONTENT_RANGE)
            .is_some_and(|range| range.as_bytes() == expected.as_bytes())
    }
}

/// What identifies this exact file to `If-Range`: a strong entity tag, or the
/// modification time when there is none.
fn validator(response: &Response) -> Option<HeaderValue> {
    let headers = response.headers();
    headers
        .get(ETAG)
        .filter(|tag| !tag.as_bytes().starts_with(b"W/"))
        .or_else(|| headers.get(LAST_MODIFIED))
        .cloned()
}

/// The first package that `verify` accepts. Every source is asked once before
/// any unresponsive one is retried, so a blocked host costs one connection.
pub(super) async fn fetch_verified(
    client: &Client,
    sources: &mut [Source],
    verify: impl Fn(&[u8]) -> bool,
    mut report: impl FnMut(usize, Option<usize>),
) -> Result<Vec<u8>, DownloadError> {
    let mut outcome = DownloadError::Unavailable;
    for patience in [1, ATTEMPTS] {
        for source in sources.iter_mut() {
            if !source.fetch(client, patience, &mut report).await {
                continue;
            }
            let bytes = std::mem::take(&mut source.bytes);
            source.restart();
            if verify(&bytes) {
                return Ok(bytes);
            }
            source.last_error = "The package failed verification".into();
            outcome = DownloadError::Rejected;
        }
    }
    Err(outcome)
}

#[cfg(test)]
mod tests;
