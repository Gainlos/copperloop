"""Synthetic branch coverage of the host gate. Native calls are always intercepted."""

import json
from copy import deepcopy

import pytest

from copperloop.dispatch import package
from copperloop.orders import accept

IMAGE = "sha256:" + "1" * 64
TOKEN = "/private/host/synthetic-marker"
LEFT = {"station": "left", "design": ["TLV7041DBVR", 82, 91, 220, 0]}
ECO = {"station": "eco", "design": ["TLV7041DBVR", 120, 110, 470, 2.2]}


@pytest.fixture(autouse=True)
def block_engine(monkeypatch):
    monkeypatch.setattr(
        accept.study, "evaluate", lambda *args: pytest.fail("unexpected native invocation")
    )


def render(variants):
    raw = package.emit(variants)
    links, projects = accept.dispatch.unpack(raw)
    return raw, links, projects


def simulated(variants, swapped="functional_failure"):
    raw, links, projects = render(variants)
    records = {}
    for pin in projects:
        owner = next(v for v in variants if links[v["station"]] == pin)
        records[pin] = dict(
            job="eco,left",
            submitted=pin,
            status="measured",
            physical=dict(design=owner["design"], marker="synthetic"),
            responses={
                tag: dict(status="pass" if links.get(tag) == pin else swapped)
                for tag in ("left", "eco")
            },
        )
    return raw, links, projects, records


def mock_native(monkeypatch, projects, records):
    evaluated, reviewed = [], []

    def evaluate(job, files, image):
        pin = accept.review.fingerprint(files)
        assert image == IMAGE and job == "eco,left"
        assert projects[pin] == files
        evaluated.append(pin)
        return records[pin]

    def review(job, files, record):
        pin = accept.review.fingerprint(files)
        assert job == "eco,left" and files == projects[pin] and record == records[pin]
        reviewed.append(pin)

    monkeypatch.setattr(accept.study, "evaluate", evaluate)
    monkeypatch.setattr(accept.review, "grade", review)
    return evaluated, reviewed


@pytest.mark.parametrize("variants", [[LEFT], [ECO], [LEFT, ECO]])
@pytest.mark.parametrize("swapped", ["pass", "functional_failure"])
def test_correct_station_decides_not_the_counterfactual(monkeypatch, variants, swapped):
    files, links, projects, records = simulated(variants, swapped)
    original = deepcopy((files, variants, records))
    evaluated, reviewed = mock_native(monkeypatch, projects, records)
    result = accept.grade(variants, files, IMAGE)
    assert set(result) == {"eligible", "image", "stations", "records", "package_sha256"}
    assert result["eligible"] is True and result["image"] == IMAGE
    assert result["package_sha256"] == accept.review.fingerprint(files)
    assert evaluated == reviewed == sorted(projects)
    assert (
        result["records"] == records and json.loads(json.dumps(result, allow_nan=False)) == result
    )
    assert result["stations"].keys() == links.keys()
    for tag, pin in links.items():
        ticket = json.loads(files[tag + "/identity.json"])
        assert result["stations"][tag] == dict(
            submitted=pin, status="pass", swapped=swapped, part_number=ticket["part_number"]
        )
    assert original == (files, variants, records)


def test_same_static_project_once_per_call_not_once_per_session(monkeypatch):
    variants = [LEFT, dict(LEFT, station="eco")]
    files, links, projects, records = simulated(variants)
    assert links["left"] == links["eco"]
    evaluated, reviewed = mock_native(monkeypatch, projects, records)
    first = accept.grade(variants, files, IMAGE)
    assert first["eligible"] and len(first["records"]) == 1
    assert len({r["part_number"] for r in first["stations"].values()}) == 2
    assert first == accept.grade(variants, files, IMAGE)
    assert evaluated == reviewed == [links["left"]] * 2


@pytest.mark.parametrize("tags", [("left",), ("eco",), ("left", "eco")])
def test_any_installed_failure_vetoes(monkeypatch, tags):
    variants = [LEFT, ECO]
    files, links, projects, records = simulated(variants, "pass")
    for tag in tags:
        records[links[tag]]["responses"][tag]["status"] = "functional_failure"
    mock_native(monkeypatch, projects, records)
    result = accept.grade(variants, files, IMAGE)
    assert not result["eligible"] and result["issue"] == "station_failure"
    assert result["records"] == records
    for tag in tags:
        assert result["stations"][tag]["status"] == "functional_failure"


