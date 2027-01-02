"""Static checks for the self-contained, untrusted-data-safe development report."""

import base64
import hashlib
import json
from html.parser import HTMLParser

import pytest

from copperloop.extension import report


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.scripts, self.seen, self.policy = [], set(), None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        assert "src" not in data and "href" not in data
        assert all(not k.startswith("on") for k in data)
        if tag == "meta" and "http-equiv" in data:
            self.policy = data["content"]
        if "id" in data:
            assert data["id"] not in self.seen
            self.seen.add(data["id"])
        if tag == "script":
            self.scripts.append("")

    def handle_data(self, data):
        if self.lasttag == "script" and data.strip():
            self.scripts[-1] += data


def example(name="probe", role="witness"):
    return dict(
        name=name, role=role, label="测试用例", design=None, record={"status": "unresolved"}
    )


def test_projection_escapes_script_closers_and_refuses_overwrite(tmp_path):
    label = "</script><img src=x onerror=alert(1)> & \u2028 复核"
    row = example() | {"label": label}
    row["record"].update(
        issue="timeout", hidden="private board text", receipt={"plan": "full plan"}
    )
    path = tmp_path / "review" / "index.html"
    report.render([row], path)
    html = path.read_text(encoding="utf-8")
    doc = Document(html)
    data, script = doc.scripts
    assert json.loads(data)[0]["label"] == label
    assert "private board text" not in html and "full plan" not in html
    assert "<img " not in html and "</script>" not in data
    expected = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert "default-src 'none'" in doc.policy and "'sha256-" + expected + "'" in doc.policy
    assert "textContent" in script
    assert all(
        api not in script
        for api in ("innerHTML", "eval(", "document.write(", "fetch(", "XMLHttpRequest")
    )
    assert {"map", "picker", "compare", "cases", "measure", "dialog"} <= doc.seen
    with pytest.raises(FileExistsError):
        report.render([example("new")], path)
    assert path.read_text(encoding="utf-8") == html


def test_nine_cases_use_signed_nearest_boundary_and_keep_unknowns(tmp_path):
    limits = {
        "ctrl_gain": [0.19, 0.205],
        "mon_step_min_v": [-0.05, None],
        "fault_current_ma": [0, 0.12],
    }
    rows = []
    for i in range(9):
        metrics = {"ctrl_gain": 0.197, "mon_step_min_v": 0, "fault_current_ma": 0.09}
        if i == 3:
            metrics["ctrl_gain"] = 0.2049
        if i == 5:
            metrics["fault_current_ma"] = 0.15
        rows.append(dict(corner=i, gates={k: True for k in metrics}, metrics=metrics))
    rows[5]["gates"]["fault_current_ma"] = False
    rows[2]["gates"]["mon_step_min_v"] = None
    rows[2]["metrics"]["mon_step_min_v"] = None
    native = dict(limits=limits, measurements=rows, observations="unexported traces")
    item = example("fault", "negative") | dict(
        record=dict(status="electrical_failure", electrical=native)
    )
    path = tmp_path / "matrix.html"
    report.render([item], path)
    data, _ = Document(path.read_text(encoding="utf-8")).scripts
    projected = json.loads(data)[0]
    assert len(projected["cases"]) == 9 and "unexported traces" not in data
    gain, step, fault = projected["metrics"]
    assert gain["worst"]["index"] == 3
    assert gain["worst"]["margin"] == pytest.approx(0.0001)
    assert gain["worst"]["ratio"] == pytest.approx(0.0001 / 0.015)
    assert step["worst"]["margin"] == 0.05 and step["missing"]
    assert step["points"][2]["margin"] is None
    assert fault["worst"]["index"] == 5 and fault["worst"]["margin"] == pytest.approx(-0.03)


def test_junctions_and_part_coordinates_come_from_the_design_only(tmp_path):
    design = {
        "parts": [
            dict(
                ref="TP101",
                value="MON",
                nets=["/MON"],
                x=110,
                y=111,
                angle=0,
                private="secret field",
            )
        ],
        "tracks": [
            dict(points=[[107, 107], [110, 111], [120, 111]], net="/MON", width=0.25, layer="B.Cu")
        ],
        "schematic": "upstream data",
    }
    physical = {"after": {"violations": {"opens": {"error": 2}}, "types": {"unconnected_items": 2}}}
    first = example("open_circuit", "negative") | dict(
        design=design, record=dict(status="physical_failure", physical=physical)
    )
    path = tmp_path / "review.html"
    report.render([first, example("unmeasured", "solver")], path)
    data, _ = Document(path.read_text(encoding="utf-8")).scripts
    a, b = json.loads(data)
    assert a["design"]["length"] == 15
    assert a["design"]["tracks"] == design["tracks"]
    assert a["design"]["parts"][0]["x"] == 110
    assert a["violations"]["opens"]["error"] == 2
    assert a["metrics"] == [] and a["cases"] == []
    assert b["status"] == "unresolved" and b["design"] is None
    assert "secret field" not in data and "upstream data" not in data


def test_input_errors_do_not_leave_partial_files(tmp_path):
    path = tmp_path / "bad.html"
    unsafe = example() | {
        "design": {
            "parts": [dict(ref="TP101", value="MON", nets=["/MON"], x=110, y=112, angle=0)],
            "tracks": [
                dict(net="/MON", width=0.25, layer="F.Cu", points=[[110, 112], [float("nan"), 112]])
            ],
        }
    }
    for entries in ([], [example(), example()], [unsafe], [example(role="unused")]):
        with pytest.raises(ValueError):
            report.render(entries, path)
        assert not path.exists()
