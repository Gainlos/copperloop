"""Prefer a checked continuation in a verified region; test on unseen axial probe centres."""

from . import fallback, refine, search

AXES = ((-4, 0), (0, -4), (0, 4), (4, 0))


def locations(view):
    """Use the same nearest-offset construction as the diagonal probes, on new axes."""
    pools = [list(search.options(view, i)) for i in range(2)]
    # A stable global sort gives the lowest-loss partner for each offset.
    ordered = sorted(search.pairs(view, pools), key=lambda p: fallback.rank(view["order"], *p))
    for i, part in enumerate("ab"):
        unique = {}
        for pair in ordered:
            unique.setdefault(pair[i].offset, pair)
        for x, y in AXES:

            def key(d, x=x, y=y, table=unique):
                return (d[0] - x) ** 2 + (d[1] - y) ** 2, fallback.rank(view["order"], *table[d]), d

            chosen = sorted(unique, key=key)[:6]
            yield dict(
                part=part, center=[x, y], choices=[search.suggestion(*unique[d]) for d in chosen]
            )


def checked_revision(view, batch, history, revision):
    """Only override a speculative revision when incumbent AND alternative were clear."""
    anchor, _ = refine.incumbent(history)
    clear = [
        p
        for p, r in zip(batch["sites"], batch["reply"]["placement_problems"], strict=True)
        if not r
    ]

    def vetted(p):
        return dict(a=p["a"], b=p["b"]) in clear

    if not vetted(anchor) or vetted(revision):
        return revision
    suggestion = search.next_hint(view, batch, history)
    if suggestion and vetted(suggestion["proposal"]):
        return suggestion["proposal"]
    return revision