@pytest.mark.parametrize(
    "case",
    [
        "throw",
        "review",
        "archive",
        "malformed",
        "wrong_job",
        "wrong_pin",
        "no_other",
        "wrong_part",
        "load_unknown",
        "load_unresolved",
        "cross_unresolved",
        "not_json",
        "damaged",
        "unresolved",
    ],
)
def test_error_or_incomplete_evidence_never_released(monkeypatch, case):
    variants = [LEFT, ECO]
    files, links, projects, records = simulated(variants)
    pin = links["left"]
    raw = records[pin]
    if case == "malformed":
        raw.pop("physical")
    elif case == "wrong_job":
        raw["job"] = "left"
    elif case == "wrong_pin":
        raw["submitted"] = links["eco"]
    elif case == "no_other":
        del raw["responses"]["eco"]
    elif case == "wrong_part":
        raw["physical"]["design"] = ["TLV7031DBVR", 82, 91, 220, 0]
    elif case == "load_unknown":
        raw["responses"]["left"]["status"] = TOKEN
    elif case == "load_unresolved":
        raw["responses"]["left"].update(status="unresolved", issue=TOKEN)
    elif case == "cross_unresolved":
        raw["responses"]["eco"].update(status="unresolved", issue=TOKEN)
    elif case == "not_json":
        raw["marker"] = float("nan")
    elif case == "damaged":
        raw.update(status="physical_failure", issue=TOKEN)
    elif case == "unresolved":
        raw.update(status="unresolved", issue=TOKEN)
    mock_native(monkeypatch, projects, records)
    if case == "throw":
        original = accept.study.evaluate

        def run(job, project, image):
            if accept.review.fingerprint(project) == pin:
                raise TimeoutError(TOKEN)
            return original(job, project, image)

        monkeypatch.setattr(accept.study, "evaluate", run)
    elif case == "review":

        def reject(job, project, record):
            if record["submitted"] == pin:
                raise ValueError(TOKEN)

        monkeypatch.setattr(accept.review, "grade", reject)
    elif case == "archive":
        previous = accept.archive.status

        def status(record, tags):
            if record["submitted"] == pin:
                raise RuntimeError(TOKEN)
            return previous(record, tags)

        monkeypatch.setattr(accept.archive, "status", status)

    result = accept.grade(variants, files, IMAGE)
    assert result["eligible"] is False and result["issue"] == "unresolved"
    assert TOKEN not in json.dumps(result, allow_nan=False)
    assert result["stations"]["left"]["status"] == "unresolved"
    assert result["stations"]["eco"]["status"] == "pass"
    failure = result["records"][pin]
    assert failure["status"] == "unresolved" and failure["submitted"] == pin and failure["issue"]


def test_real_review_recognizes_unresolved_header_without_leaking_details(monkeypatch):
    def run(job, project, image):
        return dict(
            job=job, submitted=accept.review.fingerprint(project), status="unresolved", issue=TOKEN
        )

    monkeypatch.setattr(accept.study, "evaluate", run)
    files = package.emit([LEFT])
    result = accept.grade([LEFT], files, IMAGE)
    assert not result["eligible"] and TOKEN not in json.dumps(result)
    assert next(iter(result["records"].values()))["issue"] == "native_unresolved"


@pytest.mark.parametrize(
    "image", [None, True, "latest", "sha256:" + "A" * 64, "sha256:" + "a" * 63, TOKEN]
)
def test_invalid_image_never_reaches_runtime(image):
    files = package.emit([LEFT])
    result = accept.grade([LEFT], files, image)
    assert result["eligible"] is False and result["image"] is None and result["records"] == {}
    assert result["package_sha256"] == accept.review.fingerprint(files)
    assert TOKEN not in json.dumps(result)


@pytest.mark.parametrize(
    "case",
    [
        "missing_station",
        "additional",
        "duplicate",
        "wrong_variant",
        "reversed",
        "wrong_order",
        "bool_resistor",
        "float_resistor",
        "different_bundle",
        "missing_file",
        "stale_index",
        "changed_chip",
        "malformed",
        "mutable",
        "same_part",
        "swapped",
    ],
)
def test_reject_before_engine(case):
    variants = deepcopy([LEFT, ECO])
    files = package.emit(variants)
    if case == "missing_station":
        files = package.emit([ECO])
    elif case == "additional":
        files[TOKEN] = b"extra"
    elif case == "duplicate":
        variants = [LEFT, LEFT]
    elif case == "wrong_variant":
        variants[0]["design"][1] = 100
    elif case == "reversed":
        variants.reverse()
    elif case == "wrong_order":
        variants[0]["station"] = "right"
    elif case == "bool_resistor":
        variants[0]["design"][-1] = False
    elif case == "float_resistor":
        variants[0]["design"][1] = 82.0
    elif case == "different_bundle":
        files = package.emit([dict(LEFT, design=ECO["design"]), dict(ECO, design=LEFT["design"])])
    elif case == "missing_file":
        del files["left/project/comparator.kicad_sch"]
    elif case == "stale_index":
        files["index.json"] = package.emit([LEFT])["index.json"]
    elif case == "changed_chip":
        k = "eco/project/bom.csv"
        files[k] = files[k].replace(b"7041", b"7031")
    elif case == "malformed":
        files = None
    elif case == "mutable":
        files["index.json"] = bytearray(files["index.json"])
    elif case == "same_part":
        files["left/identity.json"] = files["eco/identity.json"]
    elif case == "swapped":
        files["eco/project/bom.csv"], files["left/project/bom.csv"] = (
            files["left/project/bom.csv"],
            files["eco/project/bom.csv"],
        )
    result = accept.grade(variants, files, IMAGE)
    assert result["eligible"] is False and result["issue"] == "invalid_package"
    assert not result["records"] and not result["stations"] and TOKEN not in json.dumps(result)


@pytest.mark.parametrize("mutation", ["files", "variants"])
def test_input_changes_during_evaluation(monkeypatch, mutation):
    variants = deepcopy([LEFT])
    files, _, projects, records = simulated(variants)
    original = accept.review.fingerprint(files)
    mock_native(monkeypatch, projects, records)
    evaluate = accept.study.evaluate

    def changed(job, project, image):
        if mutation == "files":
            files["index.json"] += b" "
        else:
            variants[0]["design"][1] = 110
        return evaluate(job, project, image)

    monkeypatch.setattr(accept.study, "evaluate", changed)
    result = accept.grade(variants, files, IMAGE)
    assert not result["eligible"] and result["issue"] == "input_changed"
    assert result["package_sha256"] == original
