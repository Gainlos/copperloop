"""Public participant inputs. Station indices and loads describe the test fixture."""

from dataclasses import asdict

from ..blind.workorder import canonical, parse
from . import limits


def spec(profile="balanced", mode="joint", pair=False, budget=1_000_000):
    ports = {"A": [[i, i] for i in range(1, 11)]}
    if pair:
        ports["B"] = [[i, 40 + i] for i in range(1, 11)]
    return parse(
        canonical(
            dict(
                fixture=asdict(limits.fixture(profile)),
                supply_v=limits.SUPPLY_V,
                res_scale=limits.RES_SCALE,
                cap_scale=limits.CAP_SCALE,
                resistors_k=limits.RESISTORS,
                capacitors_pf=limits.CAPS,
                shapes=limits.SHAPES,
                sites=ports,
                mode=mode,
                budget=budget,
            )
        )
    )
