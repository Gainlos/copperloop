"""Read physical observations from a new KiCad run, without invoking a final grader."""

from collections import Counter
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..board import child, children
from ..engineering import review
from ..filterbench.project import Project
from ..intake import screen
from ..intake.cohort import sha
from ..transferlab import complete, exporter, native, readback
from ..transferlab.contract import JOBS, need

CLASSES = {
    "open": {"unconnected_items"},
    "short": {"shorting_items", "tracks_crossing", "solder_mask_bridge"},
    "clearance": {
        "clearance",
        "hole_clearance",
        "pth_inside_courtyard",
        "npth_inside_courtyard",
        "courtyards_overlap",
    },
}


def labels(job, pcb, original):
    """Recover channel ownership from net and footprint membership of new objects."""

    def unique(board):
        seen = set()
        for tag in ("via", "segment", "footprint"):
            for obj in children(board, tag):
                for item in (obj, *children(obj, "pad")):
                    ident = child(item, "uuid")
                    need(
                        ident
                        and len(ident) == 2
                        and isinstance(ident[1], str)
                        and ident[1]
                        and ident[1] not in seen,
                        "object_identity",
                    )
                    seen.add(ident[1])
        return seen

    unique(pcb)
    prior_ids = unique(original)
    sources = JOBS[job]
    nets = {n: i for i, v in enumerate(sources) for n in (v, f"/PROBE{i}")}
    refs = {
        ref: i
        for i in range(len(sources))
        for ref in (f"R{701 + 2 * i}", f"R{702 + 2 * i}", f"TP{701 + i}")
    }
    result = {}
    for tag in ("via", "segment", "footprint"):
        prior = {child(p, "uuid")[1] for p in children(original, tag)}
        for obj in children(pcb, tag):
            identity = child(obj, "uuid")[1]
            if identity in prior:
                continue
            need(identity not in prior_ids, "reused_id")
            if tag == "footprint":
                matches = [
                    p[2] for p in children(obj, "property") if len(p) >= 3 and p[1] == "Reference"
                ]
                need(len(matches) == 1 and matches[0] in refs, "reference")
                i = refs[matches[0]]
                for pad in children(obj, "pad"):
                    need(child(pad, "uuid")[1] not in prior_ids, "reused_pad")
                    result[child(pad, "uuid")[1]] = i
            else:
                net = child(obj, "net")
                need(net and len(net) >= 2 and net[1] in nets, "net")
                i = nets[net[1]]
            result[identity] = i
    return result


def reduce_issues(before, after, owner):
    def rows(data):
        result = []
        for key in ("violations", "unconnected_items", "schematic_parity"):
            need(type(data.get(key)) is list, "missing_section")
            for v in data[key]:
                need(
                    type(v) is dict
                    and v.get("severity") in ("error", "warning", "ignore", "exclusion"),
                    "severity",
                )
                if v["severity"] == "error":
                    need(
                        isinstance(v.get("type"), str)
                        and v["type"]
                        and type(v.get("items")) is list
                        and all(
                            type(item) is dict
                            and isinstance(item.get("uuid"), str)
                            and item["uuid"]
                            for item in v["items"]
                        ),
                        "diagnostic",
                    )
                    result.append(v)
        return result

    old = Counter(digest(canonical(v)) for v in rows(before))
    need(not old, "baseline_error")
    issues = []
    for v in rows(after):
        category = next((k for k, group in CLASSES.items() if v["type"] in group), "other")
        affected = sorted({owner[x["uuid"]] for x in v["items"] if x["uuid"] in owner})
        issues.append(dict(kind=category, rule=v["type"], affected=affected))
    return sorted(issues, key=canonical)


def public(snapshot, issues):
    need(sha(snapshot) and type(issues) is list, "invalid_receipt")
    for issue in issues:
        need(
            type(issue) is dict
            and set(issue) == {"kind", "rule", "affected"}
            and isinstance(issue["rule"], str)
            and issue["rule"],
            "issue",
        )
        ids = issue["affected"]
        need(
            type(ids) is list
            and all(type(i) is int and i >= 0 for i in ids)
            and ids == sorted(set(ids)),
            "affected",
        )
        expected = next((k for k, group in CLASSES.items() if issue["rule"] in group), "other")
        need(issue["kind"] == expected, "inconsistent_rule")
    checks = {k: "fail" if any(x["kind"] == k for x in issues) else "pass" for k in CLASSES}
    return dict(
        snapshot=snapshot,
        status="complete",
        checks=checks,
        affected=sorted({i for x in issues for i in x["affected"]}),
        other=any(v["kind"] == "other" or not v["affected"] for v in issues),
    )


def scan(cfg, root):
    base = Project(cfg["paths"], review.files(Path("/pristine")), {})
    raw = review.files(Path("/delivery"))
    job = cfg["job"]
    need(
        cfg["mode"] == "scan"
        and cfg["submitted"] == review.fingerprint(raw)
        and cfg["source"] == base.source(),
        "input_drift",
    )
    receipt = complete.verify(base, job, raw)
    exporter.decode(raw["channels.json"], job)
    first, _, original = readback.native(base, base.snapshot, root / "base")
    need(not screen.blockers(first), "unclean_board")
    second, _, pcb = readback.native(base, raw, root / "candidate")
    path = Path(base.paths["pcb"]).parent
    before, after = [
        parse((root / k / path / "drc.json").read_bytes()) for k in ("base", "candidate")
    ]
    issues = reduce_issues(before, after, labels(job, pcb, original))
    return dict(
        status="observed",
        receipt=receipt,
        saved=second["saved"],
        original=first["saved"],
        issues=issues,
        evidence=second["diagnostics"],
        public=public(receipt["submitted"], issues),
    )


if __name__ == "__main__":
    native.serve(scan)
