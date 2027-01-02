"""Synthesized circuits only, using the accepted frozen control builder."""

import pytest
from test_secondread_judge import PATHS, example

from copperloop.concordance import grounded

JOB = "CTL01-pull"
DEFINITION = (
    '(symbol "Demo:GND" (power global) (property "Reference" "#PWR")'
    '(property "Value" "GND") (property "Footprint" "")'
    '(symbol "GND_1_1" (pin power_in line (at 0 0 270) (length 0)'
    '(name "GND") (number "1"))))'
)
INSTANCE = (
    '(symbol (lib_id "Demo:GND") (at 10 12 0) (unit 1)'
    '(property "Reference" "#PWR0101") (property "Value" "GND")'
    '(pin "1" (uuid "00000000-0000-4000-8100-000000000001"))'
    '(instances (project "p" (path "/p" (reference "#PWR0101") (unit 1)))))'
)
LABEL = '(label "GND" (at 10 12))'


def model(definition=DEFINITION, instance=INSTANCE):
    before, after = example()
    sch = after["test.sch"].decode()
    sch = sch.replace("(lib_symbols ", "(lib_symbols " + definition)
    sch = sch.replace(LABEL, instance)
    after["test.sch"] = sch.encode()
    return before, after


def run(a, b):
    return grounded.judge(a, b, PATHS, JOB)


@pytest.mark.parametrize("job", list(grounded.base.WORK))
def test_unchanged_cases(job):
    values = (220, 1000) if job.endswith("cc") else (270, 560)
    a, b = example(job, *values)
    old = grounded.base.judge(a, b, PATHS, job)
    new = grounded.judge(a, b, PATHS, job)
    assert old["passed"] is new["passed"] is True
    assert old["checks"] == new["checks"]


@pytest.mark.parametrize("identifier", ["power:GND", "abc:GND", "Grüße:vss_symbol", "user:Return"])
def test_unrelated_library_names_and_immutability(identifier):
    samples = (s.replace("Demo:GND", identifier) for s in (DEFINITION, INSTANCE))
    a, b = model(*samples)
    original = a.copy(), b.copy()
    actual = run(a, b)
    assert actual["passed"] is True and not actual["issues"], actual
    assert (a, b) == original


@pytest.mark.parametrize(
    "lib,instance,reason",
    [
        ("", INSTANCE, "ground_missing_definition"),
        (DEFINITION.replace("global", "local"), INSTANCE, "ground_scope"),
        (DEFINITION.replace("(power global)", ""), INSTANCE, "ground_scope"),
        (
            DEFINITION.replace('"Value" "GND"', '"Value" "VCC"'),
            INSTANCE,
            "ground_value",
        ),
        (DEFINITION, INSTANCE.replace('"Value" "GND"', '"Value" "5V"'), "ground_value"),
        (DEFINITION, INSTANCE.replace("#PWR0101", "R2"), "ground_reference"),
        (
            DEFINITION,
            INSTANCE.replace('(reference "#PWR0101")', '(reference "#PWR08")'),
            "ground_instance",
        ),
        (DEFINITION, INSTANCE.replace('(pin "1"', '(pin "2"'), "ground_pin_binding"),
        (
            DEFINITION,
            INSTANCE.replace('(pin "1"', '(pin "2")(pin "1"'),
            "ground_pin_binding",
        ),
        (DEFINITION.replace("power_in", "passive"), INSTANCE, "ground_pin_kind"),
        (DEFINITION.replace("power_in", "power_out"), INSTANCE, "ground_pin_kind"),
        (DEFINITION.replace("GND_1_1", "GND_2_1"), INSTANCE, "ground_unit"),
        (
            DEFINITION[:-1] + '(symbol "GND_2_1" (pin power_in line))' + ")",
            INSTANCE,
            "ground_pin_count",
        ),
        (DEFINITION, INSTANCE.replace("10 12 0", "11 12 0"), "ground_dangling"),
        (DEFINITION, INSTANCE + "(no_connect (at 10 12))", "ground_no_connect"),
        (DEFINITION, INSTANCE + '(label "VBUS" (at 10 12))', "ground_conflict"),
        (DEFINITION, INSTANCE.replace("10 12 0", "1 10 0"), "ground_conflict"),
        (DEFINITION, INSTANCE + INSTANCE, "ground_duplicate_reference"),
    ],
)
def test_reject_fake_or_noncontact(lib, instance, reason):
    for prefix in ("power:", "Other:"):
        a, b = model(lib.replace("Demo:", prefix), instance.replace("Demo:", prefix))
        actual = run(a, b)
        assert actual["checks"]["schematic"] is False, actual
        assert actual["issues"] == [reason], actual


def test_other_ground_does_not_rescue_dangling_power():
    loose = INSTANCE.replace("0101", "0102").replace("10 12 0", "91 80 0")
    a, b = model(
        instance=INSTANCE + loose + '(label "GND" (at 91 80))(wire (pts(xy 91 80)(xy 92 81)))'
    )
    assert run(a, b)["issues"] == ["ground_dangling"]


