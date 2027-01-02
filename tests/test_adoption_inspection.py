"""Synthetic package checks never require a circuit cache."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperloop.adoption import inspection, runner
from copperloop.blind.workorder import canonical, parse
from copperloop.engineering.review import fingerprint

KEY = "PWR10-cc-3"
START = dict(hold_pf=24, gap_ns=2000, ron_k=1, wait_ns=8000, window_ns=24000, reads=2)
END = START | dict(wait_ns=2000, window_ns=56000, reads=1)
ORDER = dict(job="PWR10-cc", active=1, initial=START)
FILES = {"demo.kicad_pcb": b"synthetic", "example/BOM.csv": b"r,1"}


def test_fixture_binds_entire_project_and_program():
    before = inspection.pack(KEY, ORDER, FILES, START)
    after = inspection.pack(KEY, ORDER, FILES, END)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["fixture.json"]
    assert fingerprint(before) != fingerprint(after)
    assert inspection.unpack(KEY, ORDER, after) == (FILES, END)
    assert inspection.unpack(KEY, ORDER, before) == (FILES, START)


@pytest.mark.parametrize(
    "attack",
    ["id", "active", "schema", "json", "project", "file", "extra", "big", "missing", "channel"],
)
def test_refuse_cross_order_inputs(attack):
    bundle = inspection.pack(KEY, ORDER, FILES, START)
    cfg = parse(bundle["fixture.json"])
    if attack == "id":
        cfg["order"] = "PWR10-cc-2"
    elif attack == "active":
        cfg["active"] = True
    elif attack == "schema":
        cfg["schema"] = "unrelated"
    elif attack == "project":
        cfg["project_sha256"] = "3" * 64
    elif attack == "file":
        bundle["project/demo.kicad_pcb"] = b"changed"
    elif attack == "extra":
        cfg["override"] = True
    elif attack == "missing":
        del cfg["schedule"]
    elif attack == "channel":
        cfg["job"] = "CTL01-cc"
    bundle["fixture.json"] = canonical(cfg)
    if attack == "json":
        bundle["fixture.json"] += b" "
    if attack == "big":
        bundle["fixture.json"] += b" " * 3000
    with pytest.raises(ValueError):
        inspection.unpack(KEY, ORDER, bundle)


def summary(*, baseline="failed", final="pass", opt=None, action="joint", cost=None):
    fixtures = dict(old=dict(status=baseline), new=dict(status=final))
    bound = dict(action=action, optimal=opt)
    info = dict(schedule=END, change=dict(scope={}), cost=cost or [2, True])
    return inspection.reduce(
        KEY,
        ORDER,
        bound,
        "rule",
        "image",
        info,
        {"assembly": {}},
        dict(before="old", after="new"),
        fixtures,
    )


@pytest.mark.parametrize(
    "status", ["failed", "unresolved", "electrical_failure", "physical_failure"]
)
def test_rejection_reasons(status):
    r = summary(final=status, opt=[2, True])
    assert r["issues"] == ["candidate_" + status] and not r["eligible"]


@pytest.mark.parametrize("status", ["unresolved", "pass", "electrical_failure", "physical_failure"])
def test_uncertain_start(status):
    r = summary(baseline=status, opt=[2, True])
    assert not r["eligible"] and "starting_evidence" in r["issues"]


def test_success_alone_does_not_authorize_rework():
    assert summary(opt=[2, True])["eligible"]
    assert summary(opt=None)["issues"] == ["no_solution_in_grid"]
    assert summary(opt=[2, False])["issues"] == ["unnecessary_change"]
    assert summary(opt=[1, True])["issues"] == ["unnecessary_change"]
    assert summary(action="keep", baseline="pass", opt=[0, False])["issues"] == [
        "unnecessary_change"
    ]


def test_output_paths(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    link = tmp_path / "alias"
    link.symlink_to(source)
    for path in (source, link, source / "new", link / "new", tmp_path / ".." / "bad"):
        with pytest.raises(ValueError):
            runner.guarded(path, (source,))
    runner.guarded(tmp_path / "allowed", (source,))


def test_no_guess_when_review_needed(tmp_path):
    answer = dict(status="review", channels=None, schedule=None, work={})
    fake = SimpleNamespace(
        key=KEY,
        before=inspection.pack(KEY, ORDER, FILES, START),
        propose=lambda arm: (deepcopy(answer), None),
    )
    root = tmp_path / "new"
    info = inspection.prepare(fake, root, (tmp_path / "missing",), "guarded")
    assert info["after"] is None and not (root / "after").exists()
    assert info["before"] == fingerprint(fake.before)
    with pytest.raises(ValueError):
        inspection.prepare(fake, root, (), "guarded")


def test_reused_directories_are_not_repeats(tmp_path):
    args = SimpleNamespace(action="compare", batches=(tmp_path, tmp_path / Path("sub/..")))
    with pytest.raises(ValueError, match="distinct_batches"):
        runner.run(args)
