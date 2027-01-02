from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.blind.workorder import digest
from copperloop.docking.contract import pin
from copperloop.hubeco import layout
from copperloop.servicebench import evidence, matrix, policy, referee, revision, runner

ARCHIVE = Path("docs/evaluation/v85")


def test_domain_and_all_eight_margins():
    study, prior = runner.load(ARCHIVE)
    assert study["driver"] == digest(Path("ci/servicebench_native.py").read_bytes())
    assert pin(referee.audit()) == pin(study["tasks"])
    assert runner.summary(study) == dict(
        keep=2, one=3, two=4, review=3, projects=7, orders=12, designs=778
    )
    assert study["projects"][pin({})]["files"] == prior["summary"]["files"]
    required = set()
    for job in study["tasks"].values():
        assert referee.grade(job, dict(parts={}))["ok"] == (job["budget"] == 0)
        for edits in job["solutions"]:
            required.add(pin(edits))
            assert referee.grade(job, dict(parts=edits))["ok"]
        for pair in job["conflicts"]:
            assert len(pair) == 2
            assert referee.grade(job, dict(review=pair[::-1]))["ok"]
            assert not referee.grade(job, dict(review=pair[:1]))["ok"]
    assert required == set(study["projects"])


@pytest.mark.parametrize("n", [-1, 3, True, 1.5, "1"])
def test_budget(n):
    with pytest.raises(ValueError):
        policy.apply({}, n)
    with pytest.raises(ValueError):
        list(policy.options(n))


@pytest.mark.parametrize(
    "value",
    [
        {"parts": {"R35": 590, "R31": 590, "R30": 1000}},
        {"parts": {"R32": 1000}},
        {"parts": {"R30": 15000}},
        {"parts": {"R30": 15000.0}},
        {"parts": {"R35": False}},
        {"parts": {"R35": 559}},
        {"parts": {}, "review": ["recover"]},
        {"review": ["recover", "recover"]},
        {"review": []},
        {"review": ["all"]},
    ],
)
def test_invalid_action(value):
    with pytest.raises(ValueError):
        referee.grade(runner.load(ARCHIVE)[0]["tasks"]["B03"], value)


def test_conflicts_and_distinct_failure_reasons():
    tasks = runner.load(ARCHIVE)[0]["tasks"]
    assert len(tasks["B06"]["solutions"]) == 2
    assert referee.grade(tasks["B03"], {"parts": {}})["reason"] == "failed_limits"
    assert referee.grade(tasks["B01"], {"parts": {"R35": 2490}})["reason"] == "excess_changes"
    for n in ("B01", "B07"):
        assert not referee.grade(tasks[n], {"review": ["shed", "recover"]})["ok"]
    assert referee.conflict([1, 2, 3, 4]) == [["shed", "recover", "ceiling"]]
    assert referee.conflict([1, 6]) == [["shed", "recover"], ["shed", "ceiling"]]
    assert not referee.conflict([1, 2, 0])


def test_conservative_start_and_vector_disagreement(monkeypatch):
    item = policy.conditions(policy.SELECTED["B06"])
    candidate = policy.apply({"R30": 10000, "R31": 10000})
    assert referee.scalar(item, candidate)[1] == pytest.approx(-0.208568, abs=1e-6)
    orig = matrix.outcomes
    monkeypatch.setattr(matrix, "outcomes", lambda s, stock: orig(s, stock) + 0.001)
    with pytest.raises(ValueError, match="numerical disagreement"):
        referee.task(item, [candidate])


@pytest.fixture
def files():
    stock = {donor: r for r, donor in policy.STOCK.items()}
    stock.update(zip(policy.PADS, policy.FITTED, strict=True))
    bom = "reference,manufacturer,mpn,value,footprint\n"
    result = {}
    for file, kind in zip(revision.MUTABLE[1:], ("footprint", "symbol"), strict=True):
        body = ""
        for n in range(1, 84):
            ref = f"R{n}"
            r = stock.get(ref, 590)
            lib = f'(lib_id "Dockwright:m{r}")' if kind == "symbol" else ""
            body += f'({kind} {lib} (property "Reference" "{ref}") (property "Value" "{r}") (property "MPN" "m{r}") (property "Datasheet" "url") (pad 1 (net "P")))'
            if kind == "symbol":
                bom += f"{ref},maker,m{r},{r},0603\n"
        result[file] = layout.encoded(sx.loads(f"(top {body})"))
    return {**result, "bom.csv": bom.encode(), "firmware.c": b"locked"}


def test_project_and_edit_attribution(files):
    delta = {"R30": 1000, "R31": 590}
    live = revision.replace(files, delta)
    assert evidence.examine(live, files) == delta
    assert evidence.examine(files, files) == {}
    for key in revision.MUTABLE:
        with pytest.raises(ValueError):
            evidence.examine({**live, key: files[key]}, files)


@pytest.mark.parametrize(
    "key,target,forged",
    [
        ("bom.csv", b",mpn,", b",mpn,mpn,"),
        ("bom.csv", b"0603", b"0603,hidden"),
        ("bom.csv", b"R83,maker", b"R83,maker2"),
        ("board.kicad_pcb", b'(net "P")', b'(net "Q")'),
        (
            "board.kicad_sch",
            b'(property "Reference" "R30")',
            b'(property "Value" "0") (property "Reference" "R30")',
        ),
        ("board.kicad_sch", b"Dockwright:m15000", b"Dockwright:m590"),
        ("firmware.c", b"locked", b"other"),
    ],
)
def test_reject_other_edits(files, key, target, forged):
    assert target in files[key]
    altered = {**files, key: files[key].replace(target, forged)}
    with pytest.raises(ValueError):
        evidence.examine(altered, files)
