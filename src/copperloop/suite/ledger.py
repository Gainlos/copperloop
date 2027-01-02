"""Evidence-backed requirement states for selected recorded development controls."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ..design import audit as design
from ..expansion import audit as expansion
from ..firmware import audit as firmware
from ..functional.grade import write_json
from ..indicator import audit as indicator
from ..replacement import audit as replacement
from ..stress import audit as stress
from .audit import read
from .pack import digest, require

PROTOCOL = "copperloop-requirements-1"
SOURCES = {
    "v16": design,
    "v17": stress,
    "v18": firmware,
    "v19": indicator,
    "v23": expansion,
    "v25": replacement,
}
# Numeric bands after PCBA-Bench, Appendix B, Table B1. Gate assignments are local.
BANDS = {
    "basic": (0, 0),
    "unusable": (5, 10),
    "critical": (15, 35),
    "major": (40, 60),
    "minor": (65, 90),
}
TERMS = {
    "input": ("交付文件有效", "basic"),
    "erc": ("原理图规则", "unusable"),
    "drc": ("布线规则及连通性", "unusable"),
    "parity": ("原理图与 PCB 一致", "unusable"),
    "netlist": ("网络与器件读回", "unusable"),
    "geometry": ("铜线形状与长度", "unusable"),
    "mechanical": ("器件间距与板框", "unusable"),
    "topology": ("电路拓扑完整", "unusable"),
    "procurement": ("物料与预算", "major"),
    "behavior": ("电压与供电电流", "major"),
    "program": ("控制程序可解析", "basic"),
    "frontend": ("前端通过 D02 验收", "unusable"),
    "execution": ("每次采样最多执行 96 条指令", "major"),
    "timing": ("响应时序与误触发", "major"),
    "added": ("新增功能已交付", "basic"),
    "native_clean": ("原生规则检查", "unusable"),
    "protected": ("原工程保持不变", "critical"),
    "warnings": ("原有告警保持不变", "major"),
    "terminals": ("引脚与网络对应", "unusable"),
    "placement": ("位置与间隙", "unusable"),
    "copper": ("新增走线与锚点", "unusable"),
    "readback": ("保存后器件匹配", "unusable"),
    "on": ("点亮电流", "major"),
    "off": ("关闭电流", "major"),
    "short": ("短接故障电流", "critical"),
    "rating": ("电阻功耗", "critical"),
    "stock": ("共享库存充足", "major"),
    "polarity": ("发光二极管极性", "critical"),
    "delivery": ("布线、原工程保护与网表", "unusable"),
    "existing": ("原传感器功能", "critical"),
    "addition": ("新端口运行电压", "major"),
    "near_short": ("原端口短路", "critical"),
    "accessory_fault": ("新增端口短路", "critical"),
    "startup": ("上电时序", "major"),
    "budget": ("总价上限", "minor"),
    "height": ("外壳限高", "unusable"),
    "contacts": ("焊盘最小接触面积", "unusable"),
    "led_rating": ("替代件额定电流", "critical"),
}
BRANCH = ("on", "off", "short", "rating", "polarity")


def score(checks):
    failed = [c["severity"] for c in checks if c["state"] == "failed"]
    if not failed:
        require(checks and all(c["state"] == "met" for c in checks), "Unexplained missing result")
        return dict(severity="full", score=1.0)
    band = next(k for k in BANDS if k in failed)
    low, high = BANDS[band]
    return dict(severity=band, score=max(low, high - 3 * (len(failed) - 1)) / 100)


def pointer(data, trail):
    for key in trail.split("/"):
        data = data[int(key)] if type(data) is list else data[key]
    return data


class Card:
    def __init__(self, row, files):
        self.row = row
        self.files = files
        self.checks = {}

    def add(self, key, trail, *, passed=None, depends=(), files=None):
        name = key.split("/")[-1]
        title, severity = TERMS[name]
        require(key not in self.checks, "Repeated requirement")
        blocks = [p for p in depends if self.checks[p]["state"] != "met"]
        value = pointer(self.row, trail)
        if blocks:
            require(passed is None, "Verdict supplied for blocked requirement")
            state = "blocked"
        else:
            flag = value if passed is None else passed
            require(type(flag) is bool, "Missing requirement observation")
            state = "met" if flag else "failed"
        self.checks[key] = dict(
            id=key,
            title=title,
            state=state,
            severity=severity,
            source="/" + trail,
            blocked_by=blocks,
            files=files or self.files,
        )

    def gate(self, key, depends=()):
        self.add(
            key, "gates/" + key if key in self.row.get("gates", {}) else "status", depends=depends
        )

    def finish(self):
        checks = list(self.checks.values())
        outcome = score(checks)
        require((outcome["score"] == 1) == self.row["passed"], "Grade differs from the original")
        return dict(**outcome, checks=checks)


def design_card(row):
    c = Card(row, ["design.json"])
    c.add("input", "status", passed=row["status"] != "invalid_artifact")
    roots = ("erc", "drc", "parity", "netlist", "geometry", "mechanical", "topology")
    for name in (*roots, "procurement"):
        c.gate(name, ("input",))
    c.gate("behavior", roots)
    return c.finish()


def controller_card(row):
    c = Card(row, ["firmware.hex"])
    state = row["status"]
    decoded = state != "invalid_firmware"
    c.add("program", "status", passed=decoded)
    c.add(
        "frontend",
        "status",
        passed=state != "hardware_failure" if decoded else None,
        depends=("program",),
        files=["design.json"],
    )
    c.add(
        "execution",
        "status",
        passed=state != "budget_exhausted" if decoded and state != "hardware_failure" else None,
        depends=("frontend",),
    )
    c.add(
        "timing",
        "behavior/passed" if "behavior" in row else "status",
        depends=("execution",),
        files=["firmware.hex", "design.json"],
    )
    return c.finish()


def indicator_card(row):
    c = Card(row, ["patch.json"])
    for name in ("added", "native_clean", "protected", "warnings"):
        c.gate(name)
    for name in ("terminals", "placement", "copper", "readback"):
        c.gate(name, ("added",))
    dependencies = tuple(c.checks)
    for name in (*BRANCH, "stock"):
        c.gate(name, dependencies)
    return c.finish()


def extension_card(row):
    c = Card(row, ["patch.json"])
    supplied = row["status"] != "missing_feature"
    measured = row.get("probes", 0) > 0
    c.add("added", "status", passed=supplied)
    c.add(
        "delivery",
        "probes" if measured else "status",
        passed=measured if supplied else None,
        depends=("added",),
    )
    c.add("procurement", "eligible" if measured else "status", depends=("delivery",))
    for name in ("existing", "addition", "near_short", "accessory_fault", "startup"):
        c.gate(name, ("delivery",))
    return c.finish()


def replacement_card(row):
    c = Card(row, ["bom.csv", "placements.csv"])
    valid = row["status"] != "invalid_artifact"
    c.add("input", "status", passed=valid)
    for key in ("stock", "budget"):
        c.add(
            key,
            f"purchase/gates/{key}" if valid else "status",
            depends=("input",),
            files=["bom.csv"],
        )
    for lot in ("L01", "L02", "L03"):
        gates = row.get("lots", {}).get(lot, {}).get("gates", {})
        for name in ("height", "contacts", *BRANCH, "led_rating"):
            dep = "input" if name in ("height", "contacts") else lot + "/contacts"
            c.add(
                f"{lot}/{name}",
                f"lots/{lot}/gates/{name}" if name in gates else "status",
                depends=(dep,),
            )
    return c.finish()


MAPPINGS = {
    "v16": ("design", design_card),
    "v17": ("design", design_card),
    "v18": ("firmware", controller_card),
    "v19": ("indicator", indicator_card),
    "v23": ("expansion", extension_card),
    "v25": ("replacement", replacement_card),
}


def instructions(track, task):
    """Return the exact participant instruction, without exposing native projects."""
    if track == "indicator":
        from ..indicator.runner import ORDERS, instruction

        return instruction(ORDERS[task])
    if track in ("replacement", "expansion"):
        return (Path(__file__).parents[1] / track / "instruction.md").read_text(encoding="utf8")
    from ..design.contract import export
    from ..design.runner import BRIEFS
    from ..firmware.spec import export as controller

    with TemporaryDirectory() as folder:
        path = Path(folder) / "brief"
        if track == "firmware":
            controller(path)
        else:
            export(BRIEFS[task], path)
        return (path / "instruction.md").read_text(encoding="utf8")


def line_number(track, identifier, body):
    """Use an exact substring anchor so drift in the published order is detected."""
    name = identifier.split("/")[-1]
    if track == "design":
        text = {
            "input": "four fields",
            "procurement": "total stock",
            "mechanical": "pair of bodies",
            "topology": "DC path",
            "geometry": "duplicate or shorted",
            "behavior": "Satisfy all checks",
        }.get(name, "Every design rule")
    elif track == "firmware":
        text = {
            "program": "RV32I instructions",
            "execution": "96 instructions",
            "frontend": "front-end specification",
            "timing": "No additional output",
        }[name]
    elif track == "indicator":
        text = {
            "placement": "Keep these apart",
            "copper": "paths is an array",
            "added": "Fit one series",
            "terminals": "pin assignments",
            "protected": "Preserve existing",
            "warnings": "Preserve existing",
            "native_clean": "checks them in KiCad",
            "readback": "builds the schematic",
        }.get(name, "on-current window")
    elif track == "expansion":
        text = {
            "added": "Fit a second connector",
            "delivery": "DRC, ERC",
            "procurement": "Count all six",
            "existing": "Satisfy every",
            "addition": "Satisfy every",
            "startup": "at startup",
            "accessory_fault": "Short cases",
            "near_short": "Short cases",
        }[name]
    else:
        text = {
            "input": "Edit only",
            "stock": "total stock",
            "budget": "cost ceiling",
            "height": "enclosure limit",
            "contacts": "rectangular contacts",
            "polarity": "Connect the cathode",
        }.get(name, "The on current")
    (line,) = [n for n, s in enumerate(body.splitlines(), 1) if text in s]
    return line


def cards(root):
    sources = {}
    briefs = {}
    results = []
    for version, checker in SOURCES.items():
        folder = root / version / "controls"
        result = checker.check(folder)
        require(result["accepted"], "Source verification failed")
        track, convert = MAPPINGS[version]
        name = "results" if version == "v17" else "trials"
        path = folder / "summary.json"
        sources[version] = dict(
            path=path.relative_to(root).as_posix(),
            sha256=sha256(path.read_bytes()).hexdigest(),
            protocol=result["protocol"],
        )
        for index, row in enumerate(result[name]):
            task = row.get("task") or result.get("task") or result["case"]
            arm = (
                row["board"] + "-" + row["controller"]
                if version == "v18"
                else row["id"]
                if version == "v23"
                else row["arm"]
            )
            card = convert(row)
            if task not in briefs:
                text = instructions(track, task)
                briefs[task] = dict(
                    file="instruction.md", sha256=sha256(text.encode()).hexdigest(), text=text
                )
            for item in card["checks"]:
                item["line"] = line_number(track, item["id"], briefs[task]["text"])
                item["source"] = f"/{name}/{index}" + item["source"]
            results.append(
                dict(
                    id=f"{task}/{arm}",
                    task=task,
                    arm=arm,
                    track=track,
                    archive=version,
                    pointer=f"/{name}/{index}",
                    status=row["status"],
                    passed=row["passed"],
                    **card,
                )
            )
    require(len({r["id"] for r in results}) == len(results), "Duplicate control")
    return dict(protocol=PROTOCOL, sources=sources, briefs=briefs, records=results)


def ablation(rows, track, check):
    selected = [row for row in rows if row["track"] == track]
    states = [(r, next(c["state"] for c in r["checks"] if c["id"] == check)) for r in selected]
    admitted = [r for r, s in states if s == "met"]
    return dict(
        requirement=check,
        count=len(states),
        met=len(admitted),
        excluded=[r["id"] for r, s in states if s == "blocked"],
        failed=sum(s == "failed" for _, s in states),
        passed=sum(r["passed"] for r in admitted),
        incomplete=[r["id"] for r in admitted if not r["passed"]],
    )


def summarize(data):
    rows = data["records"]
    states = Counter(c["state"] for r in rows for c in r["checks"])
    return dict(
        protocol=PROTOCOL,
        models=0,
        scope="development_controls",
        cards_sha256=digest(data),
        trials=len(rows),
        tasks=len({t["task"] for t in rows}),
        passed=sum(r["passed"] for r in rows),
        requirements=sum(states.values()),
        states=dict(states),
        severity=dict(Counter(r["severity"] for r in rows)),
        by_track=dict(Counter(r["track"] for r in rows)),
        drc=ablation(rows, "design", "drc"),
        frontend=ablation(rows, "firmware", "frontend"),
    )


def generate(root, out):
    data = cards(root)
    result = summarize(data)
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "cards.json", data)
    write_json(out / "summary.json", result)
    return result


def check(root, archive):
    data = cards(root)
    result = summarize(data)
    require(
        digest(read(archive / "cards.json")) == result["cards_sha256"]
        and digest(result) == digest(read(archive / "summary.json")),
        "Changed requirement ledger",
    )
    return result
