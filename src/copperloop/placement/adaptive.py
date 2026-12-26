"""Budgeted, on-demand retrieval and recovery for paired placement tasks."""

from .dataset import LIMIT
from .memory import LIVE, Portfolio, identity
from .trade import TARGET

MODE = "agent_adaptive"
MODES = (*LIVE, MODE)
# A heuristic in score points. It is fixed before the study, not learned from trials.
RECOVERY_POINTS = 3
DROP_PENALTY = 0.2


def offer(ranked, remaining, best):
    """Summarize one opportunity without exposing IDs, poses or solver parameters."""
    if not ranked:
        return dict(status="empty")
    item = ranked[0]
    score = item["target_score"]
    gap = round(max(0, TARGET - score), 3)
    drop = round(max(0, item["source_score"] - score), 3)
    risk = round(gap + DROP_PENALTY * drop, 4)
    allowance = RECOVERY_POINTS * max(0, remaining - 1)
    if score <= best:
        status = "outperformed"
    elif score >= TARGET:
        status = "ready"
    elif remaining > 1 and risk <= allowance:
        status = "near"
    else:
        status = "too_far"
    return dict(status=status, score=score, gap=gap, drop=drop, risk=risk, allowance=allowance)


class AdaptivePool(Portfolio):
    """Keep the full ranked library private. A failed transfer cannot seed another step."""

    def __init__(self, task, audit):
        super().__init__(task)
        self.library = Portfolio(task, audit)
        self.events = []
        self.blocked = set()
        self.best = 0
        self.retrieved = None
        self.restart = False
        self.done = False

    def options(self):
        return [
            item
            for item in self.library.ranked()
            if identity(self.library.plans[item["id"]]) not in self.used
        ]

    def state(self):
        remaining = LIMIT - len(self.events)
        if self.done or not remaining:
            return dict(status="finished")
        if self.restart:
            return dict(status="restart")
        if self.retrieved is not None:
            if self.blocked:
                return dict(status="retired")
            return dict(status="loaded" if self.active() else "expired")
        return offer(self.options(), remaining, self.best)

    def can_retrieve(self):
        return self.state()["status"] in ("near", "ready")

    def retrieve(self):
        before = self.state()
        if not self.can_retrieve():
            raise ValueError("Retrieval unavailable")
        item = self.options()[0]
        cid = item["id"]
        self.plans[cid] = self.library.plans[cid]
        self.entries[cid] = self.library.entries[cid].copy()
        self.retrieved = dict(after=len(self.events), id=cid, offer=before)
        return item

    def active(self):
        if self.retrieved is None:
            return False
        cid = self.retrieved["id"]
        if cid in self.blocked or identity(self.plans[cid]) in self.used:
            return False
        info = offer([self.entries[cid]], LIMIT - len(self.events), self.best)
        return info["status"] in ("ready", "near")

    def check(self, choice):
        if self.done or len(self.events) >= LIMIT:
            raise ValueError("No submissions left")
        if self.restart and choice.method != "global":
            raise ValueError("A failed transfer requires global search")
        cid = choice.candidate_id
        if not cid:
            return
        if cid not in self.plans or cid in self.blocked:
            raise ValueError("Use a visible, active candidate only")
        if choice.method == "reuse" and (
            self.entries[cid]["target_score"] < TARGET or identity(self.plans[cid]) in self.used
        ):
            raise ValueError("Only an untried passing prior can be copied")
        if cid.startswith("H") and not self.active():
            raise ValueError("Start a global search or refine a stronger local candidate")

    def observe(self, choice, score, cid):
        """Called after a measured placement, also during offline evidence checks."""
        base = choice.candidate_id
        transfer = bool(base and base.startswith("H"))
        failed = transfer and score < TARGET
        event = dict(restarted=self.restart, transfer=transfer, miss=failed)
        if failed:
            self.blocked.add(base)
            if cid:
                self.blocked.add(cid)
        self.best = max(self.best, score)
        self.done = score >= TARGET
        self.restart = failed and len(self.events) + 1 < LIMIT
        self.events.append(event)
        event["next"] = self.state()

    def submit(self, problem, folder, choice, history):
        self.check(choice)
        record = super().submit(problem, folder, choice, history)
        self.observe(choice, record["score"], record.get("candidate_id"))
        return record

    def feedback(self):
        candidates = [
            item
            for item in self.ranked()
            if item["id"] not in self.blocked and (not item["id"].startswith("H") or self.active())
        ]
        return dict(
            memory=self.state(),
            candidates=candidates,
            remaining=0 if self.done else LIMIT - len(self.events),
        )

    def evidence(self):
        return dict(
            initial=offer(self.library.ranked(), LIMIT, 0),
            retrieved=self.retrieved,
            events=self.events,
            blocked=sorted(self.blocked),
        )


def pool_for(task, audit, mode):
    return AdaptivePool(task, audit) if mode == MODE else Portfolio.for_policy(task, audit, mode)


def maybe_retrieve(pool, row, index):
    """Restore the recorded query at its original point between submissions."""
    if isinstance(pool, AdaptivePool):
        request = row["memory"]["retrieved"]
        if request is not None and request["after"] == index:
            pool.retrieve()
