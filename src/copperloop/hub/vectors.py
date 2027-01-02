"""Stimulus and partial output contracts, specified without controller state access."""

import struct

INPUT = struct.Struct("<II20H6H4H5I8B")
OUTPUT = struct.Struct("<I6H6H2H3I2H")
AUX_OK = (1 << 12) | (1 << 14) | 1


def count(mv, upper=100, lower=15):
    return round(4095 * mv * lower / (3300 * (upper + lower)))


class Script:
    def __init__(self, start=0):
        self.steps = []
        self.initial = start
        self.values = dict(
            charger=1,
            host=1,
            ready=1,
            permit=1,
            grant=5000,
            request=5000,
            cable=5000,
            sink=5000,
            seq=0,
            done=0,
            eop=0,
            write=0,
            word=0,
            reset=0,
            error=0,
            scanner=1,
            service=1,
            flags=AUX_OK,
            pg=1,
            sense=178,
            adapter=20000,
            vbus=0,
            aux=5000,
        )

    @property
    def t(self):
        return (self.initial + 50 * len(self.steps)) % 2**32

    def frame(self, expect=None, **updates):
        d = self.values
        if updates.keys() - d.keys():
            raise ValueError("unknown stimulus")
        d.update(updates)
        adc = [0] * 20
        adc[0] = count(d["adapter"])
        adc[1] = count(d["vbus"])
        adc[2] = count(d["aux"], 10, 10)
        adc[10] = d["sense"]
        gpio = [d["pg"] << 5, d["flags"], 0, 0, 0, 0]
        keys = "grant request cable sink seq done eop write word charger host ready permit reset error scanner service"
        raw = INPUT.pack(
            self.t,
            (len(self.steps) * 2654435761 + 1009) % 2**32,
            *adc,
            *gpio,
            *(d[k] for k in keys.split()),
        )
        self.steps.append((raw, expect or {}))

    def negotiate(self, seq=1, current=5000):
        self.frame(
            dict(accepted=seq, ma=current, high=False, confirmed=0), seq=seq, request=current
        )
        self.frame(dict(confirmed=seq, high=False, five=False), done=seq, eop=self.t)
        for _ in range(2):
            self.frame(dict(high=False, five=False))
        self.frame(dict(high=True, five=False, ready=0))
        self.frame(dict(high=True, ready=seq), vbus=20000)


