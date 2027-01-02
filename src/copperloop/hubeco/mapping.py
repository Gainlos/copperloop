"""Run the revised controller on digital comparator inputs. No analog plant here."""

import json
import struct
import sys
from pathlib import Path


def adapt(frame, *, force=None):
    data = bytearray(frame)
    # Input stimuli in the prior controller are 12-bit codes for the divided sense node.
    adc = struct.unpack_from("<H", data, 28)[0]
    voltage = 3.3 * adc / 4095
    low = 1.242 * 10 / (137 + 10)
    high = 1.242 * 2.49 / (10 + 2.49)
    states = (voltage > low, voltage < high) if force is None else force
    b = struct.unpack_from("<H", data, 50)[0] & ~96
    struct.pack_into("<H", data, 50, b | (states[0] << 5) | (states[1] << 6))
    struct.pack_into("<H", data, 28, 0)
    return bytes(data)


def normalized(raw):
    result = bytearray(raw)
    for i in range(0, len(raw), 48):
        for offset in (6, 18):
            word = struct.unpack_from("<H", raw, i + offset)[0]
            if word & ((1 << 13) | 96) or (offset == 18 and not word & 16):
                raise ValueError("invalid pin mask")
            struct.pack_into("<H", result, i + offset, (word & ~16) | ((word & 16) << 9))
    return bytes(result)


def run():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import exercise
    import vectors

    code, entry = exercise.compile_arm()
    result = {}
    tests = dict(vectors.scenarios())
    for name, script in tests.items():
        raw = exercise.emulate(code, entry, [(adapt(frame), want) for frame, want in script.steps])
        result[name] = dict(physical=exercise.sha(raw), normalized=exercise.sha(normalized(raw)))
    challenge = tests["physical-clear"].steps
    # On the last eligible write, independently disallow either comparator.
    masks = {}
    for above in range(2):
        for below in range(2):
            stream = [
                (adapt(raw, force=(above, below) if want.get("ack") else None), want)
                for raw, want in challenge
            ]
            output = normalized(exercise.emulate(code, entry, stream))
            decision = vectors.observations(output[-96:-48])
            masks[f"{above}{below}"] = [decision[k] for k in ("ack", "second", "trip")]
    return dict(text=exercise.sha(code), size=len(code), switches=masks, results=result)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
