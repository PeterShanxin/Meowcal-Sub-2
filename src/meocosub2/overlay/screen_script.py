"""Which Chinese script the screen is read in while a subtitle file is followed."""

from dataclasses import replace

from meocosub2.bilingual import is_written_in
from meocosub2.config import AppConfig
from meocosub2.models import PreparedRuntime


def reads_traditional(config: AppConfig, runtime: PreparedRuntime) -> bool:
    """Whether the files call for the Traditional reader although Simplified is set.

    Judged by the text, because sites label files in the wrong script. The other
    way round changes nothing: the Traditional reader also reads Simplified text.
    """
    return (
        config.source_language == "zh"
        and bool(runtime.source_candidates)
        and all(
            is_written_in([line.text for line in candidate.pair.source_lines], "zht")
            for candidate in runtime.source_candidates
        )
    )


def reading_config(config: AppConfig, runtime: PreparedRuntime) -> AppConfig:
    return replace(config, source_language="zht") if reads_traditional(config, runtime) else config