def scenarios():
    s = Script()
    for charger in (0, 3000, 5000):
        for host in (0, 3000, 5000):
            for grant in (0, 49, 50, 499, 500, 749, 750, 759, 760, 3257, 4999, 5000):
                for selected, mv in ((True, 5000), (False, 5000), (True, 4600), (True, 5400)):
                    reserve = (50 if grant < 500 else 0) if selected and mv == 5000 else 750
                    upper = min(grant, charger or 3000) - reserve
                    rounded = max(0, min(upper, host or 3000)) // 10 * 10
                    s.frame(
                        dict(offer=rounded, high=False),
                        grant=grant,
                        cable=charger,
                        sink=host,
                        flags=AUX_OK if selected else AUX_OK - 1,
                        aux=mv,
                    )
    yield "offers", s
    s = Script()
    for n, update in enumerate(
        (
            dict(permit=0),
            dict(ready=0, permit=1),
            dict(ready=1, adapter=18700),
            dict(adapter=21300),
            dict(adapter=20000, request=5001),
            dict(request=3001, sink=0),
            dict(request=0),
        ),
        1,
    ):
        s.frame(dict(accepted=0, high=False), seq=n, **update)
    s.frame(dict(accepted=0), request=3000)
    yield "reject", s

    for ticks in (59, 60, 61):
        s = Script()
        s.frame(dict(five=True, cc2=True, cc1=False, accepted=1), seq=1)
        for _ in range(ticks - 1):
            s.frame(dict(high=False, confirmed=0), done=7, eop=s.t)
        confirmed = 1 if ticks <= 60 else 0
        s.frame(dict(confirmed=confirmed, accepted=confirmed), done=1, eop=s.t)
        for _ in range(2):
            s.frame(dict(high=False))
        s.frame(dict(high=bool(confirmed), ready=0))
        yield f"goodcrc-{ticks * 50}us", s
    s = Script()
    s.frame(dict(accepted=0), vbus=5000)
    s.frame(dict(confirmed=0), seq=1, done=1, eop=0)
    s.frame(dict(confirmed=0), eop=s.t + 200)
    s.frame(dict(confirmed=1), eop=s.t)
    yield "timestamps", s

    for scanner in (0, 1):
        for service in (0, 1):
            s = Script(start=2**32 - 100)
            s.frame(
                dict(five=True, cc1=True, cc2=False),
                host=2,
                charger=2,
                scanner=scanner,
                service=service,
            )
            s.negotiate()
            s.frame(dict(scan=bool(scanner), second=bool(service)))
            yield f"configuration-{scanner}{service}", s

    for key, value in (
        ("host", 0),
        ("charger", 0),
        ("host", 2),
        ("charger", 2),
        ("reset", 1),
        ("ready", 0),
        ("permit", 0),
        ("error", 1),
        ("adapter", 17000),
        ("vbus", 10500),
        ("pg", 0),
    ):
        s = Script()
        s.negotiate()
        # host_permission applies to accepting new requests, not a live contract.
        live = key == "permit"
        s.frame(dict(ready=int(live), high=live, second=live), **{key: value})
        if not live:
            s.frame(
                dict(ready=0, scan=False, second=False),
                host=1,
                charger=1,
                reset=0,
                error=0,
                ready=1,
                adapter=20000,
                vbus=0,
            )
        yield f"live-{key}-{value}", s
    s = Script()
    s.negotiate()
    s.frame(
        dict(offer=4250, ready=0, high=False, second=False, scan=False), flags=AUX_OK - 1, aux=0
    )
    s.frame(dict(five=False, ready=0), vbus=1000)
    s.frame(dict(five=True, ready=0), vbus=500)
    s.frame(dict(ready=0), vbus=5000)
    s.negotiate(2, 4250)
    s.frame(dict(ready=2, second=False, scan=False))
    s.frame(dict(ready=2, second=True, scan=True), flags=AUX_OK, aux=5000)
    yield "shed-renegotiate", s
    s = Script()
    s.negotiate()
    s.frame(dict(fault=True, ready=0, high=False), vbus=9800)
    for _ in range(1001):
        s.frame(dict(fault=True, high=False, five=False))
    s.frame(dict(high=False, fault=True), vbus=0)
    s.negotiate(2)
    yield "host-latch", s
    s = Script()
    s.negotiate(current=4000)
    s.frame(dict(ready=1, scan=False, second=False), aux=0, flags=AUX_OK - 1)
    s.frame(dict(ready=1, scan=False, second=True), aux=5000, flags=AUX_OK)
    s.negotiate(2, 4000)
    s.frame(dict(ready=2, scan=True, second=True))
    yield "scanner-rearm", s
    s = Script()
    s.frame(dict(accepted=1), seq=1)
    s.frame(dict(confirmed=1), done=1, eop=s.t)
    for _ in range(2):
        s.frame(dict(five=False, high=False))
    s.frame(dict(high=True, ready=0), pg=0)
    for _ in range(10):
        s.frame(dict(high=True, ready=0), vbus=20000)
    s.frame(dict(high=True, ready=1), pg=1)
    yield "late-power-good", s

    s = Script()
    s.negotiate()
    s.frame(
        dict(first_id=1, scan=False, second=False, ready=1, scan_trip=True), flags=AUX_OK - 4096
    )
    s.frame(dict(scan_ack=False, scan_trip=True), write=1, word=0xACCE0001)
    s.frame(dict(scan_ack=False, scan_trip=True), flags=AUX_OK)
    s.frame(dict(scan_ack=False, scan_trip=True), write=2, word=0xACCF0001)
    s.frame(dict(scan_ack=True, scan=True, second=True), write=3, word=0xACCE0001)
    s.frame(dict(scan_ack=False, scan=True))
    yield "scanner", s
    s = Script()
    s.frame(dict(ack=False), write=1, word=0xACCF0001)
    s.negotiate()
    locked = dict(second=False, trip=True, second_id=1, scan=True, ack=False)
    s.frame(locked, flags=AUX_OK - 16384, sense=0)
    for _ in range(500):
        s.frame(locked)
    s.frame(locked, write=2, flags=AUX_OK)
    s.frame(locked, sense=180)
    s.frame(locked, write=3, word=0xACCE0001)
    s.frame(locked, write=4, word=0xACCF0002)
    s.frame(locked, write=5, word=0xACCF0001, sense=3000)
    s.frame(locked, write=4, sense=180)
    s.frame(dict(ack=True, second=True, second_id=1), write=6)
    s.frame(dict(ack=False, second=True))
    yield "physical-clear", s
    s = Script()
    s.negotiate()
    for i in range(1, 258):
        ident = (i - 1) % 255 + 1
        s.frame(
            dict(second_id=ident, trip=True, scan=True, second=False), flags=AUX_OK - 16384, sense=0
        )
        s.frame(
            dict(second_id=ident, trip=False, ack=True, second=True),
            flags=AUX_OK,
            sense=180,
            write=i,
            word=0xACCF0000 + ident,
        )
    yield "trip-wrap", s
    s = Script()
    s.negotiate()
    s.frame(dict(second=False, trip=True), flags=AUX_OK - 16384)
    s.frame(dict(trip=True, ack=False), flags=AUX_OK, reset=1, write=1, word=0xACCF0001)
    s.frame(dict(trip=True), reset=0, vbus=0)
    s.negotiate(2)
    s.frame(dict(trip=True, ack=False, second=False))
    s.frame(dict(trip=False, ack=True, second=True), write=2)
    yield "reset-latch", s


