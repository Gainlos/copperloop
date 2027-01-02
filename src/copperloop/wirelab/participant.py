"""Standalone deterministic MCP client. It never imports the evaluation package."""

from . import search


def evidence(job, readings):
    rows = readings["measurements"]
    limits = [v["copper_na"] for v in job["loads"]]
    fits = all(
        all(abs(value) <= limit for value, limit in zip(r["bias_na"], limits, strict=True))
        for r in rows
    )
    proof = {}
    score = {}
    for side in job["legs"]:
        label = side + "_na"
        worst = max(rows, key=lambda r: r[label])
        proof[side] = worst["index"]
        score[side] = worst[label]
    leg_limit = limits[readings["load_order_ma"].index(readings["leg_load_ma"])]
    return fits, score, proof if min(score.values()) > leg_limit else None


def act(ask, arm):
    job = ask("brief", {})

    def send(ticket):
        return ask("deliver", dict(ticket=ticket))

    keep = job["original"]
    if arm == "keep":
        return send(keep)
    layout = ask("copper", {})
    if arm == "fixed":
        active = job["legs"]["plus"]
        direct = layout["pads"][active["shunt"]]["at"]
        if any(t["branch"] == "plus" and t["b"] == direct for t in layout["tracks"]):
            return send(keep)
        side = "plus"
    else:
        fits, scores, proof = evidence(job, ask("measure", {}))
        if fits:
            return send(keep)
        if proof:
            return ask("escalate", proof)
        side = max(scores, key=scores.get)
    options = [(90, 1000), (280, 1500), (460, 2000), (50, 1250)]
    last = keep
    seen = []
    for padding, step in options[: job["attempt_limit"] if arm == "feedback" else 1]:
        path = search.route(job, layout, side, padding=padding, step=step)
        if not path or path in seen:
            continue
        seen.append(path)
        reply = ask("propose", dict(side=side, path=path))
        if reply["status"] == "measured":
            last = reply["ticket"]
            if arm != "feedback" or evidence(job, reply)[0]:
                return send(last)
    return send(last)
