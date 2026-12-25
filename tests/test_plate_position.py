from dataclasses import replace

import pytest

from meocosub2.config import (
    AppConfig,
    config_from_payload,
    config_to_payload,
    load_config,
    save_config,
)

PLACE = {"x": 0.42, "y": 0.18, "edge": "bottom"}


def test_a_moved_plate_is_remembered_until_it_is_put_back(tmp_path):
    path = tmp_path / "config.toml"
    moved = config_from_payload({"plate": {"position": PLACE}}, fallback=AppConfig())
    save_config(moved, path)
    assert load_config(path).plate_position == PLACE

    save_config(config_from_payload({"plate": {"position": None}}, fallback=moved), path)
    assert load_config(path).plate_position is None


def test_other_changes_leave_the_plate_where_it_is():
    moved = replace(AppConfig(), plate_position=PLACE)
    region = config_from_payload({"capture": {"region": [1, 2, 300, 40]}}, fallback=moved)
    assert region.plate_position == PLACE
    assert config_to_payload(region)["plate"] == {"position": PLACE}


@pytest.mark.parametrize(
    "damaged",
    [
        {},
        "bottom",
        {"x": 0.5, "y": 0.5},
        {"x": 0.5, "y": 0.5, "edge": "left"},
        {"x": "0.5", "y": 0.5, "edge": "top"},
        {"x": True, "y": 0.5, "edge": "top"},
        {"x": float("nan"), "y": 0.5, "edge": "top"},
    ],
)
def test_a_damaged_place_puts_the_plate_beside_the_region(damaged):
    loaded = config_from_payload({"plate": {"position": damaged}}, fallback=AppConfig())
    assert loaded.plate_position is None


def test_a_place_off_the_screen_is_brought_to_its_side():
    loaded = config_from_payload({"plate": {"position": {"x": -3, "y": 9, "edge": "top"}}})
    assert loaded.plate_position == {"x": 0.0, "y": 1.0, "edge": "top"}
