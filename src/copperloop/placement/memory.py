"""Candidate lifecycle for changing the objective on an otherwise identical problem."""

from dataclasses import replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .board import move
from .dataset import LIMIT, TRADE, Plan, TradeGoal
from .fixtures import BRIEFS, HOLDOUT, PEERS
from .grade import measure
from .joint import placement_order
from .search import solve_goal
from .trade import TARGET, dominates, evaluate, scales

PAIRS = {"P10": "P11", "P11": "P10", "P12": "P13", "P13": "P12"}
PARTNERS = PAIRS | PEERS
COLD = ("rule_cold", "agent_cold")
WARM = ("rule_memory", "agent_memory")
SCREENED = "agent_screened"
MIN_SEED_SCORE = TARGET - 5
POLICIES = (COLD[0], WARM[0], COLD[1], WARM[1], SCREENED)
LIVE = POLICIES[2:]


class Seed(BaseModel):
    """The only fields taken from a prior submission. No stored grades or pass flags."""

    model_config = ConfigDict(extra="forbid", strict=True)
    case: str
    mode: str
    attempt: int = Field(ge=1, le=LIMIT)
    plan: Plan


class Decision(BaseModel):
    """A transfer decision is either a new search, a copy, or a named local search."""

    model_config = ConfigDict(extra="forbid")
    method: Literal["global", "reuse", "refine"]
    candidate_id: str | None = Field(default=None, pattern=r"^(H[0-9]{2}|T0[1-3])$")
    goal: TradeGoal | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.method == "global") != (self.candidate_id is None):
            raise ValueError("Specify a candidate for reuse or refinement only")
        if self.method == "reuse":
            if self.goal is not None:
                raise ValueError("Reuse takes no solver parameters")
        elif self.goal is None or self.goal.scope != self.method:
            raise ValueError("Specify a matching global or refine goal")
        return self


def identity(plan):
    return tuple(sorted((p.ref, p.x, p.y, p.angle) for p in plan.placements))


def source_task(target):
    source = BRIEFS[PARTNERS[target.id]]
    if (
        replace(
            source, id=target.id, title=target.title, prompt=target.prompt, profile=target.profile
        )
        != target
    ):
        raise ValueError("Cross-objective transfer requires identical hard constraints")
    return source


def validate_seeds(target, items, allowed):
    source = source_task(target)
    if not isinstance(items, list) or len(items) > LIMIT * len(allowed):
        raise ValueError("Invalid history size")
    seen = {}
    seeds = []
    for item in items:
        seed = Seed.model_validate(item)
        if seed.case != source.id or seed.mode not in allowed:
            raise ValueError("Only independent attempts from the paired objective are eligible")
        if seed.attempt != seen.get(seed.mode, 0) + 1:
            raise ValueError("History attempts must be consecutive and unique per policy")
        seed.plan.check(source)
        seen[seed.mode] = seed.attempt
        seeds.append(seed)
    return seeds


def build_memory(problem, folder, seeds):
    """Freeze the other brief's placements before the target planners run."""
    source = source_task(problem.task)
    base = move(problem.base, source, source.initial())
    audit = []
    seen = {}
    for i, seed in enumerate(seeds, 1):
        cid = f"H{i:02}"
        entry = {"id": cid, "seed": seed.model_dump(mode="json")}
        audit.append(entry)
        signature = identity(seed.plan)
        if signature in seen:
            entry["duplicate_of"] = seen[signature]
            continue
        seen[signature] = cid
        record = measure(base, source, seed.plan, folder / cid, problem.opens, problem.project)
        entry.update(checks=record["checks"], metrics=record["trade"]["raw"])
    return audit


