"""Shared data models for Meowcal-Sub-2."""

from dataclasses import dataclass, field
from functools import cached_property
from typing import TYPE_CHECKING, Literal

from meocosub2.match_status import MatchState

if TYPE_CHECKING:
    from meocosub2.presentation import PresentationTrack
    from meocosub2.source_track import SourceTrackTranslation


@dataclass
class SubtitleLine:
    index: int
    start_ms: int
    end_ms: int
    text: str
    translated: str = ""
    translation_source: Literal["human", "model"] = "human"


@dataclass
class SubtitlePair:
    source_lines: list[SubtitleLine]
    target_lines: list[SubtitleLine] = field(default_factory=list)

    @cached_property
    def presentation(self) -> "PresentationTrack":
        from meocosub2.presentation import PresentationTrack

        return PresentationTrack(self.source_lines, self.target_lines)

    @cached_property
    def source_translation(self) -> "SourceTrackTranslation | None":
        from meocosub2.source_track import SourceTrackTranslation

        if (
            not self.source_lines
            or self.target_lines
            or any(
                line.translated and line.translation_source == "human" for line in self.source_lines
            )
        ):
            return None
        return SourceTrackTranslation(self.source_lines)


@dataclass
class SourceSubtitleCandidate:
    result_id: str
    file_name: str
    provider: str
    language: str
    path: str
    pair: SubtitlePair


@dataclass
class MatchResult:
    line_index: int
    score: float
    source_text: str
    target_text: str
    start_ms: int = 0
    # How many subtitle lines the read covered. A file that splits one on-screen
    # cue across two cues is matched as the pair, and answers with both.
    span: int = 1
    # Whether every line the read covered already has a target-language line
    # paired with it. When it does not, the session translates instead.
    translated: bool = False
    # Which signals agreed on this line: "text", "semantic", or "both". The
    # clock treats a line both signals picked as evidence enough to anchor on.
    confidence: str = ""
    # Whether this one read is enough to know that the file belongs to the video.
    telling: bool = False


@dataclass
class SearchRequest:
    title: str
    source_language: str
    target_language: str
    correlation_id: str | None = None


@dataclass
class AppProgress:
    stage: str = ""
    message: str = ""
    current: int = 0
    total: int = 0


@dataclass
class TargetAlignment:
    """How much of the source file one target candidate answers."""

    result_id: str
    file_name: str
    unpaired_cues: int
    unpaired_ms: int
    chosen: bool = False


@dataclass
class GapFillProgress:
    """How far the model has got through the cues the target file left unpaired.

    Counted while the session is still being set up, so the prep card can say
    what it is costing rather than showing a number that quietly stops being
    true.
    """

    filled: int = 0
    total: int = 0
    active: bool = False


@dataclass
class SubtitleCheck:
    """Automatic preparation of a playback track; the source file is unchanged."""

    file_name: str
    duplicates_removed: int = 0
    empty_removed: int = 0
    drawings_removed: int = 0
    reordered: bool = False


@dataclass
class PreparedSession:
    session_id: str
    title: str
    source_language: str
    target_language: str
    resolved_source_language: str
    source_language_mode: Literal["exact", "family_fallback"]
    session_mode: Literal["subtitle_pair", "ocr_fallback", "auto_candidates"] = "subtitle_pair"
    target_match_mode: Literal[
        "subtitle_file",
        "source_own_translation",
        "local_translation",
        "target_subtitle_match",
        "direct_translation",
        "auto_subtitle_file",
        "auto_live_translation",
    ] = "subtitle_file"
    feature_id: str | None = None
    source_file_id: str | None = None
    source_file_name: str | None = None
    source_summary: str | None = None
    source_provider: str | None = None
    source_path: str | None = None
    source_line_count: int = 0
    target_file_id: str | None = None
    target_file_name: str | None = None
    target_provider: str | None = None
    target_path: str | None = None
    target_line_count: int = 0
    translated_line_count: int = 0
    used_translation: bool = False
    source_candidate_count: int = 0
    target_candidate_count: int = 0
    # What the chosen target file leaves for the model, and how the other
    # candidates for this episode would have compared. Best first.
    target_alignment: list[TargetAlignment] = field(default_factory=list)
    target_clock_unverified: bool = False
    subtitle_checks: list[SubtitleCheck] = field(default_factory=list)


@dataclass
class AppStateSnapshot:
    status: Literal["idle", "searching", "preparing", "running", "stopping", "error"] = "idle"
    title: str = ""
    source_language: str = "en"
    target_language: str = "zh"
    search_results: list[dict[str, object]] = field(default_factory=list)
    search_matches: list[dict[str, object]] = field(default_factory=list)
    search_works: list[dict[str, object]] = field(default_factory=list)
    selected_feature_id: str | None = None
    selected_source_file_id: str | None = None
    selected_target_file_id: str | None = None
    prepared_session: PreparedSession | None = None
    progress: AppProgress = field(default_factory=AppProgress)
    last_subtitle: str = ""
    last_subtitle_source: str = "matched"
    subtitle_match: MatchState = "matching"
    error_message: str = ""
    warning_message: str = ""
    gap_fill: GapFillProgress | None = None


@dataclass
class AppWebSocketEvent:
    type: Literal["state", "progress", "subtitle", "style", "error"]
    payload: dict[str, object]


@dataclass
class PreparedRuntime:
    session_mode: Literal["subtitle_pair", "ocr_fallback", "auto_candidates"]
    target_lines: list[SubtitleLine] = field(default_factory=list)
    feature_id: str | None = None
    source_candidates: list[SourceSubtitleCandidate] = field(default_factory=list)

    @property
    def needs_live_translation(self) -> bool:
        """Whether the session has to translate on screen rather than read a paired file."""
        if not self.source_candidates:
            return True
        return any(
            not candidate.pair.presentation.has_answer(line)
            for candidate in self.source_candidates
            for line in candidate.pair.source_lines
        )
