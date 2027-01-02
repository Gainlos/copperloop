import base64
import zlib
from pathlib import Path

import pytest

from copperloop.blind.workorder import digest
from copperloop.interlock import observe, runner

D = Path(__file__).resolve().parents[1] / "docs/evaluation/v84"


@pytest.fixture(scope="module")
def loaded():
    return runner.load(D)


def test_archive(loaded):
    study, rows, curves = loaded
    result = observe.summary(rows, curves)
    assert study["summary"] == result
    assert study["driver"] == digest((D.parents[2] / "ci/hub_interlock.py").read_bytes())
    assert result["sessions"] == 150 and result["frames"] == 109404
    assert [result["arms"][k]["accepted"] for k in ("direct", "early", "delayed", "observe")] == [
        36,
        0,
        30,
        30,
    ]


@pytest.mark.parametrize("arm", ["persistent", "stuck"])
@pytest.mark.parametrize("delay", [100, 150, 200])
def test_held(loaded, delay, arm):
    _, rows, curves = loaded
    item = runner.inspect(rows, curves, f"{arm}-{delay}", 699, 3)
    assert not item["events"]["final"]
    assert item["frames"][1]["ack"] == (arm == "stuck")
    assert item["frames"][1]["enable"] == (arm == "stuck")
    assert item["events"]["risk"] == ([700] if arm == "stuck" else [])
    assert item["events"]["trips"] == [20 + delay] + ([701 + delay] if arm == "stuck" else [])


@pytest.mark.parametrize(
    "frame,offset",
    [
        (201, 4),
        (20, 96),
        (33, 102),
        (0, 112),
        (42, 115),
        (200, 50),
        (500, 80),
        (202, 142),
        (201, 140),
        (23, 124),
        (52, 132),
        (220, 143),
    ],
)
def test_tampered(loaded, frame, offset):
    _, rows, curves = loaded
    raw = bytearray(observe.unpack(rows["rows"]["early-36"], 721))
    raw[144 * frame + offset] ^= 8 if offset == 102 else 1
    with pytest.raises(ValueError):
        observe.check("early-36", base64.b64encode(zlib.compress(raw)).decode(), curves)


def test_latest(loaded):
    _, rows, curves = loaded
    a = runner.inspect(rows, curves, "observe-42", 720, 5)
    assert a["events"]["writes"] == [175] and len(a["frames"]) == 1
    assert not a["events"]["accepted"]
    assert a["frames"][0]["latch"]
    with pytest.raises(ValueError):
        runner.inspect(rows, curves, "observe-42", 721, 1)


def test_size(loaded):
    _, rows, _ = loaded
    with pytest.raises(ValueError):
        observe.unpack(rows["rows"]["direct-36"], 720)
    with pytest.raises(ValueError):
        observe.summary(dict(rows={}), {})
