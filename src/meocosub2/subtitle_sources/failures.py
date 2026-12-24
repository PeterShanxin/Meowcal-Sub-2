"""What went wrong at a subtitle site, in words the viewer can act on.

A provider raises whatever its transport or parser raised. This module decides
which of a few situations that was, so every site explains the same situation in
the same sentence. The original error stays available as a technical detail.
"""

from __future__ import annotations

import json
import re
import zipfile
import zlib
from pathlib import Path
from typing import Literal
from urllib.parse import quote, quote_plus

import httpx

from meocosub2.errors import SubtitleSourceError

FailureKind = Literal[
    "key",
    "limit",
    "busy",
    "offline",
    "timeout",
    "outage",
    "blocked",
    "unreadable",
    "short",
    "missing",
    "damaged",
    "disk",
]

MAX_DETAIL_CHARS = 300
_SECRET_PARAMETER = re.compile(r"([?&](?:api[_-]?key|token|apikey)=)[^&\s'\"<>]+", re.IGNORECASE)
# What a file opens with, comments aside: a cue may quote HTML and still be a cue.
_PAGE = re.compile(
    rb"[\s\xef\xbb\xbf]*(?:<\?xml[^>]*>\s*|<!--(?:(?!-->).)*-->\s*)*<(?:!doctype html|html[\s>])",
    re.IGNORECASE | re.DOTALL,
)
_ARCHIVES = (b"PK\x03\x04", b"Rar!", b"7z\xbc\xaf", b"\x1f\x8b")
# An arrow, an ASS event, a line that opens with a time or a frame, or the root of a
# caption file. Whether the rest can be read is for the loader to say: this only tells
# a subtitle from an error message, which may well name a time too.
_TIMING = re.compile(
    rb"-->|^dialogue:|^[^\w\n\"']*\d{1,2}:\d\d|^[\[{]\d+[\]}]|<sync\b|<(?:\w+:)?tt[\s>]",
    re.IGNORECASE | re.MULTILINE,
)


class SiteAnswerError(SubtitleSourceError):
    """A site answered with a refusal of its own. The provider knows what it means."""

    def __init__(self, message: str, kind: FailureKind = "outage") -> None:
        super().__init__(message)
        self.kind = kind


class DamagedFileError(SubtitleSourceError):
    """A download arrived, and there is no subtitle in it."""


class SourceFailure(SubtitleSourceError):
    """One site's failure. The text is for the viewer, `detail` is for a report."""

    def __init__(self, site: str, label: str, kind: FailureKind, detail: str) -> None:
        super().__init__(_failure_message(kind, label))
        self.site = site
        self.kind = kind
        self.detail = detail

    def payload(self) -> dict[str, str]:
        return {
            "site": self.site,
            "kind": self.kind,
            "message": str(self),
            "detail": self.detail,
        }


class SourcesFailedError(SubtitleSourceError):
    """Nothing to show, and at least one site is the reason."""

    def __init__(self, failures: list[SourceFailure]) -> None:
        super().__init__(" ".join(str(failure) for failure in failures))
        self.failures = failures


#: The last failure at each site since the viewer's last search, for the studio to detail.
recent_failures: dict[str, SourceFailure] = {}


def explain(
    site: str, label: str, error: Exception, key: str, *, downloading: bool = False
) -> SourceFailure:
    """The failure to show for an error a provider raised, without the key it used."""
    return SourceFailure(site, label, _kind(error, downloading), safe_detail(error, key))


def safe_detail(error: Exception, key: str) -> str:
    """What the error says, fit for a log and for the screen."""
    detail = _detail(error)
    # An error can quote the key as it was sent: escaped, or encoded for an address.
    for form in {key, ascii(key)[1:-1], quote(key, safe=""), quote_plus(key)} - {""}:
        detail = detail.replace(form, "[redacted]")
    return detail[:MAX_DETAIL_CHARS]


def require_file(response: httpx.Response) -> None:
    """Raise when a file host refuses. It never sees a key, so the link is to blame."""
    if response.status_code in {401, 403, 404, 410}:
        raise SiteAnswerError(f"HTTP {response.status_code} for the file link", "missing")
    response.raise_for_status()


