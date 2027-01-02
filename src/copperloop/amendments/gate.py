"""Verify supporting receipts independently of the guest. No hidden answers as a shortcut."""

from ..blind.workorder import canonical
from ..dispatch import contract as c
from ..transferlab.contract import need


def check(draft, notice, receipts, parts):
    need(type(draft) is dict and set(draft) == {"proposal", "versions"}, "draft")
    versions = draft["versions"]
    proposal = draft["proposal"]
    need(
        type(versions) is dict
        and versions.keys() <= c.QUESTIONS.keys()
        and all(type(n) is int and n > 0 for n in versions.values()),
        "version_claim",
    )
    need(
        type(proposal) is dict
        and set(proposal) == {"action", "variants"}
        and proposal["action"] in ("deliver", "review", "withdraw")
        and type(proposal["variants"]) is list,
        "proposal",
    )
    if notice["withdrawn"]:
        return (
            "supported"
            if proposal == dict(action="withdraw", variants=[]) and not versions
            else "withdrawn"
        )
    answers = {}
    for source in ("scope", "dependent"):
        key = (
            source
            if source == "scope"
            else ("station" if answers["scope"] == "single" else "permit")
        )
        revision = notice["versions"][key]
        need(type(revision) is int and revision > 0, "source_revision")
        if key not in versions:
            return "missing"
        if versions[key] != revision:
            return "stale"
        item = receipts.get((key, revision))
        if item is None or canonical(item.get("revision")) != canonical(revision):
            return "no_receipt"
        answers[key] = item["answer"]
    if answers["scope"] == "single":
        tags = (answers["station"],)
        need(tags[0] in c.STATIONS, "station")
    else:
        need(answers["scope"] == "both" and answers["permit"] in ("allow", "deny"), "conditions")
        if (
            "common" not in parts
            or parts["common"]["status"] != "review"
            or parts["common"]["work"]["candidates"] != 3000
        ):
            return "no_conflict_proof"
        tags = c.STATIONS if answers["permit"] == "allow" else ()
    if any(k not in parts or parts[k]["status"] != "proposed" for k in tags):
        return "missing_design"
    expected = dict(
        action="deliver" if tags else "review",
        variants=[dict(station=k, design=parts[k]["design"]) for k in tags],
    )
    return "supported" if canonical(proposal) == canonical(expected) else "wrong_action"
