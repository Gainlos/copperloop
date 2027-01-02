"""Plan changes and request challenge measurements within one shared budget."""

if __package__ == "code":
    from code import ordinal, tests
else:
    from ..blindprobe import participant as ordinal
    from ..stresstest import participant as tests

ARMS = ("nominal", "screen4", "screen8", "slope12", "reuse8")
DEPTH = dict(zip(ARMS, (0, 4, 8, 12, 8), strict=True))
CENTER = (0,) * 9


class Rejected(Exception):
    pass


class Inspected(Exception):
    pass


class Exhausted(Exception):
    pass


def execute(spec, arm, measure, memo=None):
    origin = tuple(spec["fitted"])
    first = tuple(spec["start"])
    limit = spec["measurements"]
    space = list(ordinal.space(spec["counts"], origin, spec["edits"]))
    past = {}
    cache = {}
    witnesses = []

    def read(choice, point):
        key = choice, point
        if key not in cache:
            if len(cache) >= limit:
                raise Exhausted
            cache[key] = measure(choice, point)
        return cache[key]

    def inspect(choice, values):
        seen = set()

        def probe(x):
            if x in seen:
                raise ValueError("duplicate")
            response = read(choice, x)
            seen.add(x)
            if min(response) < 0:
                if x in witnesses:
                    witnesses.remove(x)
                witnesses.insert(0, x)
                raise Rejected
            if len(seen) == DEPTH[arm]:
                raise Inspected
            return response

        try:
            if arm == "slope12":
                tests.plan("adaptive", 9, values, probe)
            elif arm != "nominal":
                prefix = witnesses[:2] if arm == "reuse8" else []
                for p in [*prefix, *tests.pairs(9)]:
                    if p not in seen:
                        probe(p)
        except Rejected:
            return False
        except Inspected:
            return True
        return True

    try:
        choice = first
        while True:
            values = read(choice, CENTER)
            past[choice] = values
            if min(values) >= 0 and inspect(choice, values):
                return {"levels": list(choice)}
            if len(cache) >= limit:
                break
            if choice in space:
                space.remove(choice)
            if origin not in past:
                choice = origin
                continue
            if not space:
                break
            scale = [max(abs(v), 1e-12) for v in past[origin]]
            # Pure prefix memoization within one order. The isolated client
            # recomputes the same decision from observed nominal points.
            key = tuple((k, tuple(v)) for k, v in past.items())
            if memo is not None and key in memo:
                choice = memo[key]
            else:
                choice = ordinal.linear(space, past, origin, scale)
                if memo is not None:
                    memo[key] = choice
    except Exhausted:
        pass
    return {"review": True}


def act(ask, arm):
    def read(choice, point):
        return ask("test", dict(levels=list(choice), point=list(point)))["margins"]

    result = execute(ask("order", {}), arm, read)
    return ask("submit" if "levels" in result else "review", result)
