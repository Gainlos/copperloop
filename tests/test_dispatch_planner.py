"""Synthetic examples and exhaustive cross-checks for the finite-population bound."""

import copy
import json
import unittest
from itertools import product
from random import Random

from copperloop.dispatch.planner import plan


def world(answers, decision, required=()):
    return dict(answers=answers, decision=decision, required=list(required))


def counts(result):
    return tuple(result[key] for key in ("correct", "evidenced", "interruptions", "queries"))


def dispatch():
    questions = dict(scope=0, station=0, permit=1)
    worlds = []
    for s, t, p in product(("single", "both"), ("heavy", "light"), ("yes", "no")):
        answers = dict(scope=s, station=t, permit=p)
        if s == "single":
            worlds.append(world(answers, "one-" + t, ["scope", "station"]))
        else:
            worlds.append(world(answers, "two" if p == "yes" else "refer", ["scope", "permit"]))
    return worlds, questions


def enumerate_two_calls(rows, questions, fixed):
    """List all paths and leaf-label assignments directly. No recursive optimizer."""
    labels = sorted({row["decision"] for row in rows})
    paths = [[()] * len(rows)]
    for first in questions:
        values = sorted({row["answers"][first] for row in rows})
        choices = [None] + [q for q in questions if q != first]
        for seconds in product(choices, repeat=len(values)):
            if fixed and len(set(seconds)) != 1:
                continue
            branch = dict(zip(values, seconds, strict=True))
            paths.append(
                [
                    (first, second) if (second := branch[row["answers"][first]]) else (first,)
                    for row in rows
                ]
            )

    possible = set()
    for paths_for_rows in paths:
        histories = [
            tuple((q, row["answers"][q]) for q in path)
            for row, path in zip(rows, paths_for_rows, strict=True)
        ]
        distinct = sorted(set(histories))
        queries = sum(map(len, paths_for_rows))
        cost = sum(questions[q] for path in paths_for_rows for q in path)
        for outputs in product(labels, repeat=len(distinct)):
            assigned = dict(zip(distinct, outputs, strict=True))
            correct = evidenced = 0
            for row, path, history in zip(rows, paths_for_rows, histories, strict=True):
                if assigned[history] == row["decision"]:
                    correct += 1
                    evidenced += int(all(q in path for q in row["required"]))
            possible.add((correct, evidenced, cost, queries))
    return {
        "correct_first": max(possible, key=lambda x: (x[0], x[1], -x[2], -x[3])),
        "evidence_first": max(possible, key=lambda x: (x[1], x[0], -x[2], -x[3])),
    }


