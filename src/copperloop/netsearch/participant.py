"""Propose a circuit from per-terminal permissions and a stockroom of parts."""

from itertools import product

if __package__ == "code":
    from code import tests
else:
    from ..stresstest import participant as tests

CENTER = (0,) * 9


def estimate(spec, topology, design):
    """DC approximation using only public nominal inputs and a 2x2 solve."""
    r1, r4, r6 = design
    r2, r3, r5, r7 = spec["fixed"]
    source, drain, high = topology
    volts = {"V12": spec["supply"], "V5": spec["logic"], "GND": 0}
    limits = spec["limits"]
    bridges = (source == "HIGH") / r4 + (drain == "LOW") / r7
    g_low = 1 / r4 + 1 / r5 + (drain == "LOW") / r7
    g_high = 1 / r6 + 1 / r7 + (source == "HIGH") / r4
    c = volts.get(source, 0) / r4
    d = volts[high] / r6
    low = (g_high * c + bridges * d) / (g_high * g_low - bridges * bridges)
    upper = (g_low * d + bridges * c) / (g_high * g_low - bridges * bridges)
    volts.update(HIGH=upper, LOW=low)
    sense = {}
    peak = 0
    power = max(
        (volts[source] - low) ** 2 / r4,
        low**2 / r5,
        (volts[high] - upper) ** 2 / r6,
        (upper - volts[drain]) ** 2 / r7,
    )
    open_v = volts["V12"] * (r2 + r3) / (r1 + r2 + r3)
    impedance = r1 * (r2 + r3) / (r1 + r2 + r3)
    for name, resistance, external in spec["contacts"]:
        current = 0 if resistance is None else (open_v - external) / (impedance + resistance)
        node = open_v - current * impedance
        if name in ("bridge", "short", "injected"):
            peak = max(peak, abs(current))
        sense[name] = node * r3 / (r2 + r3)
        power = max(
            power,
            (volts["V12"] - node) ** 2 / r1,
            (node - sense[name]) ** 2 / r2,
            sense[name] ** 2 / r3,
        )
    legal = (
        peak * 1000 <= limits["contact_ma"]
        and power * 1000 <= limits["power_mw"]
        and max(*sense.values(), low, upper) <= volts["V12"] - limits["common_drop"]
    )
    room = []
    for k, v in sense.items():
        if k.startswith("pressed"):
            room.extend((v - low, upper - v))
        elif k in ("short", "bridge"):
            room.append(low - v)
        else:
            room.append(v - upper)
    return legal, round(1000 * min(room) - limits["guard_mv"], 6)


def plans(spec, arm):
    stock = tuple(spec["fitted"])
    options = product(*spec["ports"]) if arm.startswith("free") else [stock]
    space = product(options, product(*spec["stock"]))
    if arm == "first":
        return list(space)

    def order(item):
        top, parts = item
        feasible, mv = estimate(spec, top, parts)
        edits = sum(a != b for a, b in zip(top, stock, strict=True))
        return (not feasible, -mv, edits, top, parts)

    return sorted(space, key=order)


class Stop(Exception):
    pass


class Next(Exception):
    pass


class Finished(Exception):
    pass


def execute(spec, arm, measure):
    remaining = spec["budget"]
    for top, parts in plans(spec, arm):
        steps = 0

        def probe(point, top=top, parts=parts):
            nonlocal remaining, steps
            if remaining == 0:
                raise Stop
            marks = measure(top, parts, point)
            remaining -= 1
            steps += 1
            if min(marks) < 0:
                raise Next
            if steps == (1 if arm == "first" else 9 if arm.endswith("8") else 13):
                raise Finished
            return marks

        try:
            nominal = probe(CENTER)
            tests.plan("adaptive" if arm.endswith("12") else "orthogonal", 9, nominal, probe)
            raise ValueError("incomplete screen")
        except Stop:
            break
        except Next:
            continue
        except Finished:
            return dict(topology=list(top), design=list(parts))
    return dict(review=True)


def act(ask, arm):
    def observe(top, parts, point):
        args = dict(topology=list(top), design=list(parts), point=list(point))
        return ask("measure", args)["margins"]

    answer = execute(ask("order", {}), arm, observe)
    return ask("review" if "review" in answer else "submit", answer)
