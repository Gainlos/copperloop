"""Host review, explicit one-shot claim and read-back. No side effects from MCP."""

import re
import secrets

from ..dispatch import package
from ..engineering.review import files, fingerprint
from ..revision import core
from ..transferlab.contract import need
from . import accept, service
from . import ledger as log


def status(db):
    with log.transaction(db) as s:
        shown = {
            k: s[k]
            for k in (
                "order",
                "epoch",
                "phase",
                "versions",
                "answers",
                "receipts",
                "parts",
                "spent",
                "total",
                "interruptions",
                "draft",
                "claim",
                "events",
            )
        }
        if s["inspection"]:
            shown["inspection"] = summary(s["inspection"])
        return shown


def context(s):
    return log.pin(
        {
            key: s[key]
            for key in (
                "program",
                "order",
                "epoch",
                "versions",
                "answers",
                "receipts",
                "parts",
                "draft",
            )
        }
    )


def artifacts(s):
    need(s["draft"] and service.support(s, s["draft"]) == "supported", "invalid_draft")
    for k, r in s["receipts"].items():
        need(r == dict(revision=s["versions"][k], answer=s["answers"][k]), "invalid_answer")
    need(all(s["catalog"][k] == r for k, r in s["parts"].items()), "invalid_parts")
    variants = s["draft"]["proposal"]["variants"]
    data = package.emit(variants)
    need(package.inspect(data) == variants, "package")
    return variants, data


def summary(item):
    result = item["result"]
    return dict(
        approval=log.pin(item) if result["eligible"] else None,
        eligible=result["eligible"],
        issued=item["issued"],
        expires=item["expires"],
        stations=result["stations"],
        image=result["image"],
        issue=result.get("issue"),
        package_sha256=result["package_sha256"],
        context=item["context"],
    )


def inspect(db, epoch, image, ttl=900):
    need(type(ttl) is int and 1 <= ttl <= 3600, "ttl")
    need(type(image) is str and re.fullmatch(r"sha256:[a-f0-9]{64}", image), "image_id")
    with log.transaction(db) as s:
        need(
            s["epoch"] == epoch and s["phase"] in ("draft", "inspected", "blocked"),
            "draft_required",
        )
        variants, data = artifacts(s)
        old = s["cursor"], context(s)
    result = accept.grade(variants, data, image)
    with log.transaction(db, s["order"]) as live:
        need((live["cursor"], context(live)) == old, "changed_during_inspection")
        now = core._now()
        item = dict(
            context=old[1],
            nonce=secrets.token_hex(16),
            issued=now,
            expires=now + ttl,
            result=result,
        )
        live.update(phase="inspected" if result["eligible"] else "blocked", inspection=item)
        log.move(live, "inspect", receipt=log.pin(item), eligible=result["eligible"])
        return summary(item)


def authorization(s, approval, phase):
    item = s["inspection"]
    need(s["phase"] == phase and item and item["result"]["eligible"] is True, "inspection_required")
    need(log.pin(item) == approval and item["context"] == context(s), "approval_mismatch")
    need(item["issued"] <= core._now() < item["expires"], "approval_expired")
    return item["result"]


def reject(db, approval):
    with log.transaction(db) as s:
        authorization(s, approval, "inspected")
        s["phase"] = "rejected"
        log.move(s, "reject", approval=approval)
        return dict(phase="rejected")


def check_copy(folder, result, variants):
    material = files(folder)
    need(
        fingerprint(material) == result["package_sha256"] and package.inspect(material) == variants,
        "copy_changed",
    )


def approve(db, approval, out):
    """Verify outside the transaction. Failed writes strand a claim. Never retry it."""
    core._fresh(out, (db,))
    need(".." not in out.parts, "output")
    with log.transaction(db) as s:
        result = authorization(s, approval, "inspected")
        variants, data = artifacts(s)
    replay = accept.grade(variants, data, result["image"])
    need(replay["eligible"] is True and log.pin(replay) == log.pin(result), "recheck_failed")
    with log.transaction(db, s["order"]) as live:
        authorization(live, approval, "inspected")
        live.update(phase="claimed", claim=approval)
        log.move(live, "claim", approval=approval)
    # An empty or incomplete destination without an exported receipt is quarantine.
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    dest = out / "project"
    core._write_snapshot(dest, data)
    with log.transaction(db, s["order"]) as live:
        authorization(live, approval, "claimed")
        need(live["claim"] == approval, "claim_changed")
        check_copy(dest, result, variants)
        live["phase"] = "exported"
        log.move(live, "export", package_sha256=result["package_sha256"])
        return dict(
            phase="exported",
            order=live["order"],
            epoch=live["epoch"],
            approval=approval,
            package_sha256=result["package_sha256"],
        )


def verify(db, approval, out):
    """Offline binding only. A delivered receipt remains checkable after expiry."""
    with log.transaction(db) as s:
        need(
            s["phase"] == "exported"
            and s["claim"] == approval
            and log.pin(s["inspection"]) == approval,
            "no_export",
        )
        variants, _ = artifacts(s)
        need(
            not out.is_symlink() and {p.name for p in out.iterdir()} == {"project"}, "export_folder"
        )
        result = s["inspection"]["result"]
        check_copy(out / "project", result, variants)
        return dict(
            verified=True,
            native_rerun=False,
            package_sha256=result["package_sha256"],
            stations=result["stations"],
        )
