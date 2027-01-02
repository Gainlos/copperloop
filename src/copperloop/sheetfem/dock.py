"""Reuse the exact board reader, ports and reduction, change only the field model."""

from ..docking import contract
from ..sheetdc import measure, native
from ..transferlab.contract import need
from . import field

STEPS = (200, 100, 50)


def schedule():
    for um in STEPS:
        for phase in measure.PHASES:
            for contact in measure.CONTACTS:
                yield dict(um=um, phase=phase, contact=contact)


def material(card, net):
    return contract.pin(dict(planes=card.planes, metal=native.fingerprint(card.metal[net])))


def label(material_id, net, setting):
    full = net == "VOUT" or setting["contact"] == "full"
    return contract.pin(
        dict(body=material_id, net=net, step=setting["um"], phase=setting["phase"], full=full)
    )


def run(cache, card, identities, setting, ports):
    ids = {}
    solution = {}
    for net in ports:
        key = label(identities[net], net, setting)
        ids[net] = key
        if key not in cache:
            try:
                res = field.solve(
                    card,
                    net,
                    ports[net],
                    setting["um"],
                    setting["phase"],
                    setting["contact"] == "local" and net != "VOUT",
                )
            except (ValueError, RuntimeError) as exc:
                reason = str(exc)
                if not reason.isidentifier() or len(reason) > 40:
                    reason = "numeric_failure"
                res = dict(issue=reason)
            cache[key] = res
        solution[net] = cache[key]
    values = None
    if solution.keys() == measure.PORTS.keys() and not any("issue" in s for s in solution.values()):
        values = measure.reduce(solution)
    return dict(**setting, keys=ids, values=values)


def sample(inputs, case, cache):
    variant = inputs | {native.NAME: native.change(inputs[native.NAME], case)}
    receipt, card = native.run(variant)
    need(
        not receipt["errors"]
        and not receipt["parity"]
        and receipt["unconnected"] == int(case == "open"),
        "drc",
    )
    ports = dict(SENSE=measure.PORTS["SENSE"]) if case == "open" else measure.PORTS
    bodies = {net: material(card, net) for net in ports}
    trials = [run(cache, card, bodies, s, ports) for s in schedule()]
    return dict(case=case, native=receipt, materials=bodies, observations=trials)
