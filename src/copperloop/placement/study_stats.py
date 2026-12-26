"""Task-stratified summaries. Resample whole matched blocks, never individual arms."""

from statistics import mean, variance

import numpy as np

from .adaptive import MODE
from .memory import LIVE, MIN_SEED_SCORE

DRAWS = 10000
SEED = 58
PAIRS = {"full_vs_empty": (0, 1), "screened_vs_empty": (0, 2), "screened_vs_full": (1, 2)}


def tokens(row):
    return sum(row["usage"][k] for k in ("input_tokens", "output_tokens"))


def rate(num, den):
    return round(100 * num / den, 3) if den else None


def summary(rows):
    keys = sorted({r["case"] for r in rows})
    scores = [r["score"] for r in rows]
    passed = sum(r["passed"] for r in rows)
    variances = [variance(r["score"] for r in rows if r["case"] == k) for k in keys]
    return dict(
        n=len(rows),
        passed=passed,
        pass_pct=rate(passed, len(rows)),
        errors=sum(r["error"] is not None for r in rows),
        mean_score=round(mean(scores), 4),
        within_variance=round(mean(variances), 4),
        tokens=sum(map(tokens, rows)),
        attempts=sum(len(r["attempts"]) for r in rows),
        seconds=round(sum(r["usage"]["elapsed_seconds"] for r in rows), 2),
        history_used=sum(
            any((a["decision"]["candidate_id"] or "").startswith("H") for a in r["attempts"])
            for r in rows
        ),
    )


def contrast(blocks, left, right, indices):
    pairs = [(b[left], b[right]) for group in blocks for b in group]
    n = len(pairs)
    gains = sum(b["passed"] and not a["passed"] for a, b in pairs)
    losses = sum(a["passed"] and not b["passed"] for a, b in pairs)
    wins = sum(a["passed"] for a, b in pairs)
    delta = np.array(
        [
            [
                (int(b["passed"]) - int(a["passed"])) * 100,
                b["score"] - a["score"],
                tokens(b) - tokens(a),
                len(b["attempts"]) - len(a["attempts"]),
            ]
            for a, b in pairs
        ],
        dtype=float,
    )
    # The same sampled indices apply to every outcome and every contrast.
    draws = delta[indices].mean(axis=1)
    bounds = np.percentile(draws, [2.5, 97.5], axis=0)
    metrics = {}
    for i, name in enumerate(("pass_pp", "score", "tokens", "attempts")):
        metrics[name] = dict(
            mean=round(float(delta[:, i].mean()), 4),
            ci95=[round(float(x), 4) for x in bounds[:, i]],
        )
    return dict(
        n=n,
        both_pass=wins - losses,
        both_fail=n - wins - gains,
        gains=gains,
        losses=losses,
        loss_pct=rate(losses, n),
        gain_pct=rate(gains, n),
        loss_given_pass_pct=rate(losses, wins),
        gain_given_fail_pct=rate(gains, n - wins),
        score_drops=int((delta[:, 1] < 0).sum()),
        delta=metrics,
    )


def retrieval(rows):
    decisions = [r["memory"] for r in rows]
    triggered = [m for m in decisions if any(e["miss"] for e in m["events"])]
    recovered = [r for r in rows if any(e["restarted"] for e in r["memory"]["events"])]
    return dict(
        available=sum(m["initial"]["status"] in ("ready", "near") for m in decisions),
        retrieved=sum(m["retrieved"] is not None for m in decisions),
        deferred=sum(bool(m["retrieved"] and m["retrieved"]["after"] > 0) for m in decisions),
        transfers=sum(any(e["transfer"] for e in m["events"]) for m in decisions),
        misses=len(triggered),
        restarts=len(recovered),
        passed_after_restart=sum(r["passed"] for r in recovered),
    )


def group(index, keys, repeats, modes=LIVE):
    blocks = [[[index[k, i, m] for m in modes] for i in range(1, repeats + 1)] for k in keys]
    rng = np.random.default_rng(SEED)
    indices = np.concatenate(
        [j * repeats + rng.integers(0, repeats, size=(DRAWS, repeats)) for j in range(len(keys))],
        axis=1,
    )
    pairs = PAIRS.copy()
    extra = {}
    if MODE in modes:
        pairs.update(adaptive_vs_empty=(0, 3), adaptive_vs_full=(1, 3), adaptive_vs_screened=(2, 3))
        extra["retrieval"] = retrieval([b[3] for g in blocks for b in g])
    return dict(
        **extra,
        tasks=keys,
        modes={m: summary([b[i] for g in blocks for b in g]) for i, m in enumerate(modes)},
        pairs={name: contrast(blocks, a, b, indices) for name, (a, b) in pairs.items()},
    )


def analyze(data):
    from .study_verify import validate

    validate(data)
    keys = data["protocol"]["tasks"]
    index = {(r["case"], r["repeat"], r["mode"]): r for r in data["trials"]}
    kept = {
        k: sum(c["target_score"] >= MIN_SEED_SCORE for c in data["inputs"][k]["history"]["ranked"])
        for k in keys
    }
    subsets = {
        "all": keys,
        "eligible": [k for k in keys if kept[k]],
        "empty": [k for k in keys if not kept[k]],
    }
    extra = {}
    if "split" in data["protocol"]:
        split = data["protocol"]["split"]
        for board in split["boards"]:
            subsets[board] = [k for k in keys if split["briefs"][k]["board"] == board]
        extra["projection"] = {
            k: dict(
                searches=len(v["history"]["audit"]),
                measured=sum("duplicate_of" not in a for a in v["history"]["audit"]),
                feasible=len(v["history"]["ranked"]),
                seconds=data["preparation_seconds"][k],
            )
            for k, v in data["inputs"].items()
        }
    subsets.update({k: [k] for k in keys})
    return dict(
        **extra,
        draws=DRAWS,
        seed=SEED,
        screened=kept,
        groups={
            name: group(index, subset, data["protocol"]["repeats"], data["protocol"]["modes"])
            for name, subset in subsets.items()
            if subset
        },
    )