class PlannerTests(unittest.TestCase):
    def checked(self, rows, questions, budget, fixed=False):
        original = copy.deepcopy((rows, questions))
        results = plan(rows, questions, budget, fixed=fixed)
        self.assertEqual(original, (rows, questions))
        self.assertEqual(json.loads(json.dumps(results, allow_nan=False)), results)
        self.assertEqual(set(results), {"correct_first", "evidence_first"})
        for result in results.values():
            correct = evidenced = interruptions = queries = 0
            paths = set()
            for row in rows:
                node = result["tree"]
                path = []
                while "question" in node:
                    self.assertEqual(set(node), {"question", "branches"})
                    q = node["question"]
                    self.assertNotIn(q, path)
                    path.append(q)
                    self.assertLessEqual(len(path), budget)
                    node = node["branches"][row["answers"][q]]
                    interruptions += questions[q]
                    queries += 1
                self.assertEqual(set(node), {"decision"})
                if node["decision"] == row["decision"]:
                    correct += 1
                    evidenced += int(set(row["required"]).issubset(path))
                paths.add(tuple(path))
            if fixed:
                self.assertEqual(len(paths), 1)
            self.assertEqual(counts(result), (correct, evidenced, interruptions, queries))
        return results

    def test_dispatch(self):
        rows, questions = dispatch()
        for fixed, budget, expected in (
            (False, 0, (2, 0, 0, 0)),
            (False, 1, (4, 0, 0, 8)),
            (True, 2, (6, 4, 0, 16)),
            (False, 2, (8, 8, 4, 16)),
            (True, 3, (8, 8, 8, 24)),
            (False, 3, (8, 8, 4, 16)),
        ):
            with self.subTest(fixed=fixed, budget=budget):
                result = self.checked(rows, questions, budget, fixed)
                for item in result.values():
                    self.assertEqual(counts(item), expected)
        tree = plan(rows, questions, 2)["correct_first"]["tree"]
        self.assertEqual(tree["question"], "scope")
        self.assertEqual(tree["branches"]["single"]["question"], "station")
        self.assertEqual(tree["branches"]["both"]["question"], "permit")

    def test_constant_answers_and_contradictions(self):
        # No question distinguishes the worlds. Asking one can still certify a minority.
        answers = dict(x="same", y="same")
        rows = [world(answers, "A", ["x", "y"])] * 3 + [world(answers, "B", ["y"])] * 2
        questions = dict(x=0, y=1)
        for fixed in (True, False):
            result = self.checked(rows, questions, 1, fixed)
            self.assertEqual(counts(result["correct_first"]), (3, 0, 0, 0))
            self.assertEqual(result["correct_first"]["tree"], {"decision": "A"})
            self.assertEqual(counts(result["evidence_first"]), (2, 2, 5, 5))
            self.assertEqual(result["evidence_first"]["tree"]["question"], "y")
            result = self.checked(rows, questions, 2, fixed)
            for item in result.values():
                self.assertEqual(counts(item), (3, 3, 5, 10))

    def test_no_questions_and_no_evidence_needed(self):
        rows = [world({}, "second"), world({}, "first")]
        for fixed in (False, True):
            result = self.checked(rows, {}, 0, fixed)
            for item in result.values():
                self.assertEqual(counts(item), (1, 1, 0, 0))
                self.assertEqual(item["tree"], {"decision": "first"})

    def test_nonbinary_and_cost_ordering(self):
        rows = [
            world(dict(u="high", x="0", y="0"), "class-C"),
            world(dict(u="low", x="1", y="0"), "class-A"),
            world(dict(u="mid", x="1", y="1"), "class-B"),
        ]
        questions = dict(u=1, y=0, x=0)
        single = self.checked(rows, questions, 1)["correct_first"]
        self.assertEqual(counts(single), (3, 3, 3, 3))
        self.assertEqual(list(single["tree"]["branches"]), ["high", "low", "mid"])
        adaptive = self.checked(rows, questions, 2)["correct_first"]
        self.assertEqual(counts(adaptive), (3, 3, 0, 5))
        self.assertEqual(adaptive["tree"]["question"], "x")
        fixed = self.checked(rows, questions, 2, True)["correct_first"]
        self.assertEqual(counts(fixed), (3, 3, 0, 6))

    def test_same_observations_different_required_evidence(self):
        rows = [
            world({"a": "one", "b": "two"}, "same", ["a"]),
            world({"a": "one", "b": "two"}, "same", ["b"]),
            world({"a": "one", "b": "two"}, "same", ["b"]),
        ]
        for item in self.checked(rows, {"a": 0, "b": 1}, 1).values():
            self.assertEqual(counts(item), (3, 2, 3, 3))
            self.assertEqual(item["tree"]["question"], "b")

    def test_permutation_and_tie_break(self):
        rows = [world(dict(b=str(i), a=str(i)), str(i)) for i in range(4)]
        for fixed in (False, True):
            first = self.checked(rows, dict(b=0, a=0), 2, fixed)
            second = self.checked(rows[::-1], dict(a=0, b=0), 2, fixed)
            self.assertEqual(json.dumps(first), json.dumps(second))
            self.assertEqual(first["correct_first"]["tree"]["question"], "a")

    def test_enumerated_policy_and_leaf_label_oracle(self):
        rng = Random(190)
        for i in range(12):
            questions = {q: rng.randrange(2) for q in "abc"}
            rows = [
                world(
                    {q: rng.choice("01") for q in questions},
                    rng.choice("ABC"),
                    [q for q in questions if rng.randrange(2)],
                )
                for _ in range(6)
            ]
            for fixed in (False, True):
                with self.subTest(i=i, fixed=fixed):
                    expected = enumerate_two_calls(rows, questions, fixed)
                    result = self.checked(rows, questions, 2, fixed)
                    self.assertEqual({k: counts(v) for k, v in result.items()}, expected)

    def test_maximum_size(self):
        questions = {str(i): i % 2 for i in range(6)}
        rows = [
            world(dict(zip(questions, bits, strict=True)), "".join(bits), list(questions))
            for bits in product("01", repeat=6)
        ]
        for fixed in (False, True):
            for item in self.checked(rows, questions, 6, fixed).values():
                self.assertEqual(counts(item), (64, 64, 192, 384))

    def test_invalid_inputs(self):
        row = world({"q": "a"}, "d", ["q"])
        questions = {"q": 0}
        invalid = [
            ([], questions, 0, False),
            ([row] * 65, questions, 0, False),
            ((row,), questions, 0, False),
            ([row], {str(i): 0 for i in range(7)}, 0, False),
            ([row], None, 0, False),
            ([row], {"q": True}, 0, False),
            ([row], {"q": 2}, 0, False),
            ([row], {"q": 0.0}, 0, False),
            ([row], {"问": 0}, 0, False),
            ([row], questions, True, False),
            ([row], questions, 1.0, False),
            ([row], questions, 2, False),
            ([row], questions, -1, False),
            ([row], questions, 0, 1),
        ]
        for wrong in (
            {},
            None,
            row | dict(extra=1),
            row | dict(answers={}),
            row | dict(answers={"q": "a", "extra": "b"}),
            row | dict(answers={"q": 0}),
            row | dict(answers={"q": "值"}),
            row | dict(decision=False),
            row | dict(decision=""),
            row | dict(required="q"),
            row | dict(required=[[]]),
            row | dict(required=["q", "q"]),
            row | dict(required=["other"]),
        ):
            invalid.append(([wrong], questions, 0, False))
        for i, (rows, qs, budget, fixed) in enumerate(invalid):
            with self.subTest(i=i), self.assertRaises(ValueError):
                plan(rows, qs, budget, fixed=fixed)


if __name__ == "__main__":
    unittest.main()
