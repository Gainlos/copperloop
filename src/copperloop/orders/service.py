"""The only interface available on the MCP pipe. No user or export privileges."""

from ..amendments import gate
from ..dispatch import contract as c
from . import ledger as log
from .transport import validate


def public(s):
    return {k: s[k] for k in ("cursor", "epoch", "phase", "versions", "receipts", "parts", "spent")}


def support(s, draft):
    evidence = {(k, r["revision"]): r for k, r in s["receipts"].items()}
    return gate.check(draft, dict(versions=s["versions"], withdrawn=False), evidence, s["parts"])


def submit(s, action):
    tags = {"review": (), "split": c.STATIONS}.get(action, (action,))
    if any(t not in s["parts"] for t in tags):
        return "unsupported"
    draft = dict(
        versions={k: r["revision"] for k, r in s["receipts"].items()},
        proposal=dict(
            action="deliver" if tags else "review",
            variants=[dict(station=k, design=s["parts"][k]["design"]) for k in tags],
        ),
    )
    if support(s, draft) != "supported":
        return "unsupported"
    s.update(draft=draft, phase="draft" if tags else "review")
    return "ok"


def step(s, name, args):
    if name in c.QUESTIONS:
        if name in s["receipts"]:
            return "already_read"
        s["receipts"][name] = dict(answer=s["answers"][name], revision=s["versions"][name])
        s["interruptions"] += c.QUESTIONS[name]
    elif name == "select_parts":
        target = args["target"]
        if target in s["parts"]:
            return "already_read"
        s["parts"][target] = s["catalog"][target]
    else:
        return submit(s, args["action"])
    return "ok"


def bind(db):
    with log.transaction(db) as state:
        order = state["order"]

    def call(name, args):
        args = validate(name, args)
        if name == "brief":
            public_brief = c.brief("complete")
            public_brief.pop("strategy")
            return dict(
                **public_brief,
                max_operations_per_epoch=log.LIMIT,
                policy="Ask scope. For single get station and its parts. For both, prove common infeasible before split or review. Split requires permission and both sets of parts. Denial requires review. Submissions are drafts only.",
            )
        with log.transaction(db, order) as s:
            if name == "resume":
                return public(s)
            token = args["request"]
            prior = s["requests"].get(token)
            stamp = log.pin([name, args])
            if prior:
                if prior["stamp"] != stamp:
                    return dict(status="collision")
                if prior["cursor"] != s["cursor"]:
                    return dict(status="recorded")
                return dict(status=prior["status"], **public(s))
            if args["cursor"] != s["cursor"]:
                return dict(status="conflict")
            if s["phase"] != "open":
                return dict(status="closed")
            if s["spent"] >= log.LIMIT:
                return dict(status="budget_exhausted")
            result = step(s, name, args)
            s["spent"] += 1
            s["total"] += 1
            log.move(
                s,
                name,
                request=token,
                status=result,
                target=args.get("target") or args.get("action"),
            )
            s["requests"][token] = dict(stamp=stamp, cursor=s["cursor"], status=result)
            return dict(status=result, **public(s))

    return call
