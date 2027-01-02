"""Saved-file contrasts and single-load substitutions for a shared BOM."""

from ..transferlab.contract import need
from . import assembly, orders


def stock(pull):
    return assembly.emit([orders.TARGET, 100, 100, 330, pull])


def assignments():
    ref = stock(10)
    broken = ref[assembly.PCB]
    lead = b"(segment(start 111.825 106.3)(end 111.825 109.05)"
    need(broken.count(lead) == 1, "missing_lead")
    cut = b"".join(line for line in broken.splitlines(True) if not line.startswith(lead))
    mistag = ref[assembly.BOM].replace(b"R4,10k,", b"R4,100k,")
    need(mistag != ref[assembly.BOM], "part_locator")
    return {
        "factory": (("normal",), assembly.source().snapshot),
        "unchanged": (("normal",), assembly.source().snapshot),
        "open_output": (("normal",), stock(0)),
        "restore": (("normal",), ref),
        "too_weak": (("normal",), stock(100)),
        "too_strong": (("normal",), stock(2.2)),
        "removed_trace": (("normal",), ref | {assembly.PCB: cut}),
        "wrong_board_part": (
            ("normal",),
            ref | {assembly.PCB: broken.replace(b'"100nF"', b'"10nF"')},
        ),
        "wrong_bom": (("normal",), ref | {assembly.BOM: mistag}),
        "left_only": (("left", "eco"), assembly.emit([orders.TARGET, 110, 120, 330, 15])),
        "right_only": (("left", "eco"), assembly.emit([orders.TARGET, 100, 100, 270, 33])),
    }


EXPECTED = {
    "factory": "pass",
    "unchanged": "wrong_part",
    "open_output": "functional_failure",
    "restore": "pass",
    "too_weak": "functional_failure",
    "too_strong": "functional_failure",
    "removed_trace": "physical_failure",
    "wrong_board_part": "physical_failure",
    "wrong_bom": "physical_failure",
    "left_only": "functional_failure",
    "right_only": "functional_failure",
}
