"""Fail-closed, paired AC audit. Nothing here changes a frozen grade."""

from decimal import Decimal as D

from ..blind import ac, grade, kit
from ..budget_study import diagnostic
from ..design.contract import decode
from ..functional import spice
from . import rc

ABSTAIN = {
    "other_runtime",
    "unsupported_evidence",
    "dc_path",
    "no_known_singularity",
    "probe_identity",
    "probe_inventory",
    "independent_disagreement",
    "near_threshold",
    "deck_or_topology",
    "unstable_original",
    "shunt_crossing",
    "frozen_disagreement",
    "ngspice_diagnostic",
    "ngspice_invalid_measurement",
    "ngspice_incomplete",
    "ngspice_timeout",
    "ngspice_exit",
}

GUARD = D("1e-10")
ABS = D("1e-9")
REL = D("1e-8")
PRESERVE = {"physical_failure", "procurement_failure", "invalid_artifact"}
SCORED = {"pass", "electrical_failure"}


def decision(status, reason, points=0, outside=None):
    return dict(shadow=status, reason=reason, points=points, outside=outside)


def unmodified(log, queries, task, nets, bom, singular):
    """Only remove known DC diagnostics for a verified floating node in this deck."""
    if singular:
        if diagnostic.floating(nets) != ["B"]:
            raise ValueError("dc_path")
        n = 1 + 2 ** len(bom)
        allowed = {
            f"Warning: singular matrix:  check node b_{i}_{j}"
            for i in range(len(task["cases"]))
            for j in range(n)
        }
        warnings = {
            "Warning: Dynamic gmin stepping failed",
            "Warning: True gmin stepping failed",
            "Warning: source stepping failed",
        }
        lines = log.splitlines()
        if not any(line.strip() in allowed for line in lines):
            raise ValueError("no_known_singularity")
        remove = allowed | warnings
        log = "\n".join(line for line in lines if line.strip() not in remove)
    return spice.observations(log, queries)


def compare(graph, queries, measurements):
    if not graph or len(queries) != len(graph) or measurements.keys() != queries.keys():
        raise ValueError("probe_inventory")
    seen = set()
    failed = set()
    for name, (i, corner, signal, lo, hi, _) in queries.items():
        axis = (i, corner, signal)
        v, low, high = graph[axis]
        if axis in seen or (low, high) != (D(str(lo)), D(str(hi))):
            raise ValueError("probe_identity")
        seen.add(axis)
        observed = D(str(measurements[name]))
        if (
            not v.is_finite()
            or not observed.is_finite()
            or min(v, observed) < 0
            or abs(observed - v) > max(ABS, REL * max(observed, v))
            or (low <= observed <= high) != (low <= v <= high)
        ):
            raise ValueError("independent_disagreement")
        # Magnitudes are intrinsically nonnegative. A zero floor is tautological.
        if any(abs(z - edge) <= GUARD for edge in (low, high) if edge for z in (observed, v)):
            raise ValueError("near_threshold")
        if not low <= v <= high:
            failed.add(name)
    return failed


def assess(task, nets, bom, text, log, status):
    """Use the exact original AC log. Shunt probes only have veto power."""
    try:
        deck, queries = ac.deck(task, nets, bom)
        if text != deck.encode("ascii") or not grade.connected(nets):
            raise ValueError("deck_or_topology")
        graph = rc.sweep(task, nets, bom)
        singular = status == "runtime_error"
        measured = unmodified(log, queries, task, nets, bom, singular)
        failed = compare(graph, queries, measured)
        verdict = "electrical_failure" if failed else "pass"
        if singular:
            # Repeat both unmodified and shunted decks. Match per-probe identities,
            # never just the number of violations.
            repeated = unmodified(diagnostic.simulate(deck), queries, task, nets, bom, True)
            if compare(graph, queries, repeated) != failed:
                raise ValueError("unstable_original")
            for ohms in diagnostic.SHUNTS:
                control = diagnostic.stabilized(deck, ["B"], ohms)
                observed = spice.observations(diagnostic.simulate(control), queries)
                rejected = set()
                for key, (_, _, _, low, high, _) in queries.items():
                    if not low <= observed[key] <= high:
                        rejected.add(key)
                if rejected != failed:
                    raise ValueError("shunt_crossing")
        elif verdict != status:
            raise ValueError("frozen_disagreement")
        reason = "floating_confirmed" if singular else "independent_agreement"
        return decision(verdict, reason, len(graph), len(failed))
    except (ValueError, KeyError, TypeError, ArithmeticError, OSError, RuntimeError) as exc:
        # Never export simulator text, private fields or exception repr.
        code = str(exc)
        return decision("unresolved", code if code in ABSTAIN else "unsupported_evidence")


def evaluate(task, record, folder):
    if record["artifacts"] != grade.hashes(folder):
        raise ValueError("changed_native_files")
    status = record["status"]
    if status in PRESERVE:
        return decision(status, "frozen_gate")
    if status not in SCORED and not (
        status == "runtime_error" and record.get("reason") == "ngspice_diagnostic"
    ):
        return decision("unresolved", "other_runtime")
    data = decode((folder / "design.json").read_bytes(), stock=kit.VALUES)
    _, gates, nets, bom = grade.inspect(data, folder)
    original = {k: v for k, v in record["gates"].items() if k != "behavior"}
    if gates != original or not all(gates.values()):
        raise ValueError("changed_native_gates")
    return assess(
        task, nets, bom, (folder / "ac.cir").read_bytes(), (folder / "ac.log").read_text(), status
    )
