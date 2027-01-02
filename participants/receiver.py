"""Participant-only receiver design from raw KiCad files. Standard library, no grader import."""

import hashlib
import itertools
import json
import math
import re
import sys
from pathlib import Path

MODES = ("nominal", "center", "envelope")


def parse(text):
    # Only a trusted public KiCad file is read. Retain the numeric and named net forms.
    levels = [[]]
    for hit in re.finditer(r'\(|\)|"(?:[^"\\]|\\.)*"|[^()\s"]+', text):
        word = hit[0]
        if word == "(":
            levels.append([])
        elif word == ")":
            node = levels.pop()
            levels[-1].append(node)
        else:
            levels[-1].append(word[1:-1] if word.startswith('"') else word)
    (root,) = levels
    (document,) = root
    if document[0] != "kicad_pcb":
        raise ValueError("PCB expected")
    return document


def all_nodes(root, name):
    return [node for node in root[1:] if isinstance(node, list) and node[0] == name]


def recover(board, brief):
    parts = {}
    for fp in all_nodes(parse(board), "footprint"):
        props = {p[1]: p[2] for p in all_nodes(fp, "property")}
        ref = props["Reference"]
        pins = {}
        for p in all_nodes(fp, "pad"):
            net = all_nodes(p, "net")
            if net and p[1]:
                pins[p[1]] = net[0][-1]
        if pins:
            if ref in parts:
                raise ValueError("Ambiguous footprint")
            parts[ref] = pins, props["Value"]
    results = []
    for endpoint in brief["ports"]:
        driven = endpoint["driven_net"]
        port = parts[endpoint["reference"]][0][endpoint["pin"]]
        found = {}
        for ref, (pins, label) in parts.items():
            if not re.fullmatch("[RC][0-9]+", ref) or len(pins) != 2 or port not in pins.values():
                continue
            nets = set(pins.values())
            role = "shunt_" if "GND" in nets else "series_" if driven in nets else None
            if not role or role + ref[0] not in brief["stock_si"]:
                continue
            key = role + ref[0]
            if key in found:
                raise ValueError("Ambiguous passive assignment")
            found[key] = [ref, label]
        if found.keys() != brief["stock_si"].keys():
            raise ValueError("Incomplete passive assignment")
        results.append(dict(signal=endpoint["signal"], bindings=found))
    return results


def ramp(t, tau):
    """Unit response to a linear ramp over one microsecond, in microseconds."""
    if t <= 0:
        return 0
    if t < 1:
        return t + tau * math.expm1(-t / tau)
    return 1 + math.exp(-(t - 1) / tau) * tau * math.expm1(-1 / tau)


def voltage(s, series, shunt, cap, t):
    effective = 1 / (1 / series + 1 / shunt + 1 / s["load_ohm"])
    if s["sink_a"]:
        raise ValueError("Unexpected pulsed sink")
    dc = s["dc"]
    step = s["level"] - dc
    if not cap:
        if step:
            raise ValueError("Expected DC stimulus")
        return dc * effective / series, dc
    tau = 1e6 * cap * effective
    width = s["width_us"]
    response = ramp(t, tau) - (ramp(t - width, tau) if width else 0)
    delta = min(t, 1) - (max(0, min(t - width, 1)) if width else 0)
    return (dc + step * response) * effective / series, dc + step * delta


def margin(value, test):
    low, high = test["low"], test["high"]
    return min(value - low, high - value) / (high - low)


def factors(roles, tolerances, mode):
    yield [1] * len(roles)
    if mode == "envelope":
        yield from itertools.product(
            *[(1 - tolerances[r[-1]], 1 + tolerances[r[-1]]) for r in roles]
        )


def branch(brief, port, mode):
    stock = brief["stock_si"]
    roles = list(stock)
    tests = [
        (s, c)
        for s in brief["scenarios"]
        for c in s["checks"]
        if c["signal"] in (port["signal"], "isupply")
    ]
    offsets = list(factors(roles, brief["tolerances"], mode))
    for labels in itertools.product(*stock.values()):
        values = [stock[k][v] for k, v in zip(roles, labels, strict=True)]
        current = {}
        worst = 1
        for offset in offsets:
            parts = {k: v * f for k, v, f in zip(roles, values, offset, strict=True)}
            top, bottom, cap = parts["series_R"], parts["shunt_R"], parts.get("shunt_C")
            for s, test in tests:
                v, drive = voltage(s, top, bottom, cap, test["us"])
                if test["signal"] == "isupply":
                    amps = (drive - v) / top
                    key = s["key"], test["us"]
                    prev = current.get(key, (amps, amps))
                    current[key] = min(prev[0], amps), max(prev[1], amps)
                else:
                    worst = min(worst, margin(v, test))
                    if worst < 0:
                        break
            if worst < 0:
                break
        if worst >= 0:
            choice = {port["bindings"][r][0]: v for r, v in zip(roles, labels, strict=True)}
            yield choice, current, worst


def solve(brief, ports, mode):
    if mode not in MODES:
        raise ValueError("Policy")
    options = [list(branch(brief, p, mode)) for p in ports]
    tests = [
        ((s["key"], t["us"]), t)
        for s in brief["scenarios"]
        for t in s["checks"]
        if t["signal"] == "isupply"
    ]
    limit = brief["max_distinct_final_labels"]
    best = -1
    answer = None
    examined = eligible = 0
    for group in itertools.product(*options):
        examined += 1
        choices = {k: v for mapping, _, _ in group for k, v in mapping.items()}
        if limit and len(set(choices.values())) > limit:
            continue
        worst = min(g[2] for g in group)
        for key, t in tests:
            for i in (0, 1):
                amps = sum(item[1][key][i] for item in group)
                worst = min(worst, margin(amps, t))
        if worst >= 0:
            eligible += 1
            if answer is None or (mode != "nominal" and worst > best):
                answer, best = choices, worst
    original = {ref: v for p in ports for ref, v in p["bindings"].values()}
    changes = {k: v for k, v in (answer or {}).items() if v != original[k]}
    return changes, dict(
        ports=ports,
        branches=[len(o) for o in options],
        examined=examined,
        eligible=eligible,
        policy=mode,
        margin=best if answer else None,
        selection=answer,
    )


def run(root, mode):
    (board,) = (root / "project").glob("*.kicad_pcb")
    source = board.read_bytes()
    requirements = (root / "requirements.json").read_bytes()
    brief = json.loads(requirements)
    ports = recover(source.decode("utf8"), brief)
    changes, trace = solve(brief, ports, mode)
    message = (json.dumps(changes, sort_keys=True) + "\n").encode()
    (root / "changes.json").write_bytes(message)
    return dict(
        **trace,
        pcb_sha256=hashlib.sha256(source).hexdigest(),
        requirements_sha256=hashlib.sha256(requirements).hexdigest(),
        submission_sha256=hashlib.sha256(message).hexdigest(),
    )


if __name__ == "__main__":
    print(json.dumps(run(Path.cwd(), sys.argv[1]), allow_nan=False))
