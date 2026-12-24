"""Stand-ins for the three subtitle sites, on the wire format each one answers with.

The providers run unchanged against them, so a test can fail a site in every way
the real one fails without a network or an account.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from dataclasses import dataclass, field

import httpx

KEYS = {
    "opensubtitles": "Qm4tVx81LrKd0sPz",
    "subdl": "sd-6b1f0e27c9a4",
    "assrt": "hT7wZk29ncQe5RbY",
}
HOSTS = {
    "api.opensubtitles.com": ("opensubtitles", "search"),
    "dl.opensubtitles.com": ("opensubtitles", "file"),
    "api.subdl.com": ("subdl", "search"),
    "dl.subdl.com": ("subdl", "file"),
    "api.assrt.net": ("assrt", "search"),
    "file1.assrt.net": ("assrt", "file"),
}
#: Every way a site can fail that the studio has to explain.
FAILURES = (
    "offline",
    "timeout",
    "slow",
    "401",
    "403",
    "404",
    "406",
    "429",
    "500",
    "empty",
    "html",
    "incomplete",
    "damaged",
)
TITLE = "Paper Lanterns"
YEAR = 2021
CHINESE_TITLE = "纸灯笼"
# Each site names a language in its own way.
LANGUAGES = {
    "en": ("en", "EN", "英文"),
    "zh": ("zh-CN", "ZH", "简体"),
    "ja": ("ja", "JA", "日文"),
}
BLOCK_PAGE = (
    "<!DOCTYPE html><html><head><title>Web filter</title></head>"
    "<body><h1>Access to this site is blocked by your organisation.</h1></body></html>"
)
CUES = "1\n00:00:01,000 --> 00:00:03,000\n{}\n\n2\n00:00:04,000 --> 00:00:06,000\n{}\n"
DIALOGUE = {
    "en": ("The lanterns are lit.", "Then we are not too late."),
    "zh": ("灯笼已经点亮了。", "那我们还不算太晚。"),
    "ja": ("灯籠に火がともった。", "まだ間に合うね。"),
}


@dataclass
class SubtitleSites:
    """Answers for all three sites. `search` and `file` hold what goes wrong at each."""

    search: dict[str, str] = field(default_factory=dict)
    file: dict[str, str] = field(default_factory=dict)
    slow_s: float = 0.2
    requests: list[httpx.Request] = field(default_factory=list)

    def install(self, monkeypatch) -> SubtitleSites:
        """Route every HTTP client the providers open to these sites."""
        original = httpx.AsyncClient.__init__
        sites = self

        def connect(client, *args, **kwargs):
            kwargs.setdefault("transport", httpx.MockTransport(sites.answer))
            original(client, *args, **kwargs)

        monkeypatch.setattr(httpx.AsyncClient, "__init__", connect)
        return self

    async def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        site, part = HOSTS[request.url.host]
        # OpenSubtitles meters the call that names the file, not the file itself.
        if request.url.path.endswith(("/download", "/sub/detail")):
            part = "file"
        failure = (self.search if part == "search" else self.file).get(site)
        if failure == "slow":
            await asyncio.sleep(self.slow_s)
        elif failure:
            broken = _failure(site, part, failure, request)
            if broken is not None:
                return broken
        if site == "opensubtitles":
            return _opensubtitles(request)
        return _subdl(request) if site == "subdl" else _assrt(request)

    @property
    def downloads(self) -> int:
        """Requests that count against what a site lets an account download."""
        return sum(
            HOSTS[item.url.host][1] == "file" or item.url.path.endswith(("/download", "/detail"))
            for item in self.requests
        )


def _failure(site: str, part: str, failure: str, request: httpx.Request) -> httpx.Response | None:
    if failure == "offline":
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed", request=request)
    if failure == "timeout":
        raise httpx.ReadTimeout("", request=request)
    if failure == "html":
        return httpx.Response(200, html=BLOCK_PAGE)
    if failure == "incomplete":
        return httpx.Response(200, json={"status": 0} if site == "assrt" else {"status": True})
    if failure == "empty":
        return _nothing(site) if part == "search" else httpx.Response(200, content=b"")
    if failure == "damaged":
        # Only a finished file can be damaged, so the lookup before it still answers.
        whole = _archive("en")
        named = request.url.host in {"dl.opensubtitles.com", "dl.subdl.com", "file1.assrt.net"}
        return httpx.Response(200, content=whole[: len(whole) // 2]) if named else None
    status = int(failure)
    return httpx.Response(status, json=_error_body(site, status))


def _error_body(site: str, status: int) -> dict[str, object]:
    if site == "opensubtitles":
        return {
            401: {"message": "Unauthorized"},
            403: {"message": "You cannot consume this service"},
            406: {
                "requests": 21,
                "remaining": -1,
                "message": "You have downloaded your allowed 20 subtitles for 24h.",
                "reset_time": "07 hours and 30 minutes",
            },
            429: {"message": "Throttle limit reached. Retry later."},
        }.get(status, {"message": f"Error {status}"})
    if site == "subdl":
        return {"status": False, "error": {403: "Invalid API key"}.get(status, f"error {status}")}
    return {"status": 30000, "errmsg": f"error {status}"}


def _nothing(site: str) -> httpx.Response:
    if site == "opensubtitles":
        return httpx.Response(200, json={"total_pages": 0, "total_count": 0, "data": []})
    if site == "subdl":
        return httpx.Response(200, json={"status": False, "error": "can't find movie or tv"})
    return httpx.Response(200, json={"status": 0, "sub": {"action": "search", "subs": []}})


def _asks_for_title(query: str) -> bool:
    wanted = "".join(query.casefold().split())
    return wanted in {"paperlanterns", "paperlantern", "paperlanterns2021"}


def _opensubtitles(request: httpx.Request) -> httpx.Response:
    if request.url.host == "dl.opensubtitles.com":
        return _file(request.url.path.rsplit(".", 2)[1])
    if request.headers.get("Api-Key") != KEYS["opensubtitles"]:
        return httpx.Response(403, json=_error_body("opensubtitles", 403))
    path, params = request.url.path, request.url.params
    if path.endswith("/download"):
        file_id = json.loads(request.content)["file_id"]
        code = list(LANGUAGES)[file_id - 7001]
        link = f"https://dl.opensubtitles.com/en/download/Paper.Lanterns.{code}.srt"
        return httpx.Response(200, json={"link": link, "requests": 3, "remaining": 17})
    if path.endswith("/features"):
        if not _asks_for_title(params.get("query", "")):
            return _nothing("opensubtitles")
        feature = {
            "title": TITLE,
            "original_title": TITLE,
            "year": str(YEAR),
            "feature_type": "Movie",
            "imdb_id": 9990021,
            "subtitles_count": 12,
            "title_aka": [TITLE],
        }
        return httpx.Response(200, json={"data": [{"id": "501", "attributes": feature}]})
    if params.get("id") != "501" and not _asks_for_title(params.get("query", "")):
        return _nothing("opensubtitles")
    wanted = params.get("languages", "").casefold().split(",")
    data = [
        {
            "id": str(7001 + index),
            "attributes": {
                "language": tag,
                "download_count": 5400 - index,
                "feature_details": {
                    "feature_id": 501,
                    "feature_type": "Movie",
                    "title": TITLE,
                    "year": YEAR,
                    "imdb_id": 9990021,
                },
                "files": [
                    {"file_id": 7001 + index, "file_name": f"Paper.Lanterns.2021.1080p.{code}.srt"}
                ],
            },
        }
        for index, (code, (tag, _, _)) in enumerate(LANGUAGES.items())
        if tag.casefold() in wanted
    ]
    return httpx.Response(200, json={"total_pages": 1, "total_count": len(data), "data": data})


def _subdl(request: httpx.Request) -> httpx.Response:
    if request.url.host == "dl.subdl.com":
        code = request.url.path.rsplit("-", 1)[1].removesuffix(".zip")
        return httpx.Response(200, content=_archive(code))
    params = request.url.params
    if params.get("api_key") != KEYS["subdl"]:
        return httpx.Response(403, json=_error_body("subdl", 403))
    if params.get("sd_id") != "sd501" and not _asks_for_title(params.get("film_name", "")):
        return _nothing("subdl")
    wanted = params.get("languages", "").split(",")
    item = {"sd_id": "sd501", "type": "movie", "name": TITLE, "year": YEAR, "imdb_id": "tt9990021"}
    subtitles = [
        {
            "release_name": f"Paper.Lanterns.2021.WEB-DL.{code}",
            "name": f"Paper.Lanterns.2021.WEB-DL.{code}.zip",
            "language": name,
            "url": f"/subtitle/501-{code}.zip",
        }
        for code, (_, name, _) in LANGUAGES.items()
        if name in wanted
    ]
    return httpx.Response(200, json={"status": True, "results": [item], "subtitles": subtitles})


def _assrt(request: httpx.Request) -> httpx.Response:
    if request.url.host == "file1.assrt.net":
        return _file(request.url.path.rsplit(".", 2)[1])
    params = request.url.params
    if params.get("token") != KEYS["assrt"]:
        return httpx.Response(200, json={"status": 20001, "errmsg": "invalid token"})
    path = request.url.path
    if path.endswith("/user/quota"):
        return httpx.Response(200, json={"status": 0, "user": {"action": "quota", "quota": 5}})
    query = params.get("q", "")
    if path.endswith("/search") and not (_asks_for_title(query) or query == CHINESE_TITLE):
        return _nothing("assrt")
    files = [
        {
            "f": f"Paper.Lanterns.2021.{code}.srt",
            "url": f"https://file1.assrt.net/onthefly/601/Paper.Lanterns.{code}.srt",
        }
        for code in LANGUAGES
    ]
    pack = {
        "id": 601,
        "native_name": f"{CHINESE_TITLE}/{TITLE}",
        "videoname": "Paper.Lanterns.2021.1080p",
        "lang": {"desc": " ".join(name for _, _, name in LANGUAGES.values())},
        "filelist": files,
    }
    return httpx.Response(200, json={"status": 0, "sub": {"subs": [pack]}})


def _file(code: str) -> httpx.Response:
    return httpx.Response(200, content=CUES.format(*DIALOGUE[code]).encode())


def _archive(code: str) -> bytes:
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr(f"Paper.Lanterns.2021.{code}.srt", CUES.format(*DIALOGUE[code]))
    return content.getvalue()
