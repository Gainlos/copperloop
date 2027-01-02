"""Isolated v1.6.2 development calibration. No topology leaves the worker."""

import base64
import json
import random
import re
import secrets
import subprocess
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree as ET

from .graphs import Graph, anonymous, classify, compare

APPROVED = ("CTL01", "PWR05", "PWR10", "SNS07")
# v39 admission and the intrinsic dimensions of the previously observed modules.
DIMENSIONS = {
    "CTL01": (25, 24, 15),
    "PWR05": (43, 27, 18),
    "PWR10": (37, 20, 7),
    "SNS07": (33, 18, 28),
}
FAMILIES = {
    "usb_pair": "independent_synthetic",
    "same_part": "independent_synthetic",
    "passive": "independent_synthetic",
    "reference_block": "stress_single_ring",
    "common_filter": "stress_two_hop",
}
SEED = 162000


def require(condition):
    if not condition:
        raise ValueError("invalid_lineage_evidence")


def _read_xml(key, payload):
    require(key in APPROVED and payload["count"] == list(DIMENSIONS[key][:2]))
    path = Path("/tmp") / key
    path.mkdir()
    for role_name, suffix in (("schematic", "sch"), ("project", "pro")):
        with (path / ("source.kicad_" + suffix)).open("xb") as output:
            output.write(base64.b64decode(payload["data"][role_name], validate=True))
    subprocess.run(
        [
            "kicad-cli",
            "sch",
            "export",
            "netlist",
            "--format",
            "kicadxml",
            "-o",
            "graph.xml",
            "source.kicad_sch",
        ],
        cwd=path,
        check=True,
        capture_output=True,
        timeout=35,
    )
    raw = (path / "graph.xml").read_bytes()
    require(b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper())
    xml = ET.fromstring(raw)
    parts = {}
    symbol = {}
    for part in xml.findall("./components/comp"):
        ref = part.attrib["ref"]
        require(ref not in parts)
        parts[ref] = (part.findtext("footprint", ""), part.findtext("value", ""))
        symbol[ref] = part.find("libsource").get("part", "")
    wires = set()
    pins = defaultdict(set)
    for net in xml.findall("./nets/net"):
        nodes = []
        for node in net.findall("node"):
            ref, pin = node.get("ref"), node.get("pin")
            require(ref in parts and pin not in pins[ref])
            pins[ref].add(pin)
            nodes.append((ref, pin))
        if len(nodes) > 1:
            wires.add(tuple(sorted(nodes)))
    # Upstream hash validates the exact input only. Do not use it for matching.
    verified = (
        json.dumps(
            [parts, sorted(wires)], ensure_ascii=True, sort_keys=True, allow_nan=False, indent=2
        )
        + "\n"
    ).encode()
    require(sha256(verified).hexdigest() == payload["hash"])
    require([len(parts), len(wires)] == payload["count"])
    return parts, symbol, wires, pins


def measured():
    require(subprocess.check_output(["kicad-cli", "version"], timeout=10).strip() == b"10.0.8")
    bundle = json.load(sys.stdin)
    require(tuple(bundle) == APPROVED)
    inputs = {k: _read_xml(k, v) for k, v in bundle.items()}
    return inputs


def permuted(g, rng):
    old = list(range(len(g.labels)))
    rng.shuffle(old)
    index = {v: i for i, v in enumerate(old)}
    groups = []
    for net in g.groups:
        nodes = [(index[i], p) for i, p in net]
        rng.shuffle(nodes)
        groups.append(tuple(nodes))
    rng.shuffle(groups)
    return Graph(tuple(g.labels[i] for i in old), tuple(groups))


def local_change(g):
    # Swap one passive value, then add a branch across two real terminal groups.
    labels = list(g.labels)
    i = next(i for i, label in enumerate(labels) if label[0] == "resistor")
    labels[i] = ("resistor", "91k")
    base = len(labels)
    labels.extend([("resistor", "37k"), ("capacitor", "13n")])
    nets = list(g.groups)
    left, right = sorted(range(len(nets)), key=lambda t: len(nets[t]))[:2]
    nets[left] += ((base, "1"),)
    nets[right] += ((base + 1, "2"),)
    nets.append(((base, "2"), (base + 1, "1")))
    return Graph(tuple(labels), tuple(nets))


