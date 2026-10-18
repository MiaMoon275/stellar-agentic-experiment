"""Collision envelopes mirrored from the authoritative docs/scales.md guide."""

from types import MappingProxyType


SHIP_CLASS_ENVELOPES_M = MappingProxyType({
    "S": (8.0, 7.0, 3.0),
    "M": (13.0, 12.0, 6.0),
    "L": (42.0, 14.0, 14.0),
})


def minimum_highway_passage_radius() -> float:
    """Three Medium ships plus four quarter-width clearances require 2 * width."""
    medium_width = SHIP_CLASS_ENVELOPES_M["M"][1]
    clear_gap = medium_width / 4.0
    return 1.5 * medium_width + 2.0 * clear_gap


def default_highway_gate_straight_length() -> float:
    """Keep a full Medium ship length centered on the gate plane while straight."""
    medium_depth = SHIP_CLASS_ENVELOPES_M["M"][0]
    return medium_depth / 2.0
