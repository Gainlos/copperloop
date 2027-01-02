"""Generated JSON fixtures exercise the independent directed-path checker."""

import json
from copy import deepcopy
from itertools import permutations

import pytest

from copperloop.ensemble import proof
from copperloop.ensemble.solver import iter_obstructions as generate

A = ((0, 1), (0, 2), (1, 2), (3, 4), (5, 6))
B = ((0, 1), (0, 2), (3, 4), (5, 6), (7, 8))


@pytest.fixture(scope="module")
def certificates():
    # The production verifier has no import of or call into the generator.
    return {order: json.loads(json.dumps(list(generate(order)))) for order in (A, B)}


def sample(certificates):
    data = certificates[A].copy()
    data[0] = deepcopy(data[0])
    return data


@pytest.mark.parametrize("pairs,size,witnesses", [(A, 79, 26208), (B, 80, 24432)])
def test_exhaustive_counts(certificates, pairs, size, witnesses):
    result = proof.check(pairs, certificates[pairs])
    assert result == dict(
        layouts=5040,
        options=46,
        checked=231840,
        orbit_size=72,
        labeled=16692480,
        actions=size,
        witness_pairs=witnesses,
        reverse_options=117,
        reverse_labeled=42456960,
    )
    assert result["labeled"] + result["reverse_labeled"] == 362880 * (1 + 18 + 36 * 4)


def test_input_orientation_and_witness_order_are_irrelevant(certificates):
    order = [[y, x] for x, y in reversed(A)]
    # Exchange axes, move every row, reverse columns, and reorder certificates.
    order_data = [
        [
            [3 * ((s % 3 + 1) % 3) + 2 - s // 3 for s in slots],
            [p[::-1] for p in reversed(conflicts)],
        ]
        for slots, conflicts in reversed(certificates[A])
    ]
    assert proof.check(order, order_data) == proof.check(A, certificates[A])


def test_layout_orbit_has_exactly_72_members():
    axes = list(permutations(range(3)))
    orbit = set()
    for x in axes:
        for y in axes:
            matrix = tuple(3 * x[k // 3] + y[k % 3] for k in range(9))
            orbit.add(matrix)
            orbit.add(tuple(3 * (s % 3) + s // 3 for s in matrix))
    assert len(orbit) == 72
    assert len({proof._partition(list(s)) for s in orbit}) == 1


def test_readout_uses_direction_and_can_prove_ghost_conflict():
    assert proof._scan((), ()) == "111111111"
    for key in range(9):
        assert proof._scan((key,), (-1,)) == proof._scan((), ())
        assert proof._scan((key,), (1,)) == "1" * key + "0" + "1" * (8 - key)
    a, b = (0, 1, 3), (0, 1, 4)
    assert proof._scan(a, (0, 0, 0)) == proof._scan(b, (0, 0, 0)) == "001001111"
    assert proof._scan(a, (1, 0, 0)) == "001011111"
    assert proof._scan(b, (1, 0, 0)) == "001001111"


@pytest.mark.parametrize("change", ["duplicate", "transpose", "row", "column"])
def test_equivalent_layout_cannot_replace_a_missing_one(certificates, change):
    cert = sample(certificates)
    slots, claims = cert[0]
    transforms = {
        "duplicate": lambda s: s,
        "transpose": lambda s: 3 * (s % 3) + s // 3,
        "row": lambda s: (s + 3) % 9,
        "column": lambda s: 3 * (s // 3) + (s + 1) % 3,
    }
    cert[1] = [[transforms[change](s) for s in slots], claims]
    with pytest.raises(ValueError, match="duplicate_layout"):
        proof.check(A, cert)


def test_removing_one_necessary_witness_leaves_hardware_uncovered(certificates):
    cert = sample(certificates)
    cert[0][1].pop()
    with pytest.raises(ValueError, match="uncovered_hardware"):
        proof.check(A, cert)


def test_extra_false_claim_is_not_hidden_by_a_complete_cover(certificates):
    cert = sample(certificates)
    cert[0][1].append([[0, 1, 3], [0, 1, 2]])
    with pytest.raises(ValueError, match="false_collision"):
        proof.check(A, cert)


def test_claims_cannot_cross_orders(certificates):
    for x, y in ((A, B), (B, A)):
        with pytest.raises(ValueError):
            proof.check(x, certificates[y])


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "empty",
        "duplicate_pair",
        "identical",
        "malformed_pair",
        "layout_duplicate_key",
        "boolean_layout",
        "float_layout",
        "slot_outside",
        "boolean_key",
        "repeated_key",
        "unsorted_key",
        "nonmember",
        "wrong_size",
        "wrong_key_type",
        "extra_record_field",
        "tuple_not_json",
    ],
)
def test_reject_malformed_or_ineligible_claims(certificates, change):
    cert = sample(certificates)
    slots, pairs = cert[0]
    if change == "missing":
        cert.pop()
    elif change == "empty":
        pairs.clear()
    elif change == "duplicate_pair":
        pairs.append(pairs[0][::-1])
    elif change == "identical":
        pairs[0][1] = pairs[0][0]
    elif change == "malformed_pair":
        pairs[0].append([])
    elif change == "layout_duplicate_key":
        slots[1] = slots[0]
    elif change == "boolean_layout":
        slots[0] = False
    elif change == "float_layout":
        slots[1] = 1.0
    elif change == "slot_outside":
        slots[-1] = 9
    elif change == "boolean_key":
        pairs[0][0][0] = False
    elif change == "repeated_key":
        pairs[0][0] = [0, 0, 1]
    elif change == "unsorted_key":
        pairs[0][0].reverse()
    elif change == "nonmember":
        pairs[0][0] = [2, 5, 8]
    elif change == "wrong_size":
        pairs[0][0] = [0, 1]
    elif change == "wrong_key_type":
        pairs[0][0][0] = [0]
    elif change == "extra_record_field":
        cert[0].append("forged")
    elif change == "tuple_not_json":
        cert[0] = tuple(cert[0])
    with pytest.raises(ValueError):
        proof.check(A, cert)


@pytest.mark.parametrize(
    "order",
    [
        None,
        "01 02 12 34 56",
        A[:-1],
        A + (A[0],),
        [(0, 0), *A[1:]],
        [(False, 1), *A[1:]],
        [(0, 9), *A[1:]],
        [(0, 1, 2), *A[1:]],
        [(2, 1), *A[1:]],
        [(0, 8), *A[1:]],
    ],
)
def test_only_supplied_work_orders_supported(certificates, order):
    with pytest.raises(ValueError):
        proof.check(order, certificates[A])