def module(g):
    # Select the most connected active package, not the highest matcher result.
    counts = Counter(i for net in g.groups for i, p in net if g.labels[i][0] == "chip")
    root = max(counts, key=counts.get)
    one = {
        i for net in g.groups if len(net) <= 7 and any(t == root for t, p in net) for i, p in net
    }
    two = {i for net in g.groups if len(net) <= 4 and any(t in one for t, p in net) for i, p in net}
    chosen = sorted(one | two)
    require(1 < len(chosen) < len(g.labels))
    index = {v: i for i, v in enumerate(chosen)}
    retained = [tuple((index[t], p) for t, p in net if t in index) for net in g.groups]
    return Graph(tuple(g.labels[i] for i in chosen), tuple(net for net in retained if len(net) > 1))


def synthetic(family, n, side):
    # Paired fixtures are authored directly from separate incidence formulas.
    # No original devices or graph IDs are read here. Only generic patterns overlap.
    labels = []
    groups = []

    def device(kind, value):
        labels.append((kind, value))
        return len(labels) - 1

    def connect(*nodes):
        groups.append(tuple((i, str(p)) for i, p in nodes))

    def rc(n):
        return device(
            "resistor" if n % 2 == 0 else "capacitor", str(13 + n) + ("k" if n % 2 == 0 else "n")
        )

    if family == "usb_pair":
        x = device("port", "usb")
        a = device("resistor", "5.1k")
        b = device("resistor", "5.1k")
        connect((x, "A5"), (a, 1))
        connect((x, "B5"), (b, 1))
        connect((x, "A1"), (a, 2), (b, 2))
        # A shared transport IC on the connector must not dominate the verdict.
        common = device("chip", "demo44")
        connect((x, "A6"), (common, 1))
        for i in range(4):
            connect((common, 2 + i), (rc(i), 1))
        host = device("chip", f"{side}host{n}")
        connect((host, 1), (common, 7))
        for j in range(2 + n + side):
            connect((host, 2 + j), (rc(j + 10 + side), 1))
    elif family in ("same_part", "reference_block", "common_filter"):
        anchor = device("chip", f"part{n}")
        size = 9 + n
        ordered = [rc(i) for i in range(size)]
        shared = n if family == "same_part" else 6
        for k in range(size):
            other = k if side == 0 or k < shared else shared + (k + 1 - shared) % (size - shared)
            connect((anchor, k + 1), (ordered[other], 1))
        if family == "common_filter":
            # Adversarial: a common two-hop recipe is not proof of ancestry.
            for j in range(2):
                connect((ordered[j], 2), (rc(80 + j), 1))
        if family in ("reference_block", "common_filter"):
            host = device("chip", f"host{side}variant{n}")
            connect((anchor, size + 1), (host, 1))
            for j in range(4 + n):
                connect((host, j + 2), (rc(20 + j + side * 10), 1))
    elif family == "passive":
        # Same BOM, either a chain or parallel branches.
        nodes = [rc(i) for i in range(7 + n)]
        if not side:
            for a, b in zip(nodes[:-1], nodes[1:], strict=True):
                connect((a, 2), (b, 1))
        else:
            for p in (1, 2):
                connect(*[(i, p) for i in nodes])
    else:
        raise ValueError("fixture")
    return Graph(tuple(labels), tuple(groups))


def implant(g):
    # Embed an intact clipped module into a separately generated host, joined
    # via one bus. There is no disconnected fragment or filename hint.
    host = synthetic("same_part", 1, 0)
    off = len(g.labels)
    groups = list(g.groups)
    target = max(range(len(groups)), key=lambda i: len(groups[i]))
    groups[target] += ((off, "20"),)
    groups.extend(tuple((t + off, p) for t, p in net) for net in host.groups)
    return Graph(g.labels + host.labels, tuple(groups))


