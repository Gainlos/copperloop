"""Read actual project bytes, rerun KiCad and derive pickup limits from solved ports."""

from ..blind.workorder import digest
from ..docking import contract
from ..sheetdc import audit as grid
from ..sheetdc import measure, native
from ..sheetfem import dock
from ..transferlab.contract import need
from . import order, permit


def fingerprint(files):
    return contract.pin({name: digest(v) for name, v in files.items()})


def model(raw, cache):
    """Recompute the observations from the saved potentials during archive audit."""
    terms = raw["materials"]
    need(terms.keys() == measure.PORTS.keys() and len(raw["observations"]) == 12, "coverage")
    d = raw["native"]
    need(
        not d["errors"]
        and d["parity"] == d["unconnected"] == 0
        and d["version"] == "10.0.8"
        and d["zones"] == 3
        and d["vias"] == 18,
        "drc",
    )
    for t, setting in zip(raw["observations"], dock.schedule(), strict=True):
        need(all(t[k] == v for k, v in setting.items()), "sample")
        ids = {n: dock.label(label, n, setting) for n, label in terms.items()}
        need(t["keys"] == ids, "solution_identity")
        nets = {}
        for net, sid in ids.items():
            s = cache[sid]
            need(
                "issue" not in s and set(s["layers"]) == {"F.Cu", "In1.Cu", "In2.Cu", "B.Cu"},
                "numerical",
            )
            for layer in s["layers"].values():
                need(
                    layer["cells"] > 0
                    and layer["min_double_area"] > 0
                    and 0 <= layer["error"] <= max(layer["area"] * 1e-9, 1e-8),
                    "boundary",
                )
            nets[net] = {k: v for k, v in s.items() if k != "layers"}
            grid._check(net, nets[net])
            need(s["islands"] == 0 and s["power_error_nw"] <= 1, "passivity")
        need(contract.pin(t["values"]) == contract.pin(measure.reduce(nets)), "observation")
    for c in measure.CONTACTS:
        values = [t["values"] for t in raw["observations"] if t["contact"] == c]
        need(not grid.bounds(values)["alert"], "mesh_spread")
    return raw


def budget(item, raw):
    values = [r["values"] for r in raw["observations"]]
    modes = {}
    for i, load in enumerate((25, 250)):
        limit = order.limits(item, load)
        readings = [v["readings"][i] for v in values]
        need(all(x["load_ma"] == load for x in readings), "load")
        total = max(round(abs(x["bias_ma"]) * 1e6) for x in readings)
        modes[str(load)] = dict(limit, used_na=total, margin_na=limit["copper_na"] - total)
    taps = {}
    for side, name in (("plus", "tap_high_mohm"), ("minus", "tap_low_mohm")):
        offsets = [v[name] * 250 / 200 for v in values]
        need(min(offsets) >= -1e-6, "nonpassive")
        index = max(range(len(values)), key=lambda j: offsets[j])
        taps[side] = dict(witness=index, used_na=round(offsets[index] * 1e6))
    ok = min(t["margin_na"] for t in modes.values()) >= 0
    # If either untouched side alone can violate the limit, replacing only
    # the opposite side cannot provide a robust guarantee.
    lower = min(t["used_na"] for t in taps.values())
    review = lower > modes["250"]["copper_na"]
    return dict(limits=modes, taps=taps, ok=ok, proof_na=lower, review=review)


class Instrument:
    """A run-local network cache. Every new project still crosses the native gate."""

    def __init__(self):
        self.solutions = {}
        self.projects = {}

    def accept(self, initial, item, files):
        delta = permit.extract(initial, files, item)
        token = fingerprint(files)
        receipt, card = native.run(files)
        need(not receipt["errors"] and not receipt["parity"] and not receipt["unconnected"], "drc")
        permit.protect(initial, item, delta, card)
        materials = {net: dock.material(card, net) for net in measure.PORTS}
        observations = [
            dock.run(self.solutions, card, materials, s, measure.PORTS) for s in dock.schedule()
        ]
        raw = dict(native=receipt, materials=materials, observations=observations)
        model(raw, self.solutions)
        if token in self.projects:
            need(contract.pin(self.projects[token]) == contract.pin(raw), "inconsistent_replay")
        self.projects[token] = raw
        return dict(sha=token, delta=delta, measurement=budget(item, raw))

    def snapshot(self):
        keys = {
            k for r in self.projects.values() for t in r["observations"] for k in t["keys"].values()
        }
        return dict(projects=self.projects, solutions={k: self.solutions[k] for k in keys})


def delta_proof(start, finish, projects):
    change = finish["delta"]
    k = change["side"]
    before = projects[start["sha"]]
    after = projects[finish["sha"]]
    if k is None:
        need(start == finish, "not_unchanged")
        return
    net = {"plus": "SENSE", "minus": "GND"}[k]
    for n in measure.PORTS:
        need((before["materials"][n] == after["materials"][n]) == (n != net), "protected_network")
    need(
        after["native"]["segments"] == before["native"]["segments"] - 3 + len(change["path"]) - 1,
        "segments",
    )
