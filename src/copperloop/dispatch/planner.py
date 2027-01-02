"""Exact upper bounds for a small, finite, equally weighted information problem."""

from collections import Counter, defaultdict
from functools import cache
from itertools import combinations


def _label(value):
    return type(value) is str and bool(value) and value.isascii()


def _validate(worlds, questions, budget, fixed):
    if type(questions) is not dict or len(questions) > 6:
        raise ValueError("expected a dictionary of at most six questions")
    for name, cost in questions.items():
        if not _label(name) or type(cost) is not int or cost not in (0, 1):
            raise ValueError("each question needs an ASCII name and an integer 0 or 1")
    if type(budget) is not int or not 0 <= budget <= len(questions):
        raise ValueError("budget must be an integer between zero and the question count")
    if type(fixed) is not bool:
        raise ValueError("fixed must be a boolean")
    if type(worlds) is not list or not 1 <= len(worlds) <= 64:
        raise ValueError("expected a list of one to 64 worlds")
    for row in worlds:
        if type(row) is not dict or set(row) != {"decision", "answers", "required"}:
            raise ValueError("invalid world fields")
        answers = row["answers"]
        if type(answers) is not dict or answers.keys() != questions.keys():
            raise ValueError("provide exactly one answer per question")
        if not _label(row["decision"]) or not all(
            _label(k) and _label(v) for k, v in answers.items()
        ):
            raise ValueError("answers and decisions must be nonempty ASCII strings")
        required = row["required"]
        if (
            type(required) is not list
            or any(not _label(q) or q not in questions for q in required)
            or len(set(required)) != len(required)
        ):
            raise ValueError("required must list distinct known questions")


def plan(worlds, questions, budget, *, fixed=False):
    """Return correct_first and evidence_first optima for the given finite population.

    The per-world budget limits the path length. Each world contributes once to
    the totals, even when multiple world records are identical.
    """
    _validate(worlds, questions, budget, fixed)
    names = sorted(questions)
    population = tuple(range(len(worlds)))
    required = [frozenset(row["required"]) for row in worlds]

    @cache
    def partition(members, question):
        groups = defaultdict(list)
        for i in members:
            groups[worlds[i]["answers"][question]].append(i)
        return tuple((value, tuple(groups[value])) for value in sorted(groups))

    def ask(question, members, child, state):
        outcomes = {value: child(group, state) for value, group in partition(members, question)}
        count = len(members)
        return dict(
            correct=sum(x["correct"] for x in outcomes.values()),
            evidenced=sum(x["evidenced"] for x in outcomes.values()),
            interruptions=questions[question] * count
            + sum(x["interruptions"] for x in outcomes.values()),
            queries=count + sum(x["queries"] for x in outcomes.values()),
            tree=dict(
                question=question,
                branches={value: outcome["tree"] for value, outcome in outcomes.items()},
            ),
        )

    def optimize(primary, secondary):
        def rank(result):
            return (
                result[primary],
                result[secondary],
                -result["interruptions"],
                -result["queries"],
            )

        def stop(members, asked):
            correct = Counter(worlds[i]["decision"] for i in members)
            evidenced = Counter(worlds[i]["decision"] for i in members if required[i] <= asked)
            return max(
                (
                    dict(
                        correct=correct[label],
                        evidenced=evidenced[label],
                        interruptions=0,
                        queries=0,
                        tree=dict(decision=label),
                    )
                    for label in sorted(correct)
                ),
                key=rank,
            )

        @cache
        def adaptive(members, asked):
            best = stop(members, asked)
            if len(asked) < budget:
                for question in names:
                    if question in asked:
                        continue
                    # Even a question with one possible answer may supply proof.
                    candidate = ask(question, members, adaptive, asked | {question})
                    if rank(candidate) > rank(best):
                        best = candidate
            return best

        def fixed_tree(selected):
            asked = frozenset(selected)

            def visit(members, index):
                if index == len(selected):
                    return stop(members, asked)
                return ask(selected[index], members, visit, index + 1)

            return visit(population, 0)

        if fixed:
            result = max(
                (
                    fixed_tree(selected)
                    for size in range(budget + 1)
                    for selected in combinations(names, size)
                ),
                key=rank,
            )
        else:
            result = adaptive(population, frozenset())
            adaptive.cache_clear()
        return result

    result = dict(
        correct_first=optimize("correct", "evidenced"),
        evidence_first=optimize("evidenced", "correct"),
    )
    partition.cache_clear()
    return result
