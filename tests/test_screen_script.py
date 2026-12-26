"""The screen is read in the Chinese script of the subtitle file."""

import asyncio
from dataclasses import replace

import pytest

from meocosub2.capture import OcrResolution
from tests.test_controller import _pair_controller, _srt

TRADITIONAL = _srt("我們還在等他回來", "你聽見樓上的聲音了嗎")
SIMPLIFIED = _srt("我们还在等他回来", "你听见楼上的声音了吗")


@pytest.mark.parametrize(
    ("chosen", "file", "read_as"),
    [
        ("zh", TRADITIONAL, "zh-Hant"),
        ("zh", SIMPLIFIED, "zh-Hans"),
        # The viewer's own choice of Traditional stays, whatever the file holds.
        ("zht", SIMPLIFIED, "zh-Hant"),
        ("ja", TRADITIONAL, "ja"),
    ],
)
async def test_a_traditional_file_brings_the_traditional_reader(
    tmp_path, mocker, chosen, file, read_as
) -> None:
    controller, _, _ = _pair_controller(tmp_path, mocker, source_srt=file)
    controller.config = replace(
        controller.config, source_language=chosen, capture_region=[0, 0, 100, 100]
    )
    # The site calls every file Simplified, as they often do.
    for result in controller._search_catalog.results:
        result.language = "zh"
    prepare_ocr = mocker.patch(
        "meocosub2.overlay.controller.prepare_ocr",
        new_callable=mocker.AsyncMock,
        return_value=OcrResolution(read_as, read_as),
    )
    ran_with = []

    async def run(_runtime, config) -> None:
        ran_with.append(config.ocr_source)
        await asyncio.Event().wait()

    mocker.patch.object(controller, "_run_sync_loop", new=run)

    await controller.prepare_session(
        mode="subtitle_pair",
        feature_id="match-1",
        source_file_id="result-1",
        target_file_id="result-2",
    )
    told = "in Traditional Chinese" in controller.state_snapshot()["warning_message"]
    await controller.start_session()
    await asyncio.sleep(0)
    await controller.stop_session()

    assert prepare_ocr.await_args.args[0] == read_as
    assert ran_with == [read_as]
    assert told == (chosen == "zh" and read_as == "zh-Hant")
    assert controller.config.source_language == chosen