def _observations(inputs_by_id):
    rng = random.Random(SEED)
    graphs = {}
    summary = {}
    rows = []

    def record(group, name, a, b):
        outcome = compare(a, b)
        require(compare(b, a) == outcome)
        require(compare(permuted(a, rng), permuted(b, rng)) == outcome)
        rows.append(dict(group=group, case=name, parts=[len(a.labels), len(b.labels)], **outcome))

    for tag, inputs in inputs_by_id.items():
        g = anonymous(inputs)
        graphs[tag] = g
        summary[tag] = dict(dev=True, validated=True, parts=len(g.labels), nets=len(g.groups))
        extracted = module(g)
        for kind, other in (
            ("rename_reorder", anonymous(inputs, rng)),
            ("local_eco", local_change(g)),
            ("clipped", extracted),
            ("transplant", implant(extracted)),
        ):
            record("known_derivative", tag + "_" + kind, g, permuted(other, rng))
    for a, b in combinations(graphs, 2):
        record("unknown_real", a + "_" + b, graphs[a], graphs[b])
    for family, group in FAMILIES.items():
        for i in range(4):
            record(
                group,
                family + "_" + str(i),
                synthetic(family, i, 0),
                synthetic(family, i, 1),
            )
    return dict(verified=summary, cases=rows, invariance_checks=2 * len(rows))


def _bundle(parent, cache):
    from ..extension import trial
    from ..transferlab import originals

    refs = originals.references(parent)
    if set(refs) != set(APPROVED[:3]):
        raise ValueError("unexpected input set")
    job = {}
    for key in APPROVED:
        project = (
            trial.original(parent / "v42", cache)
            if key == "SNS07"
            else originals.load(refs, key, cache, fetch_online=False)
        )
        structure = project.recorded["structure"]
        if (
            project.recorded["id"] != key
            or project.recorded["issue"]
            or structure["changed"]
            or structure["differences"]
            or structure["unmatched"]
            or sum(name.endswith(".kicad_sch") for name in project.snapshot) != 1
        ):
            raise ValueError("structural lock differs")
        job[key] = dict(
            hash=structure["circuit_sha256"],
            count=[structure["parts"], structure["nets"]],
            data={
                role: base64.b64encode(project.snapshot[project.paths[role]]).decode()
                for role in ("schematic", "project")
            },
        )
    return json.dumps(job).encode()


def measure(parent: Path, cache: Path, image: str) -> dict:
    """Run only the four admitted development inputs. Never use an online fallback."""
    from ..blind.workorder import parse

    _image(image)
    job = _bundle(parent, cache)
    name = "lineage-v162-" + secrets.token_hex(10)
    cmd = [
        "docker",
        "run",
        "--name",
        name,
        "--rm",
        "--pull=never",
        "--platform",
        "linux/amd64",
        "--user",
        "65532:65532",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--memory",
        "2g",
        "--memory-swap",
        "2g",
        "--cpus",
        "1",
        "--pids-limit",
        "128",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=512m,mode=1777",
        "-w",
        "/tmp",
        "-e",
        "HOME=/tmp",
        "-e",
        "LC_ALL=C",
        "-e",
        "XDG_CONFIG_HOME=/tmp/config",
        "-e",
        "XDG_CACHE_HOME=/tmp/cache",
        "-e",
        "PYTHONPATH=/code",
        "-v",
        f"{Path(__file__).with_name('graphs.py').resolve()}:/code/lineage/graphs.py:ro",
        "-v",
        f"{Path(__file__).resolve()}:/code/lineage/development.py:ro",
        "--entrypoint",
        "python",
        "-i",
        image,
        "-B",
        "-m",
        "lineage.development",
    ]
    try:
        p = subprocess.run(cmd, input=job, capture_output=True, timeout=200)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=20)
        raise RuntimeError("budget exceeded") from None
    if p.returncode:
        raise RuntimeError("isolated analysis failed", p.returncode)

    observations = parse(p.stdout)
    require(
        type(observations) is dict
        and set(observations) == {"cases", "verified", "invariance_checks"}
    )
    data = _receipt(image, observations)
    audit(data)
    return data


