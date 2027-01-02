"""Build a work order from a participant choice or a local reader's own selection."""

from ..blind.workorder import canonical, parse
from ..engineering import review as files
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import archive, assembly, circuit, orders, review, study


def selection(order, design):
    need(type(order) is str and order in orders.ORDERS, "order")
    assembly.validate(design)
    return dict(order=order, design=design)


def custom(path, order):
    need(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1, "selection_file")
    with path.open("rb") as stream:
        raw = stream.read(4097)
    need(len(raw) <= 4096, "selection_limit")
    data = parse(raw)
    need(
        type(data) is dict and set(data) == {"design", "order"} and data["order"] == order,
        "order_binding",
    )
    selection(order, data["design"])
    need(data["design"][0] == orders.TARGET, "wrong_part")
    return data["design"]


def write(order, design, out):
    row = selection(order, design)
    raw = assembly.emit(design)
    pair = {"selection.json": canonical(row)} | {f"project/{k}": v for k, v in raw.items()}
    core._write_snapshot(out, pair)
    return dict(
        **row, submitted=files.fingerprint(raw), receipt=files.fingerprint(pair), fresh_native=0
    )


def build(order, mode, out, path=None):
    core._fresh(out, (path,) if path else ())
    if path:
        design = custom(path, order)
    elif mode == "initial":
        design = orders.INITIAL
    else:
        proposal = circuit.solve_input(study.question(order + "/" + mode))
        need(proposal["status"] == "proposed", "no_candidate")
        design = proposal["design"]
    return write(order, design, out)


def read(root):
    records = files.files(root, limit=1048576)
    need("selection.json" in records, "selection_missing")
    raw = records.pop("selection.json")
    s = parse(raw)
    need(
        type(s) is dict and s.keys() == {"order", "design"} and canonical(selection(**s)) == raw,
        "selection",
    )
    item = assembly.emit(s["design"])
    need({f"project/{k}": v for k, v in item.items()} == records, "project_drift")
    return s, item, files.fingerprint({"selection.json": raw} | records)


def verify(root, pin, image, out):
    core._fresh(out, (root,))
    s, raw, actual = read(root)
    need(pin == actual, "wrong_receipt")
    image = isolation.resolve(image)
    tags = orders.ORDERS[s["order"]]
    job = ",".join(sorted(tags))
    info = dict(**s, receipt=actual, submitted=files.fingerprint(raw), image=image)
    out.mkdir(parents=True)
    core._write_record(out / "input.json", info)
    record = study.evaluate(job, raw, image)
    core._write_record(out / "grade.json", record)
    review.grade(job, raw, record)
    need(read(root)[2] == pin, "changed_during_review")
    status = archive.status(record, tags)
    detail = {
        label: dict(
            status=r["status"], failed=sorted(k for k, v in r["model"]["checks"].items() if not v)
        )
        for label, r in record.get("responses", {}).items()
    }
    result = dict(info, status=status, loads=detail, passed=status == "pass", fresh_native=1)
    core._write_record(out / "result.json", result)
    return result