class Portfolio:
    """One private set of measured candidates per policy and target."""

    def __init__(self, task, audit=(), *, minimum=0):
        self.task = task
        self.plans = {}
        self.entries = {}
        self.used = set()
        for entry in audit:
            if "duplicate_of" in entry or not all(entry["checks"].values()):
                continue
            seed = Seed.model_validate(entry["seed"])
            if task.id in HOLDOUT:
                if seed.case not in TRADE or TRADE[seed.case].profile == task.profile:
                    raise ValueError("Expected opposite-objective development history")
            elif seed.case != PAIRS[task.id]:
                raise ValueError("Unexpected history source")
            cid = entry["id"]
            self._add(cid, seed.plan, entry["metrics"], seed.case, seed.mode, seed.attempt)
            if self.entries[cid]["target_score"] < minimum:
                del self.plans[cid]
                del self.entries[cid]

    @classmethod
    def for_policy(cls, task, audit, mode):
        if mode in COLD:
            return cls(task)
        if mode in WARM:
            return cls(task, audit)
        if mode == SCREENED:
            return cls(task, audit, minimum=MIN_SEED_SCORE)
        raise ValueError("Unknown transfer policy")

    def _add(self, cid, plan, raw, source, mode, attempt):
        score = evaluate({"raw": raw}, self.task.profile, True, scales(self.task))["scores"]
        self.plans[cid] = plan
        self.entries[cid] = dict(
            id=cid,
            source=source,
            mode=mode,
            attempt=attempt,
            raw=raw,
            source_score=score[BRIEFS[source].profile],
            target_score=score[self.task.profile],
        )

    def ranked(self):
        candidates = []
        for cid, item in self.entries.items():
            frontier = not any(dominates(c["raw"], item["raw"]) for c in self.entries.values())
            candidates.append(
                dict(**item, frontier=frontier, submitted=identity(self.plans[cid]) in self.used)
            )
        return sorted(
            candidates, key=lambda item: (-item["target_score"], not item["frontier"], item["id"])
        )

    def submit(self, problem, folder, choice, history):
        if len(history) >= LIMIT or any(a["passed"] for a in history):
            raise ValueError("Placement budget exhausted")
        if choice.candidate_id and choice.candidate_id not in self.plans:
            raise ValueError("Unknown or infeasible candidate")
        anchor = self.plans.get(choice.candidate_id)
        if choice.method == "reuse":
            plan = anchor
        else:
            choice.goal.check(problem.view["moving"])
            prior = list(history)
            if anchor:
                prior.append({"plan": anchor.model_dump(mode="json")})
            plan = solve_goal(problem.view, choice.goal, prior)
        signature = identity(plan)
        if signature in self.used:
            raise ValueError("Candidate already submitted")
        record = problem.submit(folder, plan)
        self.used.add(signature)
        record["decision"] = choice.model_dump(mode="json")
        if choice.goal:
            record["goal"] = choice.goal.model_dump(mode="json")
            record["order"] = placement_order(problem.view, "search", choice.goal)
        if record["trade"]["feasible"]:
            record["candidate_id"] = self.record(plan, record["trade"]["raw"], len(history) + 1)
        return record

    def record(self, plan, raw, attempt):
        """Keep the original ID if a search independently finds a prior pose."""
        signature = identity(plan)
        cid = next((k for k, p in self.plans.items() if identity(p) == signature), None)
        if not cid:
            cid = f"T{attempt:02}"
            self._add(cid, plan, raw, self.task.id, "current", attempt)
        return cid


def paired_outcomes(data):
    """Separate selection from availability. Only compare completed, matched trials."""
    outcomes = {}
    index = {(row["case"], row["mode"]): row for row in data["cases"] if not row["error"]}
    for key, item in data["inputs"].items():
        if "history" not in item:
            continue
        history = item["history"]
        ranked = history["ranked"]
        audit = history["audit"]
        pairs = {}
        for cold, warm in [*zip(COLD, WARM, strict=True), (COLD[1], SCREENED)]:
            left, right = index.get((key, cold)), index.get((key, warm))
            if not left or not right:
                continue
            decision = right["attempts"][right["selected"] - 1]["decision"]
            pairs["screened" if warm == SCREENED else cold.split("_")[0]] = dict(
                cold_score=left["score"],
                memory_score=right["score"],
                score_change=round(right["score"] - left["score"], 3),
                pass_change=int(right["passed"]) - int(left["passed"]),
                attempts_saved=len(left["attempts"]) - len(right["attempts"]),
                selected_method=decision["method"],
                base=decision["candidate_id"],
            )
        outcomes[key] = dict(
            source=history["source"],
            prior_attempts=len(audit),
            duplicates=sum("duplicate_of" in e for e in audit),
            eligible=len(ranked),
            screened=sum(e["target_score"] >= MIN_SEED_SCORE for e in ranked),
            best_prior=ranked[0]["id"] if ranked else None,
            best_rescored=ranked[0]["target_score"] if ranked else None,
            pairs=pairs,
        )
    return outcomes
