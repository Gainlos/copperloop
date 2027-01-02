"""Open development orders, constant fixture and RV32I controller interface."""

from ..firmware import cpu

CUTS = (0.145, 0.47, 0.8002)
BASE = (("isolated", 39, 82, 56, 100), 8, 1)
WAITS = (24, 40)
WINDOWS = (32, 40)
READS = (1, 2)
GAP = 8
ERROR = 0.002
MARGIN = 0.1125
ROM = "sampler.hex"
INITIAL = (40, 32, 2)
ORDERS = {
    "S0": (12, 112, INITIAL),
    "S1": (22, 112, INITIAL),
    "S2": (29, 112, (24, 40, 2)),
    "S3": (29, 112, INITIAL),
    "S4": (36, 112, INITIAL),
    "X": (4, 96, (40, 32, 1)),
}


def duration(option):
    wait, window, reads = option
    return wait + window * reads + GAP * (reads - 1)


def timing(hold, option):
    wait, window, reads = option
    return dict(hold_pf=hold, ron_k=1, wait_us=wait, window_us=window, gap_us=GAP, reads=reads)


def read(raw, deadline):
    """Execute the whole controller input domain. A declared setting has no authority."""
    try:
        code = cpu.decode(raw)
        timing_bits = None
        worst = 0
        for adc in range(1024):
            word, steps = cpu.step(code, adc, 0)
            worst = max(worst, steps)
            if word >> 18:
                raise cpu.CodeError("reserved_bits")
            if timing_bits is None:
                timing_bits = word & ~3
            if word & ~3 != timing_bits:
                raise cpu.CodeError("adaptive_clock")
            # Decimal fractions of full scale. Do not share the encoder's rounding rule.
            if word & 3 != sum(10000 * adc >= 1023 * t for t in (1450, 4700, 8002)):
                raise cpu.CodeError("wrong_code")
    except cpu.CodeError as exc:
        return dict(status="invalid_firmware", issue=str(exc))
    setting = [(timing_bits >> 2) & 127, (timing_bits >> 9) & 127, timing_bits >> 16]
    if not all(v in axis for v, axis in zip(setting, (WAITS, WINDOWS, READS), strict=True)):
        return dict(status="invalid_firmware", issue="forbidden_clock")
    elapsed = duration(setting)
    return dict(
        status="pass" if elapsed <= deadline else "deadline",
        tested=1024,
        max_steps=worst,
        timing=setting,
        duration_us=elapsed,
    )


def decision(measurement, simulation):
    if simulation["status"] != "confirmed":
        return "unresolved"
    if measurement["max_error"] > ERROR or measurement["min_margin"] < MARGIN:
        return "acquisition_failure"
    return "pass"
