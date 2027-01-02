"""Offline reconstruction of physical pin groups, supported actions and voltage margins."""

from collections import Counter

from ..blind.workorder import canonical
from ..engineering.review import fingerprint
from ..transferlab.contract import need
from . import assembly, decoder, matrix, native, physical, spice, study, verdict


def equal(left, right):
    need(canonical(left) == canonical(right), "panel_replay")


def panel(board, files, record):
    need(fingerprint(files) == board and record["status"] == "measured", "board_identity")
    read = record["physical"]
    engine = read["engine"]
    need(
        not engine["types"] and not any(sum(k.values()) for k in engine["violations"].values()),
        "diagnostics",
    )
    slots, diodes = read["slots"], read["diodes"]
    g = read["geometry"]
    wires = read["wires"]
    count = sum(map(abs, diodes))
    network = engine["structure"]
    need(
        network["parts"] == network["linked"] == 10 + count
        and network["nets"] == 6 + count
        and not (network["unmatched"] or network["differences"] or network["changed"])
        and network["layout_sha256"] == network["circuit_sha256"],
        "native_netlist",
    )
    need(
        assembly.emit(slots, diodes, wires) == files
        and study.pin(g["groups"]) == read["terminal_groups"],
        "project_readback",
    )
    physical.audit_observation(slots, diodes, wires, read["observation"], g)
    for inputs, result in zip(native.batches(), record["measurements"], strict=True):
        need(spice.audit(slots, diodes, inputs, result), "electrical")
    return dict(
        slots=slots,
        diodes=diodes,
        cost=dict(diodes=count, length_um=g["length_um"], vias=g["via_count"]),
        max_delta_v=max(v["max_delta_v"] for v in record["measurements"]),
        min_margin_v=min(v["min_margin_v"] for v in record["measurements"]),
    )


def extract(record, actions):
    runs = []
    for i, corner in enumerate(("fast", "slow")):
        rows = {}
        for batch in record["measurements"]:
            run = batch["runs"][i]
            need(run["corner"] == corner, "corner_order")
            for point in run["patterns"]:
                k = tuple(point["action"])
                need(k not in rows, "duplicate_point")
                rows[k] = point
        need(list(rows) == native.all_inputs(), "incomplete_sweep")
        runs.append(dict(corner=corner, patterns=[rows[tuple(a)] for a in actions]))
    return dict(runs=runs, converged=all(v["converged"] for v in record["measurements"]))


def score(record, actions, table):
    sample = extract(record, actions)
    tally = verdict.grade(actions, table, sample)
    return dict(
        tally,
        min_margin_v=min(min(p["margin_v"]) for run in sample["runs"] for p in run["patterns"]),
    )


def grade(case, files, record):
    board = case["board"]
    table = case["table"]
    header = decoder.emit(table)
    pair = tuple(case["pair"])
    need(table == decoder.read(header), "header")
    controls = score(record, matrix.actions(pair), decoder.read(header))
    witness = matrix.evaluate(record["physical"]["slots"], record["physical"]["diodes"], pair)
    return dict(
        board=board,
        arm=case["arm"],
        pair=list(pair),
        valid_ideal=witness["ok"],
        submission=fingerprint({**files, decoder.FILE: header}),
        **controls,
    )


def assess(data, items):
    panels, rows, controls = items
    records = data["records"]
    need(
        records.keys() == panels.keys()
        and study.pin(dict(rows=rows, controls=controls)) == data["assignments"],
        "cohort",
    )
    invalid = {}
    for key, reason, types in (
        ("open", "diagnostics", {"unconnected_items": 1}),
        ("bom", "project_profile", {}),
    ):
        code = controls[key]["board"]
        row = records[code]
        need(
            row["status"] == "physical_failure"
            and row["physical"]["issue"] == reason
            and row["physical"]["engine"]["types"] == types,
            "physical_control",
        )
        invalid[code] = reason
    designs = {k: panel(k, files, records[k]) for k, files in panels.items() if k not in invalid}

    def recover(r):
        return grade(r, panels[r["board"]], records[r["board"]])

    negative = {k: recover(controls[k]) for k in ("decoder", "reversed")}
    need(
        negative["decoder"]["status"] == "decoder_failure"
        and negative["reversed"]["status"] == "collision",
        "controls",
    )
    outcomes = {k: recover(r) for k, r in rows.items()}
    table = {}
    for arm in study.ARMS:
        subset = [r for r in outcomes.values() if r["arm"] == arm]
        need(len(subset) == 16, "work_order_count")
        ids = {r["board"] for r in subset}
        costs = [designs[r["board"]]["cost"] for r in subset]
        table[arm] = dict(
            tasks=len(subset),
            ideal=sum(r["valid_ideal"] for r in subset),
            passed=sum(r["status"] == "pass" for r in subset),
            panels=len(ids),
            reasons=dict(Counter(r["status"] for r in subset)),
            diodes=sum(c["diodes"] for c in costs),
            vias=sum(c["vias"] for c in costs),
            length_um=sum(c["length_um"] for c in costs),
            min_margin_v=min(r["min_margin_v"] for r in subset),
        )
    bound = matrix.fixed_bound()
    need(
        table["fixed"]["ideal"] == bound["maximum"] and table["bare"]["passed"] == 0, "calibration"
    )
    totals = dict(
        arms=table,
        fixed_ceiling=bound["maximum"],
        fixed_space=bound["hardware"],
        native_jobs=len(records),
        tested_panels=len(designs),
        normal_designs=len({r["board"] for r in outcomes.values()}),
        distinct_products=1,
        eligible_orders=len(matrix.pairs()),
        electrical_actions=len(native.all_inputs()),
        unresolved=0,
        max_step_delta_v=max(x["max_delta_v"] for x in designs.values()),
        models=0,
    )
    return dict(
        totals=totals,
        designs=designs,
        outcomes=outcomes,
        negative=negative,
        rejected=invalid,
        bound=bound,
    )
