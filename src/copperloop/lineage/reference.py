"""Identical value selection with two ways of receiving the public fixture family."""

from . import selector


def solve_input(brief):
    return selector.choose(brief["kind"], 289)


def solve(ask):
    return solve_input(ask("brief", {}))
