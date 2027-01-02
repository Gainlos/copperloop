"""Strict JSON contract for the additive status indicator. No edit operations on old objects."""

import json
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from itertools import pairwise

from ..functional.fixture import InvalidArtifact
from .electrical import LEDS, RESISTORS
from .spec import DIRECTIONS, D, R

LIMIT = 8192


def require(valid, message):
    if not valid:
        raise InvalidArtifact(message)


def point(p):
    return (
        isinstance(p, list)
        and len(p) == 2
        and all(type(x) in (float, int) and 1 <= x <= 400 and x == round(x, 6) for x in p)
    )


def validate(data):
    require(isinstance(data, dict), "expected_patch")
    if data == {}:
        return data
    require(data.keys() == {"resistor", "led", "reverse", "place", "paths"}, "patch_fields")
    require(
        isinstance(data["resistor"], str)
        and data["resistor"] in RESISTORS
        and isinstance(data["led"], str)
        and data["led"] in LEDS,
        "unknown_stock",
    )
    require(type(data["reverse"]) is bool, "polarity")
    place = data["place"]
    require(isinstance(place, dict) and place.keys() == {R, D}, "placement")
    for loc in place.values():
        require(
            isinstance(loc, list)
            and len(loc) == 3
            and point(loc[:2])
            and isinstance(loc[2], str)
            and loc[2] in DIRECTIONS,
            "location",
        )
    paths = data["paths"]
    require(isinstance(paths, list) and len(paths) == 3, "paths")
    axis_nm = diagonal_nm = 0
    for path in paths:
        require(
            isinstance(path, list) and (not path or 2 <= len(path) <= 17) and all(map(point, path)),
            "path",
        )
        for (x, y), (u, v) in pairwise(path):
            # Each endpoint is already restricted to the nm grid. Quantize
            # before subtraction so equal displacements at different origins agree.
            dx = abs(round(x * 1_000_000) - round(u * 1_000_000))
            dy = abs(round(y * 1_000_000) - round(v * 1_000_000))
            require(max(dx, dy) >= 10_000 and (not dx or not dy or dx == dy), "direction")
            if dx and dy:
                diagonal_nm += dx
            else:
                axis_nm += dx + dy
    # axis + sqrt(2) * diagonal <= 42 mm, compared without rounding.
    available = 42_000_000 - axis_nm
    require(available >= 0 and 2 * diagonal_nm**2 <= available**2, "copper_budget")
    return data


def _coordinate(token):
    # Check the JSON decimal before conversion to float could hide a sub-nm digit.
    try:
        value = Decimal(token)
        require(
            1 <= value <= 400 and value == value.quantize(Decimal("0.000001")),
            "coordinate_precision",
        )
    except InvalidOperation as exc:
        raise InvalidArtifact("coordinate_precision") from exc
    return float(value)


def read(path):
    require(not path.is_symlink() and path.is_file(), "missing_or_linked_patch")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "patch_limit")

    def unique(pairs):
        require(len(pairs) == len(dict(pairs)), "duplicate_key")
        return dict(pairs)

    try:
        return validate(json.loads(raw, object_pairs_hook=unique, parse_float=_coordinate)), sha256(
            raw
        ).hexdigest()
    except InvalidArtifact:
        raise
    except (ValueError, RecursionError) as exc:
        raise InvalidArtifact("invalid_json") from exc
