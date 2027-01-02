"""Crossed sensitivity settings. No refitting or selected best-case runs."""

from ..docking import contract
from ..transferlab.contract import need
from . import native, solver

PORTS = {
    "SENSE": ("J2.2", "R1.1", "U2.4"),
    "VOUT": ("U1.5", "J2.1"),
    "GND": ("R1.2", "J1.2", "U2.5", "U1.2"),
}
PITCHES = (100, 75, 50)
PHASES = (0.25, 0.75)
CONTACTS = ("full", "local")


def analytic():
    """Centreline estimate for the main return trace and straight output, excluding planes."""
    high = (125 - 120.1625) * 0.0175 / (1.2 * 0.035)
    output = 0.0175 / 0.035 * ((96.55 - 95.1375) / 0.67 + (125 - 96.55) / 1.45)
    return dict(
        high_mohm=round(high, 6),
        output_mohm=round(output, 6),
        far_high_ma=round(high * 250 / 200, 6),
    )


def reduce(solution):
    sense, feed, ground = [solution[net]["mv"] for net in PORTS]
    tap_high = sense["U2.4"] - sense["R1.1"]
    tap_low = ground["R1.2"] - ground["U2.5"]
    loop = (
        feed["U1.5"]
        - feed["J2.1"]
        + sense["J2.2"]
        - sense["R1.1"]
        + ground["R1.2"]
        - ground["U1.2"]
    )
    need(
        loop > 0
        and all(
            abs(group[PORTS[k][1]]) < 1e-8
            for k, group in zip(PORTS, (sense, feed, ground), strict=True)
        ),
        "polarity",
    )
    return dict(
        feed_mohm=round(feed["U1.5"], 8),
        return_mohm=round(ground["R1.2"], 8),
        contact_mohm=round(sense["J2.2"], 8),
        local_ground_mohm=round(ground["U1.2"], 8),
        tap_high_mohm=round(tap_high, 8),
        tap_low_mohm=round(tap_low, 8),
        loop_mohm=round(loop, 8),
        kcl_na=max(s["kcl_na"] for s in solution.values()),
        energy_nw=max(s["power_error_nw"] for s in solution.values()),
        readings=[
            dict(
                load_ma=ma,
                added_uv=round((tap_high + tap_low) * ma, 6),
                bias_ma=round((tap_high + tap_low) * ma / 200, 7),
                copper_loss_uv=round(loop * ma, 5),
                terminal_mv=round(3300 - (200 + loop) * ma / 1000, 6),
            )
            for ma in (25, 250)
        ],
    )


def conduct(cache, card, net, pitch, phase, contact):
    local = contact == "local" and net != "VOUT"
    key = contract.pin(
        dict(
            planes=card.planes,
            metal=native.fingerprint(card.metal[net]),
            net=net,
            pitch=pitch,
            phase=phase,
            local=local,
        )
    )
    if key not in cache:
        try:
            cache[key] = solver.solve(card, net, PORTS[net], pitch, phase, local)
        except ValueError as e:
            code = str(e)
            if code not in (
                "singular",
                "open_port",
                "maximum_principle",
                "barrel",
                "pad",
                "source_sink",
                "unmeshed",
            ):
                raise
            cache[key] = dict(issue=code)
    return key, cache[key]


def configurations():
    for pitch in PITCHES:
        for phase in PHASES:
            for contact in CONTACTS:
                yield dict(um=pitch, phase=phase, contact=contact)


def point(cache, card, setting, open_net=False):
    ids = {}
    solution = {}
    for net in ["SENSE"] if open_net else PORTS:
        ids[net], solution[net] = conduct(
            cache, card, net, setting["um"], setting["phase"], setting["contact"]
        )
    if any("issue" in s for s in solution.values()):
        return dict(**setting, keys=ids, outcome="unmeasurable", values=None)
    if open_net:
        return dict(**setting, keys=ids, outcome="unexpected_path", values=None)
    return dict(**setting, keys=ids, outcome="measured", values=reduce(solution))


def study(data, case, cache):
    board = data | {native.NAME: native.change(data[native.NAME], case)}
    receipt, card = native.run(board)
    bad = receipt["parity"] or receipt["errors"]
    if bad or (receipt["unconnected"] and case != "open"):
        return dict(case=case, native=receipt, status="rejected", observations=[])
    trials = [point(cache, card, p, case == "open") for p in configurations()]
    return dict(
        case=case,
        native=receipt,
        status="open" if receipt["unconnected"] else "admitted",
        observations=trials,
    )
