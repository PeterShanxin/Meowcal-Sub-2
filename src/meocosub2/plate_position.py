"""Where the viewer left the subtitle plate."""

from __future__ import annotations

from math import isfinite

# Fractions of the monitor: the middle of the plate, and the edge of it that
# stays put when a line takes two rows. The shell owns what they mean on screen,
# in plate_pin.rs.
PlatePosition = dict[str, float | str]


def normalize_plate_position(value: object) -> PlatePosition | None:
    """A usable place, or None for the plate to go beside the capture region."""
    if not isinstance(value, dict) or value.get("edge") not in ("top", "bottom"):
        return None
    place = [value.get("x"), value.get("y")]
    if not all(
        isinstance(at, (int, float)) and not isinstance(at, bool) and isfinite(at) for at in place
    ):
        return None
    x, y = (min(1.0, max(0.0, float(at))) for at in place)
    return {"x": x, "y": y, "edge": value["edge"]}
