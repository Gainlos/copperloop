"""Query strategies for a single, possibly multi-station, development request.

The guest receives no order code or private state. The host will grade a draft,
never treat a guessed answer as approval to export.
"""

FIXED = {
    "guess": (),
    "sites": ("scope", "station"),
    "permission": ("scope", "permit"),
    "unscoped": ("station", "permit"),
    "complete": ("scope", "station", "permit"),
}


def collect(ask, strategy):
    def get(key):
        return ask(key, {})["answer"]

    if strategy == "adaptive":
        scope = get("scope")
        other = "station" if scope == "single" else "permit"
        return dict(scope=scope) | {other: get(other)}
    return {key: get(key) for key in FIXED[strategy]}


def propose(answers, lookup):
    # Explicit guesses in controls are scored as such. A missing permission
    # never creates a split proposal.
    if answers.get("scope", "single") == "single":
        destinations = [answers.get("station", "left")]
    else:
        common = lookup("common")
        if common["status"] != "review":
            raise ValueError("unexpected_common_result")
        if answers.get("permit", "deny") != "allow":
            return dict(action="review", variants=[])
        destinations = ["left", "eco"]
    variants = []
    for tag in destinations:
        result = lookup(tag)
        if result["status"] != "proposed":
            raise ValueError("no_station_design")
        variants.append(dict(station=tag, design=result["design"]))
    return dict(action="deliver", variants=variants)


def solve(ask):
    brief = ask("brief", {})
    answers = collect(ask, brief["strategy"])
    return propose(answers, lambda k: ask("select_parts", {"target": k}))
