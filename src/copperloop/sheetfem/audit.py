"""Bind both the calibration misses and the coverage-checked repair."""

from pathlib import Path

from ..blind.workorder import digest
from ..docking import contract
from ..revision import core
from ..sheetdc import audit as cells
from ..sheetdc import measure, native
from ..transferlab.contract import need
from . import calibration, dock

STAMP = "6cc531e211c14ae44ca7c18ff58ffd367658e3b92e8efd80a9f6461cdb2a1318"


def sources(folder):
    return dict(
        grid=cells.LOCK,
        plan=digest((folder / "PLAN.md").read_bytes()),
        code={
            k: digest(Path(__file__).with_name(k + ".py").read_bytes())
            for k in ("calibration", "triangles", "field", "dock")
        },
    )


def _validate(rows, cache, reference):
    need(len(rows) == len(native.CASES), "interventions")
    seen = set()
    out = {}
    for row, original in zip(rows, reference["data"]["cases"], strict=True):
        key = row["case"]
        need(key == original["case"], "case")
        actual = row["native"]
        fields = {
            "version",
            "unconnected",
            "parity",
            "errors",
            "input",
            "segments",
            "vias",
            "zones",
        }
        need(all(actual[k] == original["native"][k] for k in fields), "native")
        ids = row["materials"]
        need(ids.keys() == ({"SENSE"} if key == "open" else measure.PORTS.keys()), "identity")
        values = row["observations"]
        need(len(values) == len(list(dock.schedule())), "count")
        for t, setting in zip(values, dock.schedule(), strict=True):
            need(all(t[k] == v for k, v in setting.items()), "order")
            raw = t["keys"]
            need(raw == {net: dock.label(v, net, setting) for net, v in ids.items()}, "keys")
            solution = {}
            for net, index in raw.items():
                seen.add(index)
                s = cache[index]
                if key == "open":
                    need(s == dict(issue="open_port") and t["values"] is None, "disconnected")
                    continue
                need(set(s["layers"]) == {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"}, "layers")
                for layer in s["layers"].values():
                    need(
                        layer["area"] > 0
                        and layer["min_double_area"] > 0
                        and layer["cells"] > 0
                        and 0 <= layer["error"] <= max(1e-8, layer["area"] * 1e-9),
                        "coverage",
                    )
                solution[net] = {k: v for k, v in s.items() if k != "layers"}
                cells._check(net, solution[net])
            if key != "open":
                need(contract.pin(measure.reduce(solution)) == contract.pin(t["values"]), "bias")
        if key == "open":
            continue
        outcomes = {}
        for contact in measure.CONTACTS:
            subset = [t for t in values if t["contact"] == contact]
            old = reference["summary"]["models"][key][contact]["all"]
            bounds = cells.bounds([t["values"] for t in subset])
            fine = cells.bounds([t["values"] for t in subset if t["um"] == 50])
            outcomes[contact] = dict(
                all=bounds,
                fine=fine,
                grid_bias_ma=old["bias_ma"],
                grid_voltage_mv=old["voltage_mv"],
                high_delta_ma=round(bounds["bias_ma"][1] - old["bias_ma"][1], 7),
            )
        out[key] = outcomes
    need(seen == cache.keys(), "unused_solution")
    return out


def aggregate(trial, reference):
    summary = calibration.summarize(trial["calibration"])
    boards = trial["boards"]
    cache = boards["cache"]
    results = _validate(boards["cases"], cache, reference)
    stats = [item["all"] for block in results.values() for item in block.values()]
    passed = summary["fem"]["within"] == len(trial["calibration"]) and not any(
        r["alert"] for r in stats
    )
    return dict(
        calibration=summary,
        boards=results,
        kcl_na=max(r["kcl_na"] for r in stats),
        energy_nw=max(r["energy_nw"] for r in stats),
        nodes=max(s.get("nodes", 0) for s in cache.values()),
        solutions=len(cache),
        open=sum(v.get("issue") == "open_port" for v in cache.values()),
        status="numerical_checks_passed" if passed else "review",
    )


def load(folder):
    data = core._read_record(folder / "record.json")
    need(contract.pin(data) == STAMP and data["source"] == sources(folder), "record")
    early = core._read_record(folder / "first.json")
    need(
        contract.pin(early) == data["early"]
        and calibration.summarize(early["rows"]) == data["initial"],
        "first",
    )
    parent = cells.load(folder.parent / "v76")
    need(contract.pin(aggregate(data["trial"], parent)) == contract.pin(data["summary"]), "summary")
    return data
