"""Local order controls. The client only attaches to serve via a stdio pipe."""

import json
import sqlite3
from pathlib import Path

from . import delivery, ledger, service, transport


def arguments(cmd):
    sub = cmd.add_parser(
        "orders", help="Run a local C7 order desk and connect by MCP stdio"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "report", "drill"):
        command = sub.add_parser(name)
        command.add_argument("db", type=Path, metavar="ARCHIVE")
        if name != "check":
            command.add_argument("--out", type=Path, required=True)
    for action in (
        "init",
        "serve",
        "propose",
        "status",
        "amend",
        "withdraw",
        "inspect",
        "reject",
        "approve",
        "verify",
    ):
        p = sub.add_parser(action)
        p.add_argument("db", type=Path)
        if action == "init":
            for key, values in ledger.VALUES.items():
                p.add_argument("--" + key, choices=values, required=True)
        if action in ("amend", "withdraw", "inspect"):
            p.add_argument("--epoch", type=int, required=True)
        if action == "amend":
            p.add_argument("source", choices=ledger.VALUES)
            p.add_argument("value")
        if action == "inspect":
            p.add_argument("--image", required=True, help="Trusted local sha256 image ID")
            p.add_argument("--ttl", default=900, type=int)
        if action in ("approve", "reject", "verify"):
            p.add_argument("--approval", required=True)
        if action in ("approve", "verify"):
            p.add_argument("--out", type=Path, required=True)


def run(a):
    db = a.db
    if a.action in ("check", "report", "drill"):
        from . import archive

        return archive.command(a)
    if a.action == "init":
        return ledger.create(db, a.scope, a.station, a.permit)
    if a.action == "status":
        return delivery.status(db)
    if a.action == "propose":
        from . import client

        return client.propose(db)
    if a.action == "serve":
        transport.build(service.bind(db)).run(transport="stdio")
        return None
    if a.action == "amend":
        return ledger.amend(db, a.epoch, a.source, a.value)
    if a.action == "withdraw":
        return ledger.amend(db, a.epoch)
    if a.action == "inspect":
        return delivery.inspect(db, a.epoch, a.image, a.ttl)
    if a.action == "reject":
        return delivery.reject(db, a.approval)
    if a.action == "approve":
        return delivery.approve(db, a.approval, a.out)
    return delivery.verify(db, a.approval, a.out)


def main(args):
    try:
        result = run(args)
    except sqlite3.Error:
        raise ValueError("order_storage") from None
    if result is None:
        return 0
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result.get("eligible", True) else 2
