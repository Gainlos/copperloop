from pathlib import Path

import pytest

from copperloop.reserveaudit import runner as r

ROOT = Path("docs/evaluation/v113")


@pytest.fixture(scope="module")
def dataset():
    return r.f.audit(ROOT)


def test_study(dataset):
    rows, switches, _, errors, previous = dataset
    result = r.f.summarize(rows, switches, errors, previous)
    assert result == r.f.r.core._read_record(ROOT / "study.json")
    assert r.f.r.pin(result) == r.LOCK
    assert result["switches"] == 136935 and result["chosen"] == 191
    assert len(errors) == 19
    assert all(m["actual"] < m["predicted"] < 0 for m in errors)


@pytest.mark.parametrize(("index", "count"), [(629, 2), (25888, 5), (3150, 0), (3307, 3)])
def test_switches(index, count, dataset):
    rows, switches, *_ = dataset
    items = [rows[k] for k in switches[index]]
    assert len(items) == count
    if index == 3307:
        assert [x["mv"] for x in items] == [63.749934, 163.631465, 200.271286]
    for a, b in zip(items, items[1:], strict=False):
        assert a["mv"] < b["mv"] and a["mm"] < b["mm"]


def test_critical_values(dataset):
    rows, switches, *_ = dataset
    a, b = [rows[k] for k in switches[629]]
    assert [a["mv"], b["mv"]] == [35.687878, 51.88272]
    assert b["vias"] - a["vias"] == 11


def test_detect_reordering(dataset):
    with pytest.raises(ValueError, match="order"):
        r.f.independent([[-1]], dataset[2])


def test_html(dataset):
    text = r.view.render(dataset[0])
    assert "DATA_HERE" not in text and "http" not in text
    assert text.count('"parts":') == 268
    assert 'max="175615"' in text and 'lang="zh-CN"' in text


def test_fail_early(tmp_path):
    r.f.r.core._write_record(tmp_path / "study.json", {})
    with pytest.raises(ValueError, match="study"):
        r.check(tmp_path, out=tmp_path / "never.html")
    assert not (tmp_path / "never.html").exists()
