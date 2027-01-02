"""A deterministic frame source. No model calls, examiner state, or user writes are read."""

import struct

if __package__:
    from ..hub import vectors
else:
    import vectors

ARMS = ("direct", "early", "delayed", "observe")
SHORT = 20
RELEASE = 200
WRITE = 700
END = 721
LAST = 930


def roster():
    jobs = {f"{arm}-{n}": (arm, n, 150) for n in range(36, 72) for arm in ARMS}
    for delay in (100, 150, 200):
        for arm in ("persistent", "stuck"):
            jobs[f"{arm}-{delay}"] = (arm, 36, delay)
    return jobs


class Plant:
    def __init__(self, arm, index, delay, curves):
        self.arm = arm
        self.index = index
        self.delay = delay
        self.held = arm in ("persistent", "stuck")
        self.curves = curves
        self.fault_ticks = 0
        self.locked = False
        self.high_count = 0
        self.sent = False
        self.on = False
        self.n = 0
        self.source = vectors.Script()
        self.source.negotiate(current=4000)
        self.boot = list(self.source.steps)
        self.source.steps.clear()
        self.frames = LAST if self.held else END

    def levels(self):
        t = self.n
        short = t >= SHORT and (self.held or t <= RELEASE)
        if not self.on:
            self.fault_ticks = 0
            self.locked = False
        elif short and not self.locked:
            self.fault_ticks += 1
            self.locked = self.fault_ticks > self.delay
        if self.on and not self.locked:
            # During a hard short the approximate current-limited outlet
            # is below 0.5 V. While enabled no clear write is eligible.
            inside = (True, True) if short else (True, False)
        elif short or t <= RELEASE:
            _, sense, low, high = self.curves[str(self.index + 36)][0]
            inside = (sense > low, sense < high)
        else:
            row = min(t - RELEASE, 500) - 1
            _, sense, low, high = self.curves[str(self.index)][row]
            inside = (sense > low, sense < high)
        if self.arm == "direct" and t > RELEASE and not self.on:
            inside = (True, True)
        if self.arm == "stuck" and t >= WRITE:
            inside = (True, True)
        return inside

    def next_input(self):
        t = self.n
        if t < len(self.boot):
            raw = self.boot[t][0]
            self.source.steps.append(self.boot[t])
            return raw
        above, below = self.levels()
        flags = (
            1 | (1 << 12) | (0 if self.locked else 1 << 14) | (int(above) << 5) | (int(below) << 6)
        )
        self.high_count = self.high_count + 1 if t > RELEASE and above and below else 0
        issue = (
            self.arm in ("direct", "early")
            and t == RELEASE + 1
            or self.arm in ("delayed", "persistent", "stuck")
            and t == WRITE
            or self.arm == "observe"
            and self.high_count >= 3
        )
        if issue:
            self.sent = True
        seq = 2 if self.sent else int(t >= SHORT + self.delay + 5)
        self.source.frame(flags=flags, write=seq, word=0xACCF0001 if seq else 0, sense=0)
        return self.source.steps[-1][0]

    def apply(self, output):
        self.on = bool(struct.unpack_from("<H", output, 6)[0] & 16)
        self.n += 1