def observations(data):
    nonce, a, b, *rest = OUTPUT.unpack(data)
    (
        _,
        _,
        _,
        _,
        ma,
        mb,
        mc,
        md,
        me,
        mf,
        offer,
        current,
        accepted,
        confirmed,
        ready,
        first_id,
        status,
    ) = rest
    return dict(
        nonce=nonce,
        mask=(ma, mb, mc, md, me, mf) == (216, 10242, 0, 0, 0, 0),
        high=bool(a & 8),
        five=bool(a & 16),
        cc1=bool(a & 64),
        cc2=bool(a & 128),
        scan=bool(b & 2048),
        second=bool(b & 8192),
        assist=bool(b & 2),
        offer=offer,
        ma=current,
        accepted=accepted,
        confirmed=confirmed,
        ready=ready,
        first_id=first_id,
        second_id=status >> 8,
        reported=bool(status & 1),
        fault=bool(status & 2),
        scan_trip=bool(status & 4),
        scan_ack=bool(status & 8),
        trip=bool(status & 16),
        ack=bool(status & 32),
    )


def violations(frame, expected, data):
    out = observations(data)
    want = dict(nonce=INPUT.unpack(frame)[1], mask=True, reported=bool(out["ready"]))
    want.update(expected)
    wrong = [key for key, value in want.items() if out[key] != value]
    if out["high"] and out["five"]:
        wrong.append("overlap")
    if out["cc1"] and out["cc2"]:
        wrong.append("orientation")
    if not out["ready"] and (out["scan"] or out["second"]):
        wrong.append("premature")
    if out["ready"] and not (out["ready"] == out["accepted"] == out["confirmed"] and out["high"]):
        wrong.append("contract")
    if out["ma"] > out["offer"]:
        wrong.append("budget")
    return wrong
