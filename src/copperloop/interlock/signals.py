"""Build the analog input subset. No official results or evaluation code enter the guest."""

from ..biaslab import runner


def curves(folder):
    _, doc = runner.load(folder.parent / "v83")
    return {str(i): [p[1:] for p in runner.inspect(doc, i, 5)["samples"]] for i in range(36, 108)}
