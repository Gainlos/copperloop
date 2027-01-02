"""Four narrowly scoped tools. Only the host chooses storage and output paths."""


def obj(**items):
    return dict(type="object", additionalProperties=False, properties=items, required=list(items))


def tool(text, **args):
    return dict(description=text, **obj(**args))


def enum(*choices):
    return dict(type="string", enum=list(choices))


def vector(n, **item):
    return dict(type="array", minItems=n, maxItems=n, items=item)


ID = dict(type="string", pattern="^[a-zA-Z0-9_-]{1,32}$")
HEAD = dict(type="string", pattern="^[0-9a-f]{64}$")
POSITION = dict(type="integer", minimum=1, maximum=10)
BASE = dict(request_id=ID, head=HEAD)
SCHEMAS = {
    "monitor_brief": tool(
        "Read the order, component grid, draft, site loads and current revision. Use new IDs for each edit or test."
    ),
    "monitor_measure": tool(
        "Estimate one assembly. Nominal uses midpoint values. Endpoints tests 2048 tolerance combinations. Neither runs CAD or certifies the circuit.",
        **BASE,
        assembly=enum("A", "B"),
        scope=enum("nominal", "endpoints"),
    ),
    "monitor_revise": tool(
        "Replace one whole circuit, all sites and three shared thresholds. All prior tests become stale. One revision only.",
        **BASE,
        shape=enum("shunt", "isolated"),
        resistors_k=vector(3, type="integer", minimum=10, maximum=2200),
        capacitor_pf=dict(type="integer", enum=[100, 150, 220, 330, 470]),
        positions=dict(oneOf=[obj(A=POSITION), obj(A=POSITION, B=POSITION)]),
        thresholds=vector(3, type="number", exclusiveMinimum=0, exclusiveMaximum=1),
    ),
    "monitor_finish": tool(
        "Seal for independent grading after testing every assembly at the current revision, or refer without submitting. No approval or write to a source board.",
        **BASE,
        action=enum("submit", "refer"),
    ),
}
