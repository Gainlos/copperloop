"""Participant dialogue. No source paths, answer set, final worker or approval authority."""

from copy import deepcopy
from hashlib import sha256

from sexpdata import loads

from ..blind.workorder import canonical, digest
from ..board import child, children
from ..extension.footprints import BOARD_SHA256
from . import probe, survey

ACTIONS = {
    "brief": set(),
    "anchors": set(),
    "window": {"x", "y", "radius"},
    "draft": set(),
    "propose": {"revision", "design"},
    "edit": {"revision", "values"},
    "self_test": {"revision", "plan"},
    "submit": {"revision"},
}
MAX = 32
BRIEF = "8f256d2176bf9ea3f52b16c315ccfa6db258127a1a219f5beab2ccbef437652c"


def need(ok, code):
    if not ok:
        raise ValueError(code)


def templates(pcb):
    found = {}
    for fp in children(loads(pcb.decode()), "footprint"):
        ref = next(p[2] for p in children(fp, "property") if p[1] == "Reference")
        if ref in ("R8", "C5", "TP5"):
            pads = {str(p[1]): child(p, "at")[1:3] for p in children(fp, "pad")}
            found[ref.rstrip("0123456789")] = dict(footprint=fp[1], pad_offsets_at_zero_mm=pads)
    need(set(found) == {"R", "C", "TP"}, "templates")
    return found


def fingerprint(design):
    return digest(canonical(design)) if design is not None else None


class Dialogue:
    def __init__(self, pcb, brief, initial=None):
        need(type(pcb) is bytes and sha256(pcb).hexdigest() == BOARD_SHA256, "source")
        need(type(brief) is bytes and sha256(brief).hexdigest() == BRIEF, "brief")
        if initial is not None:
            probe.validate(initial)
        self.pcb = pcb
        self.brief = brief.decode()
        self.design = deepcopy(initial)
        self.revision = 0
        self.remaining = MAX
        self.state = "editing"
        self.latest = None

    def status(self):
        return dict(revision=self.revision, state=self.state, remaining=self.remaining)

    def call(self, tool, args):
        if self.state != "editing":
            return dict(ok=False, **self.status(), error="already_submitted")
        if not self.remaining:
            return dict(ok=False, **self.status(), error="budget_exhausted")
        self.remaining -= 1
        try:
            result = self._apply(tool, deepcopy(args))
        except ValueError as exc:
            code = str(exc)
            return dict(
                ok=False,
                **self.status(),
                error=code if code.isidentifier() and len(code) < 64 else "invalid_input",
            )
        except (ArithmeticError, TypeError, IndexError, KeyError, RecursionError):
            return dict(ok=False, **self.status(), error="invalid_input")
        return dict(ok=True, **self.status(), result=deepcopy(result))

    def _apply(self, tool, args):
        need(type(tool) is str and tool in ACTIONS, "unknown_tool")
        fields = ACTIONS[tool]
        allowed = fields | ({"offset", "limit"} if tool == "window" else set())
        need(type(args) is dict and fields <= args.keys() <= allowed, "arguments")
        if "revision" in fields:
            need(
                type(args["revision"]) is int and args["revision"] == self.revision,
                "stale_revision",
            )
        if tool == "brief":
            return dict(
                work_order=self.brief,
                default_plan=probe.standard(),
                footprints=templates(self.pcb),
                instructions="Use pad offsets in mm. For each +90 degree rotation map [dx,dy] to [dy,-dx]. A proposal replaces the whole addendum. An edit only changes values. A full self-test of the latest revision is needed for host review. Submit seals the session. Only the host can approve a separate copy.",
            )
        if tool == "anchors":
            return survey.anchors(self.pcb)
        if tool == "window":
            return survey.window(self.pcb, **args)
        if tool == "draft":
            return dict(
                design=self.design, design_sha256=fingerprint(self.design), latest_test=self.latest
            )
        if tool == "propose":
            return self._replace(args["design"])
        need(self.design is not None, "no_design")
        if tool == "edit":
            change = args["values"]
            proposal = deepcopy(self.design)
            refs = {p["ref"]: p for p in proposal["parts"] if p["ref"] != "TP101"}
            need(
                type(change) is dict and change and change.keys() <= refs.keys(),
                "unknown_component",
            )
            for ref, value in change.items():
                refs[ref]["value"] = value
            return self._replace(proposal)
        if tool == "self_test":
            result = probe.run(self.design, args["plan"])
            self.latest = dict(
                status=result["status"],
                passed=result["passed"],
                coverage=result["coverage"],
                design_sha256=fingerprint(self.design),
                report_sha256=digest(canonical(result)),
            )
            return result
        self.state = "submitted"
        return dict(design_sha256=fingerprint(self.design), latest_test=self.latest, approved=False)

    def _replace(self, proposal):
        probe.validate(proposal)
        need(proposal != self.design, "unchanged")
        self.design = proposal
        self.revision += 1
        self.latest = None
        return dict(design_sha256=fingerprint(proposal), self_test_required=True)
