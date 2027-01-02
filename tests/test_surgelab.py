from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from copperloop.surgelab import deck, judge, measure, network, runner

ROOT = Path("docs/evaluation/v95")


@pytest.fixture(scope="module")
def rows():
    return runner.load(ROOT)[1]


def test_repeated_envelope():
    summary = runner.verify(ROOT)
    assert summary["count"] == 400 and summary["samples"] == 4472880
    g = summary["groups"]
    assert g["diode"]["pulse"]["passed"] == 0
    assert g["delay"]["pulse"]["passed"] == 24
    assert g["missing"]["reverse"]["passed"] == 0
    for kind, count in (("clamp", 0), ("bias14", 56), ("bias10", 80)):
        assert g[kind]["pulse"]["passed"] == 80
        assert g[kind]["reverse"]["passed"] == 16
        assert g[kind]["pulse"]["diagnostic"] == count
    assert summary["selected"] == "bias10"
    assert "pass_soa_thermal" in summary["unknown"]


def test_difference(rows):
    lookup = {tuple(row["case"]): row for row in rows}
    for row in rows[208:]:
        event, kind, *rest = row["case"]
        parent = lookup[(event, "clamp", *rest)]
        base = deck.build(parent["case"], network.circuit("clamp")).splitlines()
        revised = deck.build(row["case"], network.circuit(kind)).splitlines()
        assert [a.split()[0] for a, b in zip(base, revised, strict=True) if a != b] == [b"R15"]


@pytest.mark.parametrize("part", list(network.PARTS))
def test_invalid_links(part):
    graph = network.circuit("bias10")
    graph[part]["nets"][0] = "GND"
    with pytest.raises(ValueError):
        deck.build(network.cases()[-1], graph)


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [(4.0, 19.0, True), (3.99999, 12, False), (5, 19.1, False), (6, 5, False)],
)
def test_diagnostic(a, b, expected):
    assert judge.supported(dict(plateau=[a, b])) == expected


@pytest.mark.parametrize(
    ("key", "v", "failure"),
    [
        ("late_ma", 1, "reverse_current"),
        ("late_min", -0.3001, "reverse_bus"),
        ("late_max", 1.01, "reverse_bus"),
        ("vds", 100.001, "switch_rating"),
    ],
)
def test_reverse_boundary(rows, key, v, failure):
    x = deepcopy(rows[-1])
    x["metrics"][key] = v
    assert judge.grade(x) == [failure]


def test_failure_fallback(rows):
    data = deepcopy(rows)
    data[-1]["metrics"]["late_min"] = -0.4
    assert judge.report(data)["selected"] is None


def test_tampered_sample(rows):
    x = deepcopy(rows[6])
    x["metrics"]["maximum"] -= 0.1
    with pytest.raises(ValueError, match="witness"):
        judge.audit(x)
    x = deepcopy(rows[6])
    x["trace"][5][10] *= -1
    with pytest.raises(ValueError, match="harness"):
        judge.audit(x)


def test_spurious_stimulus():
    times = np.linspace(0, 0.1091, 22001)
    rows = [" ".join(map(str, [t, *([0] * 11)])) for t in times]
    text = " ".join(deck.COLUMNS) + "\n" + "\n".join(rows) + "\n"
    with pytest.raises(ValueError, match="stimulus"):
        measure.read(text.encode(), network.cases()[0])
