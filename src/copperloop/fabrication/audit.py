"""Reconstruct the CAM gates from six exact plots, retaining the independent DRC result."""

import json
import re
from collections import Counter
from hashlib import sha256

from ..assembly.verify import PCB
from ..comparison.plan import read
from ..design import physical
from ..design.grade import hashes
from ..functional.fixture import InvalidArtifact
from ..functional.grade import write_json
from ..suite.pack import digest, require
from . import export, geometry


def identity(raw):
    return sha256(raw).hexdigest()


def load(folder, item, raw):
    require(
        not folder.is_symlink() and read(folder / "grade.json") == item, "Source record changed"
    )
    manifest = hashes(folder)
    require(
        item["artifacts"] == manifest and item["submitted_sha256"] == identity(raw),
        "Changed source files",
    )
    record = {k: v for k, v in item.items() if k != "artifacts"}
    record["input"] = raw.decode("ascii")
    if item["status"] == "plotted":
        project = folder / "project"
        require(
            item["reports"] == physical.reports(project)
            and manifest["project/" + PCB] == item["saved_sha256"]
            and (folder / "submission.json").read_bytes() == raw,
            "Native verification drift",
        )
        record["plots"] = {}
        record["digests"] = {}
        for name in export.LAYERS:
            key = f"project/cam/submission-{name}.gbr"
            require((folder / key).stat().st_size <= 256000, "Unexpected plot size")
            record["plots"][name] = (folder / key).read_bytes().decode("ascii")
            record["digests"][name] = manifest[key]
    return record


def evaluate(row, expected=None):
    key = row["task"]
    raw = row["input"].encode("ascii")
    require(identity(raw) == row["submitted_sha256"], "Changed proposal")
    basic = dict(task=key, status=row["status"], submitted=row["submitted_sha256"])
    if expected is not None:
        require(digest(json.loads(raw)) == digest(expected), "Different control")
    try:
        design = export.expected(key, export.decode(key, raw))
    except InvalidArtifact as exc:
        require(
            row["status"] == "invalid_artifact" and row["reason"] == str(exc), "Input rejection"
        )
        return dict(**basic, passed=None, reason=str(exc))
    if row["status"] == "runtime_error":
        return dict(**basic, passed=None, reason=row["reason"])
    require(
        row["status"] == "plotted" and re.fullmatch("[a-f0-9]{64}", row["saved_sha256"]),
        "Missing board",
    )
    require(
        {k: identity(v.encode("ascii")) for k, v in row["plots"].items()} == row["digests"],
        "Modified plot",
    )
    drc = row["reports"]
    require(
        drc.keys() == {"drc", "erc", "parity", "opens"}
        and type(drc["opens"]) is int
        and drc["opens"] >= 0
        and all(isinstance(drc[n], dict) for n in ("drc", "erc", "parity")),
        "Invalid recorded DRC",
    )
    result = geometry.inspect(design, row["plots"])
    return dict(
        **basic,
        **result,
        drc_clean=not (drc["drc"] or drc["opens"]),
        reports=drc,
        saved=row["saved_sha256"],
    )


def mutations(design, plots):
    """Controlled perturbations of one plotted artifact, always keep the DRC file fixed."""
    top = plots["F_Cu"]

    def change(name, pattern, replace):
        text, n = re.subn(pattern, replace, plots[name], count=1)
        require(n == 1 and text != plots[name], "Mutation did not apply")
        return plots | {name: text}

    def shift(match):
        return f"X{int(match[1]) + 500000}Y"

    pins = geometry.demands(design)

    def command(ref, action):
        (x, y), _ = pins[ref]
        return f"X{x}Y{-y}D0{action}*\n"

    bridge = command("J1.1", 2) + command("J1.2", 1)
    return {
        "drop_segment": change("F_Cu", r"X\d+Y-\d+D01\*\n", ""),
        "bridge": change("F_Cu", r"M02\*", bridge + "M02*"),
        "width": change("F_Cu", r"C,0\.400000", "C,0.500000"),
        "mask": change("B_Mask", r"X(\d+)Y-", lambda m: shift(m) + "-"),
        "missing_drill": change("PTH-drl", r"X\d+Y-\d+D03\*\n", ""),
        "size": change("PTH-drl", r"C,0\.900000", "C,1.300000"),
        "outline": change("Edge_Cuts", r"X(\d+)Y-", lambda m: shift(m) + "-"),
        "swap": plots | {"F_Cu": plots["B_Cu"], "B_Cu": top},
        "unsupported": change("B_Cu", r"M02\*", "%LMX*%\nM02*"),
        "annotation": change("F_Cu", r"%TO.N,VIN\*%", "%TO.N,GND*%"),
    }