def _image(value):
    if type(value) is not str or not re.fullmatch("sha256:[0-9a-f]{64}", value):
        raise ValueError("resolved_image_required")


def _queue(rows):
    """Six development pairs only. Never produce unions or clear a split."""
    priority = {"possible_lineage": 1, "review": 2, "insufficient_signal": 3}
    queue = []
    for row in rows:
        if row["group"] != "unknown_real":
            continue
        decision = row["decision"]
        queue.append(
            dict(
                case=row["case"],
                priority=priority[decision],
                signal=decision,
                usb_pattern=row["usb_pattern"],
                status="pending_manual_review",
            )
        )
    return sorted(queue, key=lambda r: (r["priority"], r["case"]))


def _receipt(image, observations):
    from ..blind.workorder import canonical, digest

    rows = observations["cases"]
    groups = sorted({row["group"] for row in rows})
    totals = {
        g: dict(Counter(row["decision"] for row in rows if row["group"] == g)) for g in groups
    }
    initial = dict(Counter(r["group"] for r in rows if r["initial_possible"]))
    return dict(
        schema="lineage-development-v1",
        scope="dev",
        image=image,
        engine="10.0.8",
        seed=SEED,
        method="pin-neighbourhood-screen-1",
        post_hoc_two_hop=True,
        automatic_merge=False,
        initial_possible=initial,
        totals=totals,
        review_queue=_queue(rows),
        observations_sha256=digest(canonical(observations)),
        **observations,
    )


def _plan():
    for tag in APPROVED:
        n, _, clip = DIMENSIONS[tag]
        for variant, m in (
            ("rename_reorder", n),
            ("local_eco", n + 2),
            ("clipped", clip),
            ("transplant", clip + 11),
        ):
            yield "known_derivative", tag + "_" + variant, [n, m], None
    for a, b in combinations(APPROVED, 2):
        yield "unknown_real", a + "_" + b, [DIMENSIONS[a][0], DIMENSIONS[b][0]], None
    for family, group in FAMILIES.items():
        for i in range(4):
            a, b = synthetic(family, i, 0), synthetic(family, i, 1)
            yield group, f"{family}_{i}", [len(a.labels), len(b.labels)], compare(a, b)


def audit(data: dict) -> dict:
    """Replay synthetic pairs and classify recorded counts. Does not open CAD.

    The external protocol must authenticate the measurements (including the
    image). Only native re-execution can re-observe the four real graphs.
    """
    from ..blind.workorder import canonical

    require(type(data) is dict)
    image = data.get("image")
    _image(image)
    rows = data.get("cases")
    require(type(rows) is list and len(rows) == 42)
    rebuilt = []
    for row, (group, case, sizes, expected) in zip(rows, _plan(), strict=True):
        require(type(row) is dict)
        if expected is None:
            local = row.get("local")
            require(type(local) is list and len(local) <= sizes[0] * sizes[1])
            expected = classify(row.get("same_refinement"), row.get("usb_pattern"), local)
            require(
                all(e["smaller_degree"] < min(sizes) and e["shared_pins"] <= 256 for e in local)
            )
            expected["local"] = sorted(local, key=lambda x: tuple(x[k] for k in sorted(x)))
            if case.endswith("_rename_reorder"):
                require(expected["same_refinement"])
        rebuilt.append(dict(group=group, case=case, parts=sizes, **expected))
    metadata = {
        k: dict(dev=True, validated=True, parts=n, nets=m) for k, (n, m, _) in DIMENSIONS.items()
    }
    replay = _receipt(
        image, dict(verified=metadata, cases=rebuilt, invariance_checks=2 * len(rebuilt))
    )
    require(canonical(data) == canonical(replay))
    return dict(
        pairs=len(rebuilt),
        **{
            k: replay[k]
            for k in (
                "scope",
                "post_hoc_two_hop",
                "automatic_merge",
                "invariance_checks",
                "totals",
                "initial_possible",
                "review_queue",
            )
        },
    )


if __name__ == "__main__":
    print(json.dumps(_observations(measured()), sort_keys=True, allow_nan=False))
