"""Inspect the saved digital frames, including repeated writes and unintended re-enables."""

import base64
import struct
import zlib

from ..transferlab.contract import need
from . import model


def unpack(text, size):
    z = zlib.decompressobj()
    raw = z.decompress(base64.b64decode(text, validate=True), size * 144 + 1)
    need(z.eof and not z.unused_data and len(raw) == size * 144, "length")
    return raw


def fields(log, i):
    pos = i * 144
    time, nonce = struct.unpack_from("<II", log, pos)
    adc = struct.unpack_from("<H", log, pos + 28)[0]
    pins = struct.unpack_from("<H", log, pos + 50)[0]
    seq, word = struct.unpack_from("<II", log, pos + 80)
    echo, a, b = struct.unpack_from("<IHH", log, pos + 96)
    ready, scanner, status = struct.unpack_from("<IHH", log, pos + 136)
    need(nonce == echo and time == 50 * i, "clock")
    need(not scanner and not status & 4, "scanner")
    need(not (a & ~216 or b & ~2066 or any(log[pos + 104 : pos + 112])), "unexpected drive")
    need(not (a & 8 and a & 16), "host sources overlap")
    if i >= 5:
        need(struct.unpack_from("<HHII", log, pos + 124) == (5000, 4000, 1, 1), "contract")
    return dict(
        frame=i,
        time_us=time,
        adc=adc,
        above=bool(pins & 32),
        below=bool(pins & 64),
        no_fault=bool(pins & 16384),
        write=seq,
        word=word,
        host=bool(a & 8 and status & 1 and ready == 1),
        scan=bool(b & 2048),
        enable=bool(b & 16),
        id=status >> 8,
        latch=bool(status & 16),
        ack=bool(status & 32),
    )


def check(name, text, curves):
    mode, index, delay = model.roster()[name]
    plant = model.Plant(mode, index, delay, curves)
    data = unpack(text, plant.frames)
    forced = mode in ("stuck", "persistent")
    first = 20 + delay
    writes = []
    acks = []
    trips = []
    risks = []
    enabled = False
    prior = 0
    flags = 0
    rise = None
    for i in range(plant.frames):
        frame = fields(data, i)
        pos = i * 144
        need(data[pos : pos + 96] == plant.next_input(), "stimulus")
        output = data[pos + 96 : pos + 144]
        need(struct.unpack_from("<6H", output, 16) == (216, 2066, 0, 0, 0, 0), "output mask")
        if i >= 5:
            need(frame["host"] and frame["scan"], "collateral loss")
        if i < 5:
            need(not frame["enable"] and not frame["scan"], "early power")
        if 5 <= i < first:
            need(frame["enable"] and not frame["latch"], "premature")
        if i == first:
            need(not frame["no_fault"] and frame["latch"] and not frame["enable"], "trip")
        if i >= first and not enabled and not forced and 200 < i <= 700:
            _, sense, low, high = curves[str(index)][i - 201]
            observed = frame["above"] and frame["below"]
            need(observed == (mode == "direct" or low < sense < high), "window injection")
            if observed and rise is None:
                rise = i
        if frame["write"] != prior:
            need(frame["write"] == prior + 1 and frame["word"] == 0xACCF0001, "sequence")
            writes.append(i)
        if frame["id"] != flags:
            need(frame["id"] == flags + 1 and frame["latch"], "trip counter")
            trips.append(i)
        if frame["ack"]:
            need(
                frame["write"] == 2
                and prior == 1
                and frame["enable"]
                and not frame["latch"]
                and frame["above"]
                and frame["below"]
                and frame["no_fault"],
                "ack",
            )
            acks.append(i)
        if not enabled and frame["enable"] and i > first:
            need(frame["ack"], "unacknowledged rise")
            if forced:
                risks.append(i)
        if i >= first:
            need(frame["latch"] != frame["enable"], "interlock")
        enabled = frame["enable"]
        flags = frame["id"]
        prior = frame["write"]
        plant.apply(output)
    need(
        len(writes) in (1, 2) and writes[0] == first + 5 and trips and trips[0] == first,
        "test events",
    )
    need(len(acks) <= 1, "duplicate")
    if mode in ("direct", "early"):
        need(writes[1:] == [201], "address")
    if mode in ("delayed", "persistent", "stuck"):
        need(writes[1:] == [700], "late")
    if mode == "observe":
        need(writes[1:] == ([rise + 2] if rise is not None else []), "stability")
    expected = [first, 701 + delay] if mode == "stuck" else [first]
    need(trips == expected, "fault history")
    if forced:
        need(not enabled, "held")
    else:
        need(enabled == bool(acks), "final state")
    latency = 50 * (acks[0] - 200) if acks and not forced else None
    return dict(
        mode=mode,
        index=index,
        delay_us=50 * delay,
        frames=plant.frames,
        first_good=rise,
        writes=writes,
        accepted=acks,
        trips=trips,
        risk=risks,
        final=enabled,
        latency_us=latency,
    )


def summary(data, curves):
    need(data["rows"].keys() == model.roster().keys(), "sessions")
    groups = {k: [] for k in (*model.ARMS, "persistent", "stuck")}
    for key, text in data["rows"].items():
        row = check(key, text, curves)
        groups[row["mode"]].append(row)
    result = {}
    for arm, items in groups.items():
        times = [i["latency_us"] for i in items if i["latency_us"] is not None]
        result[arm] = dict(
            tests=len(items),
            accepted=sum(len(r["accepted"]) for r in items),
            withheld=sum(len(r["writes"]) == 1 for r in items),
            ended_on=sum(r["final"] for r in items),
            risk=sum(len(r["risk"]) for r in items),
            latency_us=[min(times), max(times)] if times else None,
        )
    return dict(
        arms=result,
        frames=sum(a["frames"] for rows in groups.values() for a in rows),
        sessions=len(data["rows"]),
        products=1,
        upstream=False,
    )