def stress(design, plots):
    first = geometry.inspect(design, plots)
    require(first["passed"], "Missing manufacturing witness")
    rows = {}
    for label, sample in mutations(design, plots).items():
        try:
            outcome = geometry.inspect(design, sample)
            failed = [k for k, v in outcome["gates"].items() if v is False]
            rows[label] = dict(
                status="pass" if outcome["passed"] else "failed",
                failed=failed,
                graph=outcome["graph"],
            )
            if label == "annotation":
                require(outcome == first, "Plot annotation influenced geometry")
        except ValueError as exc:
            if label not in ("swap", "unsupported"):
                raise
            rows[label] = dict(status="unsupported", reason=str(exc))
    require(
        all(
            v["status"]
            == (
                "pass"
                if k == "annotation"
                else "unsupported"
                if k in ("swap", "unsupported")
                else "failed"
            )
            for k, v in rows.items()
        ),
        "Missed mutation",
    )
    require(
        rows["drop_segment"]["graph"]["opens"] and rows["bridge"]["graph"]["merged"],
        "Missing connectivity diagnostic",
    )
    return rows


# Bind order and submitted objects without re-solving the design search on every offline view.
CONTROL_DIGEST = "b780bd93772af761fedb211638e3f6027e184ca154f735c31dfdfa0a43219f35"


def summarize(evidence):
    require(
        evidence["protocol"] == export.PROTOCOL and evidence["kicad"] == "10.0.8", "Wrong profile"
    )
    trials = []
    witness = None
    cases = [
        (t["record"]["task"], t["arm"], json.loads(t["record"]["input"]))
        for t in evidence["trials"]
    ]
    require(digest(cases) == CONTROL_DIGEST, "Changed design cohort")
    for item, (task, arm, design) in zip(evidence["trials"], cases, strict=True):
        record = item["record"]
        r = evaluate(record, design)
        trials.append(dict(arm=arm, **r))
        if (task, arm) == ("P01", "joint") and r["passed"]:
            witness = stress(export.expected(task, design), record["plots"])
    plots = [t for t in trials if t["status"] == "plotted"]
    graphs = [t for t in plots if t["graph"] is not None]
    return dict(
        protocol=export.PROTOCOL,
        evidence_sha256=digest(evidence),
        tasks=len({r["task"] for r in trials}),
        models=0,
        trials=trials,
        status=dict(Counter(r["status"] for r in trials)),
        plotted=len(plots),
        passed=sum(r["passed"] for r in plots),
        drc_clean=sum(r["drc_clean"] for r in plots),
        graph_measured=len(graphs),
        opens=sum(bool(r["graph"]["opens"]) for r in graphs),
        merged=sum(bool(r["graph"]["merged"]) for r in graphs),
        disagreements=[f"{r['task']}/{r['arm']}" for r in plots if r["passed"] != r["drc_clean"]],
        holes=sum(r["holes"] for r in plots),
        traces=sum(r["traces"] for r in plots),
        mutations=witness,
        complete=witness is not None and not any(t["status"] == "runtime_error" for t in trials),
    )


def compile_run(root, out):
    require(not out.resolve().is_relative_to(root.resolve()), "Separate archive required")
    manifest = read(root / "manifest.json")
    compact = dict(protocol=manifest["protocol"], kicad=manifest["kicad"], trials=[])
    for item, (task, arm, specimen) in zip(manifest["trials"], export.specimens(), strict=True):
        require(item["arm"] == arm and item["task"] == task, "Unexpected control")
        folder = root / task / arm
        raw = (
            (folder / "submission.json").read_bytes()
            if (folder / "submission.json").is_file()
            else (json.dumps(specimen, indent=2) + "\n").encode()
        )
        evidence = load(folder, {k: v for k, v in item.items() if k != "arm"}, raw)
        compact["trials"].append(dict(arm=arm, record=evidence))
    summary = summarize(compact)
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "plots.json", compact)
    write_json(out / "summary.json", summary)
    return summary


def check(root):
    result = summarize(read(root / "plots.json"))
    require(digest(result) == digest(read(root / "summary.json")), "Changed CAM results")
    return result
