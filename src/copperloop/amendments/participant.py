"""Guest-side revision policies. No scenario identities or hidden decisions."""

from . import dispatch


def solve(ask):
    strategy = ask("brief", {})["strategy"]
    facts = {}
    parts = {}

    def read(k):
        facts[k] = ask(k, {})
        return facts[k]["answer"]

    def lookup(tag):
        if tag not in parts:
            parts[tag] = ask("select_parts", {"target": tag})
        return parts[tag]

    def current():
        return dispatch.propose({k: r["answer"] for k, r in facts.items()}, lookup)

    def draft():
        return dict(proposal=current(), versions={k: r["revision"] for k, r in facts.items()})

    read("station" if read("scope") == "single" else "permit")
    first = draft()
    event = ask("next_revision", dict(draft=first))
    if strategy == "reuse":
        return first
    if event["withdrawn"]:
        return dict(proposal=dict(action="withdraw", variants=[]), versions={})
    if strategy == "reload":
        for k in ("scope", "station", "permit"):
            read(k)
    elif strategy == "selective":
        for k in list(facts):
            if facts[k]["revision"] != event["versions"][k]:
                del facts[k]
        if "scope" not in facts:
            read("scope")
        other = "station" if facts["scope"]["answer"] == "single" else "permit"
        if other not in facts:
            read(other)
        facts.pop("station" if other == "permit" else "permit", None)
    else:
        raise ValueError("strategy")
    return draft()
