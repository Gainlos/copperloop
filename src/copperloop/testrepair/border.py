"""Post-hoc budget sensitivity on the same 573 starts, using longer traces."""

import gzip
import json
from collections import Counter, defaultdict

from ..blind.workorder import digest
from ..transferlab.contract import need
from . import audit, cases, experiment

ARMS = ("screen8", "reuse8")


def extend(buf):
    parts = []
    for case, original in audit.rows(buf):
        memo = {}
        results = {}
        for arm in ARMS:
            record = experiment.simulate(case, arm, 36, memo)
            for maximum in (12, 20, 28):
                observed = original[f"{maximum}/{arm}"]
                need(record["events"][:maximum] == observed["events"], "prefix")
                answer = record["answer"] if len(record["events"]) <= maximum else {"review": True}
                need(answer == observed["answer"], "choice")
            results[arm] = record
        parts.append(cases.study.line(dict(case=case, trials=results)))
    return b"".join(parts)


def sensitivity(raw):
    totals = defaultdict(lambda: defaultdict(Counter))
    changed = {}
    for case, line in zip(cases.benchmark(), raw.splitlines(), strict=True):
        rec = json.loads(line)
        need(rec["case"] == [*case[:2], list(case[2])] and set(rec["trials"]) == set(ARMS), "order")
        data = {a: audit.grade(case, rec["trials"][a], a, 36) for a in ARMS}
        group = cases.cohort(case)
        for k in range(12, 37):
            row = totals[group][str(k)]
            status = {}
            for a, v in data.items():
                label = (
                    "review"
                    if v["cost"] > k or v["review"]
                    else "pass"
                    if v["pass_all"]
                    else "escape"
                )
                row[a + "_" + label] += 1
                status[a] = label
            row["gain"] += int(status["screen8"] != "pass" and status["reuse8"] == "pass")
            row["loss"] += int(status["screen8"] == "pass" and status["reuse8"] != "pass")
            if k == 28 and len(set(status.values())) > 1:
                changed[case[1]] = dict(
                    costs=[data[a]["cost"] for a in ARMS],
                    answers=[rec["trials"][a]["answer"] for a in ARMS],
                )
    return dict(
        group={g: {k: dict(c) for k, c in s.items()} for g, s in totals.items()}, changed=changed
    )


def verify(folder, primary, expected, rerun):
    path = folder / "extension.jsonl.gz"
    need(not path.is_symlink() and path.stat().st_size < 1000000, "sensitivity size")
    raw = gzip.decompress(path.read_bytes())
    need(digest(raw) == expected, "sensitivity")
    if rerun:
        need(raw == extend(primary), "reproduction")
    return sensitivity(raw)
