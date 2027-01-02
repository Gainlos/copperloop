"""A reviewable revision binds a board to a single external instrument program."""

from dataclasses import dataclass

from ..blind.workorder import canonical, digest, parse
from ..engineering import review
from ..reprobe import archive, participant, study, verification
from ..reprobe import contract as c
from ..revision import core
from ..transferlab import complete, exporter, isolation, originals
from ..transferlab.contract import need
from . import transaction

PREFIX = "project/"
CONFIG = "fixture.json"


def pack(key, order, files, schedule):
    cfg = dict(
        schema="copperloop-probe-program-1",
        order=key,
        project_sha256=review.fingerprint(files),
        **c.fixture(order, schedule),
    )
    return {PREFIX + k: v for k, v in files.items()} | {CONFIG: canonical(cfg)}


def unpack(key, order, delivery):
    transaction._snapshot(delivery)
    files = {k.removeprefix(PREFIX): v for k, v in delivery.items() if k != CONFIG}
    raw = delivery[CONFIG]
    need(len(raw) <= 2048, "fixture_limit")
    info = parse(raw)
    need(type(info) is dict and "schedule" in info, "fixture_program")
    schedule = info["schedule"]
    need(delivery == pack(key, order, files, schedule), "fixture_binding")
    return files, schedule


@dataclass
class Catalog:
    previous: dict
    refs: dict
    plans: dict
    orders: dict
    bounds: dict
    cache: object
    policy: str

    @classmethod
    def read(cls, folder, cache, policy):
        parent = folder.parent
        old = parent / "v64"
        previous = c.archive_data(old)
        summary = parse(archive.retained(old)["summary.json"])
        plans = c.assignments(previous)
        orders = c.orders(plans)
        need(canonical(orders) == canonical(summary["orders"]), "lineage")
        return cls(
            previous,
            originals.references(parent),
            plans,
            orders,
            summary["bounds"]["tasks"],
            cache,
            policy,
        )

    def ticket(self, key):
        need(type(key) is str and key in self.orders, "unknown_order")
        order = self.orders[key]
        job = order["job"]
        base = originals.load(self.refs, job.split("-")[0], self.cache)
        original = complete.compile_files(base, job, self.plans[job])
        need(
            complete.verify(base, job, original)["submitted"]
            == self.previous["submissions"][job + "/participant"],
            "starting_identity",
        )
        return Ticket(self, key, order, base, pack(key, order, original, order["initial"]))


@dataclass
class Ticket:
    source: Catalog
    key: str
    order: dict
    base: object
    before: dict

    def build(self, channels, schedule):
        actual = c.plan(self.order, self.source.plans, channels, schedule)
        files = complete.compile_files(self.base, self.order["job"], actual)
        return pack(self.key, self.order, files, schedule)

    def propose(self, arm="guarded"):
        answer = participant.solve_input(c.request(self.order, arm))
        if answer["status"] != "proposed":
            return answer, None
        return answer, self.build(answer["channels"], answer["schedule"])

    def inspect(self, before, after):
        need(before == self.before, "modified_start")
        files, schedule = unpack(self.key, self.order, after)
        job = self.order["job"]
        complete.verify(self.base, job, files)
        observed = exporter.decode(files[exporter.DESIGN], job)
        channels = [{k: row[k] for k in c.PARTS} for row in observed]
        cost = c.applied(self.order, channels, schedule)
        original, rebuilt, change = study.compile_changes(
            self.source.previous, self.base, job, channels, self.order["active"]
        )
        need(
            files == rebuilt
            and before == pack(self.key, self.order, original, self.order["initial"]),
            "build_scope",
        )
        return dict(cost=list(cost), change=change, channels=channels, schedule=schedule)

    def verify(self, image, before, after, *, sink=None):
        # A full, fresh native pass on each distinct board. Temporal changes
        # with identical project bytes share only the static run, never a load.
        need(isolation.resolve(image) == self.source.previous["image"], "native_image")
        results = {}
        boards = {}
        roster = {}
        key_for = {}
        for side, delivery in (("before", before), ("after", after)):
            info = self.inspect(before, delivery)
            files, schedule = unpack(self.key, self.order, delivery)
            job = self.order["job"]
            channels = info["channels"]
            tag = c.label(job, channels)
            key = c.flight(self.order, channels, schedule)
            key_for[side] = key
            need(boards.setdefault(tag, files) == files, "board_identity")
            group = roster.setdefault(
                tag, dict(job=job, channels=channels, active=self.order["active"], loads={})
            )
            group["loads"][key] = c.fixture(self.order, schedule)
            results[tag] = dict(change=info["change"])
        for tag, group in roster.items():
            results[tag]["measurement"] = study.native(
                self.source.previous["image"], self.base, boards[tag], job, group["loads"]
            )
        if sink is not None:
            sink(results)
        flights = verification.measurements(
            self.source.previous, self.source.refs, self.source.plans, roster, results
        )
        return reduce(
            self.key,
            self.order,
            self.source.bounds[self.key],
            self.source.policy,
            self.source.previous["image"],
            info,
            results,
            key_for,
            flights,
        )


def reduce(key, order, bound, policy, image, info, results, key_for, flights):
    initial, final = (flights[key_for[k]] for k in ("before", "after"))
    cost = info["cost"]
    issues = []
    if initial["status"] not in ("pass", "failed") or (initial["status"] == "pass") != (
        bound["action"] == "keep"
    ):
        issues.append("starting_evidence")
    if final["status"] != "pass":
        issues.append("candidate_" + final["status"])
    if bound["optimal"] is None:
        issues.append("no_solution_in_grid")
    elif cost != bound["optimal"]:
        issues.append("unnecessary_change")
    return dict(
        order=key,
        job=order["job"],
        active=order["active"],
        policy=policy,
        image=image,
        eligible=not issues,
        issues=issues,
        before=initial,
        after=final,
        action=c.action(cost),
        cost=cost,
        minimum=bound["optimal"],
        scope=info["change"]["scope"],
        start=order["initial"],
        proposed=info["schedule"],
        native=digest(canonical(results)),
        boards=len(results),
        fixtures=len(flights),
    )


def prepare(ticket, out, protected, arm):
    core._fresh(out, protected)
    need(".." not in out.parts, "invalid_destination")
    outcome, candidate = ticket.propose(arm)
    out.mkdir(parents=True)
    core._write_snapshot(out / "before", ticket.before)
    if candidate is not None:
        core._write_snapshot(out / "after", candidate)
    summary = dict(
        order=ticket.key,
        arm=arm,
        proposal=outcome,
        before=review.fingerprint(ticket.before),
        after=review.fingerprint(candidate) if candidate else None,
    )
    core._write_record(out / "proposal.json", summary)
    return summary