def check_downloaded_file(path: Path) -> Path:
    """The download, unless it is not a subtitle. Then it is refused and forgotten.

    The providers cache by result, so a filter page or half an archive that stayed
    on disk would be offered as this subtitle on every later attempt.
    """
    # UTF-16 files are the same text with a zero between the letters.
    content = path.read_bytes().replace(b"\0", b"").replace(b"\r", b"\n")
    page = _PAGE.match(content)
    if _TIMING.search(content) and not page and not content.startswith(_ARCHIVES):
        return path
    path.unlink()
    if page:
        raise SiteAnswerError("A web page came instead of a file", "blocked")
    raise DamagedFileError("The downloaded file holds no subtitle cues.")


def _is_page(response: httpx.Response) -> bool:
    return _PAGE.match(response.content) is not None


def _status_code(error: Exception) -> int | None:
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    return status if isinstance(status, int) else None


def _detail(error: Exception) -> str:
    # httpx ends its message with a line that links to a page about the status.
    text = str(error).split("\nFor more information", 1)[0].strip()
    text = _SECRET_PARAMETER.sub(r"\1[redacted]", text) or type(error).__name__
    status = _status_code(error)
    if status is not None and str(status) not in text:
        text = f"HTTP {status}: {text}"
    return text


def _kind(error: Exception, downloading: bool) -> FailureKind:
    status = _status_code(error)
    if status is not None:
        return _kind_for_status(status, error, downloading)
    if isinstance(error, SiteAnswerError):
        return error.kind
    # The key goes out in a header at one site, and a header cannot carry just any text.
    if isinstance(error, httpx.LocalProtocolError | UnicodeEncodeError):
        return "key"
    if isinstance(error, httpx.TooManyRedirects):
        return "blocked"
    if isinstance(error, httpx.TransportError):
        waited = isinstance(error, httpx.TimeoutException)
        return "timeout" if waited and not isinstance(error, httpx.ConnectTimeout) else "offline"
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, json.JSONDecodeError):
        return "blocked" if error.doc.lstrip().startswith("<") else "unreadable"
    if isinstance(error, UnicodeDecodeError):
        return "blocked" if error.object.lstrip().startswith(b"<") else "unreadable"
    if isinstance(error, OSError):
        return "disk"
    if isinstance(error, DamagedFileError | zipfile.BadZipFile | zlib.error):
        return "damaged"
    # Neither an archive without a subtitle nor a locked one names a type of its own.
    if downloading and isinstance(error, ValueError | RuntimeError):
        return "damaged"
    # What is left while downloading is a listing without the file it named.
    return "missing" if downloading else "unreadable"


def _kind_for_status(status: int, error: Exception, downloading: bool) -> FailureKind:
    if status in {401, 403}:
        # The sites explain a refused key in JSON. A page is a filter on the way there.
        response = getattr(error, "response", None)
        return "blocked" if response is not None and _is_page(response) else "key"
    if status == 406:
        return "limit"
    if status == 429:
        return "busy"
    return "missing" if downloading and status in {404, 410} else "outage"


def _failure_message(kind: FailureKind, site: str) -> str:
    if kind == "key":
        return f"{site} did not accept your key. Copy it from your {site} account again, then check it in Settings."
    if kind == "limit":
        return f"You have used up today's free limit at {site}. It resets within a day."
    if kind == "busy":
        return f"{site} is getting too many requests. Wait a minute, then try again."
    if kind == "offline":
        return f"Could not connect to {site}. Check your internet connection, then try again."
    if kind == "timeout":
        return f"{site} is taking too long to answer. Try again in a few minutes."
    if kind == "blocked":
        return f"A web page came back instead of an answer from {site}. Your network may need a sign-in or block the site. Try another network."
    if kind == "short":
        return f"{site} cannot search for a title this short. Try its name in another language."
    if kind == "missing":
        return f"{site} did not give out this file. Pick another one."
    if kind == "damaged":
        return f"Meowcal cannot read the file from {site}. Pick another one."
    if kind == "disk":
        return f"The file from {site} could not be saved on this computer. Check the free disk space, then try again."
    if kind == "unreadable":
        return f"{site} sent an answer that Meowcal could not read. Try again later."
    return f"{site} has a problem on its side, not on yours. Try again later."
