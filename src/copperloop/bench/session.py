"""One in-memory work order. The host owns paths, exposure and fresh native review."""

import re
from copy import deepcopy
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..lineage import gateway
from ..multiplex import inspection, limits, native, study
from ..transferlab.contract import need
from . import briefs, probe, schemas

MAX_CALLS = 12
MAX_TESTS = 4
MAX_EDITS = 1


def validate(order, proposal):
    need(
        type(proposal) is dict and set(proposal) == {"design", "thresholds", "positions"},
        "proposal",
    )
    design = proposal["design"]
    need(type(design) is list and len(design) == 5, "design")
    profile = study.profile(order)
    limits.validate(profile, design)
    cuts = proposal["thresholds"]
    need(type(cuts) is list, "thresholds")
    inspection.thresholds(canonical(dict(thresholds=cuts)))
    slots = proposal["positions"]
    need(
        type(slots) is dict and set(slots) == ({"A", "B"} if order == "shared" else {"A"}),
        "positions",
    )
    for k, v in slots.items():
        native.load(profile, k, v)
    return study.expand(order, dict(status="proposed", **proposal))


def identify(brief, proposal, revision):
    versions = validate(brief["order"], proposal)
    hashes = {tag: fingerprint(files) for tag, (_, files) in versions.items()}
    policy = {
        k: digest(Path(__file__).with_name(k + ".py").read_bytes())
        for k in ("session", "schemas", "probe")
    }
    context = dict(
        revision=revision, contract=brief, proposal=proposal, files=hashes, policy=policy
    )
    return digest(canonical(context)), hashes


class Desk:
    def __init__(self, name):
        self.brief = briefs.initial(name)
        self.design = self.brief["proposal"]
        self.order = self.brief["order"]
        self.edits = self.tests = self.calls = 0
        self.head, self.files = identify(self.brief, self.design, 0)
        self.checked = {}
        self.outcome = None
        self.history = []
        self.seen = {}

    def state(self):
        return dict(
            head=self.head,
            files=self.files,
            edits_left=MAX_EDITS - self.edits,
            tests_left=MAX_TESTS - self.tests,
            calls_left=MAX_CALLS - self.calls,
            closed=self.outcome is not None,
        )

    def _apply(self, name, args):
        need(self.outcome is None, "sealed")
        if name == "monitor_brief":
            return dict(
                order=self.order,
                spec=self.brief["spec"],
                draft=self.design,
                tested={k: r["scope"] for k, r in self.checked.items()},
                coverage="Electrical estimates only. No KiCad, copper, SPICE or release approval.",
                intent="Read 00, 01, 10, 11 in ascending order. Use the same BOM and fixed cuts across assemblies.",
            )
        need(args["head"] == self.head, "stale_head")
        if name == "monitor_measure":
            tag = args["assembly"]
            need(type(tag) is str and tag in self.files, "assembly")
            scope = args["scope"]
            need(scope in ("nominal", "endpoints"), "scope")
            need(self.tests < MAX_TESTS, "test_budget")
            load = native.load(study.profile(self.order), tag, self.design["positions"][tag])
            sample = probe.measure(
                self.brief["spec"], self.design["design"], self.design["thresholds"], load, scope
            )
            result = dict(
                head=self.head,
                file=self.files[tag],
                assembly=tag,
                scope=scope,
                extra_pf=load,
                reading=sample,
            )
            entry = dict(**result, receipt=digest(canonical(result)))
            self.checked[tag] = entry
            self.tests += 1
            return dict(test=entry)
        if name == "monitor_revise":
            need(self.edits < MAX_EDITS, "revision_budget")
            resistors = args["resistors_k"]
            need(type(resistors) is list and len(resistors) == 3, "resistors_k")
            proposal = dict(
                design=[args["shape"], *resistors, args["capacitor_pf"]],
                positions=args["positions"],
                thresholds=args["thresholds"],
            )
            new, files = identify(self.brief, proposal, self.edits + 1)
            need(files != self.files, "unchanged")
            need(MAX_TESTS - self.tests >= len(files), "retest_budget")
            self.design, self.head, self.files = proposal, new, files
            self.edits += 1
            self.checked = {}
            return dict(draft=proposal, requires_retest=sorted(files))
        need(name == "monitor_finish" and args["action"] in ("submit", "refer"), "action")
        action = args["action"]
        if action == "submit":
            need(self.files.keys() == self.checked.keys(), "missing_tests")
        result = dict(
            action=action,
            head=self.head,
            files=self.files,
            proposal=self.design if action == "submit" else None,
            tests={k: r["receipt"] for k, r in self.checked.items()},
            warnings={k: r["reading"]["failures"] for k, r in self.checked.items()},
            approved=False,
        )
        self.outcome = result
        return dict(final=result)

    def call(self, name, arguments):
        try:
            need(type(arguments) is dict and type(name) is str and name in schemas.SCHEMAS, "tool")
            need(len(canonical(arguments)) <= 4096, "oversize")
            args = deepcopy(arguments)
            request = digest(canonical([name, args]))
        except (ArithmeticError, TypeError, RecursionError, ValueError):
            return dict(ok=False, error="invalid_request")
        ident = args.get("request_id")
        uses_id = (
            name != "monitor_brief"
            and type(ident) is str
            and re.fullmatch("[a-zA-Z0-9_-]{1,32}", ident)
        )
        if uses_id and ident in self.seen:
            earlier, reply = self.seen[ident]
            return deepcopy(reply) if request == earlier else dict(ok=False, error="id_conflict")
        if self.calls >= MAX_CALLS:
            return dict(ok=False, error="call_budget")
        self.calls += 1
        try:
            need(set(args) == set(schemas.SCHEMAS[name]["required"]), "fields")
            if name != "monitor_brief":
                need(uses_id, "request_id")
                need(
                    type(args["head"]) is str and re.fullmatch("[0-9a-f]{64}", args["head"]), "head"
                )
            content = self._apply(name, args)
            result = dict(ok=True, **self.state(), **content)
        except ValueError as exc:
            code = str(exc)
            result = dict(
                ok=False,
                error=code if re.fullmatch("[a-z_]{1,40}", code) else "input",
                **self.state(),
            )
        if uses_id:
            self.seen[ident] = (request, deepcopy(result))
        self.history.append(
            dict(tool=name, request=request, response=digest(canonical(result)), ok=result["ok"])
        )
        return deepcopy(result)

    def public(self):
        return gateway.Public(schemas.SCHEMAS, self.call)
