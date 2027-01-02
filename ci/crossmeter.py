"""Verify the entire feasible set, in three independent fixed shards."""

import argparse
from itertools import product
from pathlib import Path

from ci import leverboard
from copperloop.leverlab import fixture, model


def designs():
    return [x for x in product(*fixture.DOMAINS) if min(model.measure(x)) >= 0]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shard", type=int, choices=range(3))
    p.add_argument("out", type=Path)
    a = p.parse_args()
    leverboard.execute(a.out, designs()[a.shard :: 3])