def test_offset_rotation_and_wire_contact():
    lib = DEFINITION.replace("0 0 270", "1 0 270")
    at_origin = run(*model(lib))
    assert at_origin["issues"] == ["ground_dangling"]
    rotated = INSTANCE.replace("10 12 0", "8 13 90") + "(wire (pts(xy 8 12)(xy 10 12)))"
    assert run(*model(lib, rotated))["passed"] is True
    mirrored = INSTANCE.replace("(at 10 12 0)", "(at 11 12 0)(mirror y)")
    assert run(*model(lib, mirrored))["passed"] is True


def test_keep_original_power_definition_and_change_detection():
    a, b = model()
    for files in (a, b):
        text = files["test.sch"].decode()
        if files is a:
            text = text.replace("(lib_symbols ", "(lib_symbols " + DEFINITION)
        old_ground = INSTANCE.replace("0101", "0111").replace("10 12 0", "1 2 0")
        files["test.sch"] = text.replace('(label "GND" (at 1 2))', old_ground).encode()
    assert run(a, b)["passed"] is True
    b["test.sch"] = b["test.sch"].replace(b"(length 0)", b"(length 0.5)")
    assert run(a, b)["issues"] == ["old_symbol_definition"]


def test_unrelated_failures_survive_replacement():
    a, b = model()
    b["test.pro"] = b'{"board":{"clearance":0}}'
    actual = run(a, b)
    assert actual["checks"]["schematic"] is True
    assert actual["issues"] == ["project_rules_changed"]
    assert actual["passed"] is False
    bad, bad2 = example(JOB, 2200, 100)
    bad2["test.sch"] = b["test.sch"].replace(b"270k", b"2200k").replace(b"560k", b"100k")
    verdict = run(bad, bad2)
    assert verdict["passed"] is False
    assert verdict["checks"]["schematic"] is True
    assert any(i.startswith("fixture_") for i in verdict["issues"])


def test_unrecognized_documents_stay_unresolved():
    a, b = model()
    b["test.sch"] = b"invalid"
    assert run(a, b)["passed"] is None
    b.pop("test.sch")
    assert run(a, b)["issues"] == ["missing_delivery"]


@pytest.mark.parametrize("name", ["", '(name "")', '(name "~")', '(name "GND")'])
def test_global_value_determines_net(name):
    lib = DEFINITION.replace('(name "GND")', name).replace("#PWR", "#Supply")
    inst = INSTANCE.replace("#PWR", "#Supply")
    assert run(*model(lib, inst))["passed"] is True


def test_inconsistent_pin_name_remains_unresolved():
    lib = DEFINITION.replace('(name "GND")', '(name "VCC")')
    verdict = run(*model(lib))
    assert verdict["status"] == "unresolved"
    assert verdict["issues"] == ["ground_pin_name_conflict"]


def test_blank_pin_name_without_global_marker_or_value_fails():
    lib = DEFINITION.replace('(name "GND")', "")
    for missing in ('(property "Value" "GND")', "(power global)"):
        assert run(*model(lib.replace(missing, "")))["passed"] is False
    assert run(*model(lib, INSTANCE.replace('(property "Value" "GND")', "")))["passed"] is False


def test_another_power_symbol_cannot_share_the_ground_pin():
    a, b = model()
    library = DEFINITION.replace("Demo:", "power:").replace("GND", "VCC")
    instance = INSTANCE.replace("Demo:", "power:").replace("GND", "VCC").replace("0101", "0102")
    for files in (a, b):
        text = files["test.sch"].decode().replace("(lib_symbols ", "(lib_symbols " + library)
        files["test.sch"] = (text[:-1] + instance + ")").encode()
    assert run(a, b)["issues"] == ["ground_conflict"]


def test_regular_part_value_gnd_cannot_make_a_power_symbol():
    a, b = model()
    for x in (a, b):
        x["test.sch"] = x["test.sch"].replace(
            b'(property "Reference" "U3")',
            b'(property "Reference" "U3")(property "Value" "GND")',
        )
    assert run(a, b)["passed"] is True
    pretend = INSTANCE.replace("#PWR0101", "X99")
    ordinary = DEFINITION.replace("#PWR", "X").replace("(power global)", "")
    assert run(*model(ordinary, pretend))["issues"] == ["unaccounted_symbol"]


def test_old_power_instance_cannot_move_even_if_still_connected():
    a, b = model()
    for files in (a, b):
        text = files["test.sch"].decode()
        if files is a:
            text = text.replace("(lib_symbols ", "(lib_symbols " + DEFINITION)
        x = 1 if files is a else 2
        old_ground = INSTANCE.replace("0101", "0111").replace("10 12 0", f"{x} 2 0")
        wire = "(wire (pts(xy 1 2)(xy 2 2)))"
        files["test.sch"] = text.replace('(label "GND" (at 1 2))', old_ground + wire).encode()
    assert run(a, b)["issues"] == ["old_symbol_changed"]


def test_missing_binding_and_hidden_duplicates_fail():
    a, b = model(instance=INSTANCE.replace('(pin "1"', '(unbound "1"'))
    assert run(a, b)["issues"] == ["ground_pin_binding"]
    duplicate = DEFINITION.replace("(pin power_in", '(pin power_in line (number "1"))(pin power_in')
    assert run(*model(duplicate))["issues"] == ["ground_pin_count"]
    assert run(*model(DEFINITION + DEFINITION))["issues"] == ["duplicate_library_symbol"]
