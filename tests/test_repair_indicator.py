"""Synthetic three-lot development orders, including reordered and quoted CSV."""

from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical, digest, parse
from copperloop.engineering import review
from copperloop.repair import app, contract, plan, repair
from copperloop.replacement.assembly import read

BASE = {"L01": ("BX1", 0), "L02": ("BX2", 270), "L03": ("BX1", 180)}


def inputs(root: Path, monkeypatch, orders, *, stocks=None, budget=1600):
    kit = root / "kit"
    draft = root / "input"
    kit.mkdir()
    draft.mkdir()
    # The lot labels and stock identifiers follow the public CSV grammar. Board
    # geometries, prices, thresholds and electrical data are synthetic.
    device = dict(
        spacing=2000,
        contact_length=500,
        contact_width=500,
        height=1000,
        rating_ua=2000,
        saturation_a=1.5e-19,
        cathode_side=1,
        cents=1,
        stock=400,
    )
    required = dict(
        task="K01",
        land_core_side=900,
        min_coverage_percent=85,
        placement_error=100,
        boards={},
        angles=[0, 90, 180, 270],
        budget_cents=budget,
        catalogue={
            "BX1": device,
            "BX2": device | dict(cents=3, stock=600, height=800, cathode_side=-1),
            "BX3": device | dict(cents=2, stock=0, height=800),
        },
    )
    for name, stock in (stocks or {}).items():
        required["catalogue"][name]["stock"] = stock
    for key, x, y in (("L01", 1, 0), ("L02", 0, 1), ("L03", -1, 0)):
        pcb = f"""(kicad_pcb
        (footprint "R" (property "Reference" "R910")(property "Value" "1k")
          (layer "F.Cu")(at 1 1)
          (pad "1" smd roundrect (net "3V3")) (pad "2" smd roundrect (net "LED")))
        (footprint "D" (property "Reference" "D910")(property "Value" "RED")
          (layer "F.Cu")(at 1 3)
          (pad "1" smd roundrect(net "GND")(at {x} {y})(layers "F.Cu")
            (size 1.4 1.2)(roundrect_rratio .2))
          (pad "2" smd roundrect(net "LED")(at {-x} {-y})(layers "F.Cu")
            (size 1.4 1.2)(roundrect_rratio .2))))""".encode()
        (kit / key).mkdir()
        (kit / key / "mock.kicad_pcb").write_bytes(pcb)
        required["boards"][key] = dict(
            board_sha256=digest(pcb),
            rail="3V3",
            rail_v=3.3,
            quantity=200,
            height_limit=900 if key == "L02" else 1000,
            branch=dict(
                on_min_a=0.0005,
                on_max_a=0.002,
                off_max_a=1e-6,
                off_v=0.3,
                fault_max_a=0.004,
                resistor_max_w=0.02,
                rail_fraction=0.05,
                resistance_fraction=0.01,
                saturation_factors=[0.5, 2],
                temperature_c=27,
                n=2,
                series_ohm=12,
            ),
        )
    (kit / "requirements.json").write_bytes(canonical(required))
    monkeypatch.setitem(review.EXPORTS, "K01", review.fingerprint(review.files(kit)))
    for name, last in (("bom.csv", "quantity"), ("placements.csv", "clockwise_deg")):
        rows = [f"project,reference,sku,{last}"]
        for key in ("L03", "L01", "L02"):
            sku, angle = orders[key]
            val = 200 if name == "bom.csv" else angle
            rows.append(f'"{key}",D910,"{sku}","{val}"')
        (draft / name).write_bytes("\r\n".join(rows).encode())
    return kit, draft


@pytest.mark.parametrize("lot", ["L01", "L02", "L03"])
def test_rotation_only_keeps_every_unrelated_byte(tmp_path, monkeypatch, lot):
    sku, angle = BASE[lot]
    wrong = (angle + 180) % 360
    kit, draft = inputs(tmp_path, monkeypatch, BASE | {lot: (sku, wrong)})
    original = review.files(draft)
    fixed_kit = review.files(kit)
    out = tmp_path / "output"
    result = repair(kit, draft, out)
    assert result == parse((out / "report.json").read_bytes())
    assert result["status"] == "proposed" and result["issues"] == [lot + ".polarity"]
    assert result["changes"] == [dict(path=lot + ".clockwise_deg", before=wrong, after=angle)]
    assert result["cost"]["changed_csv_cells"] == 1
    assert result["candidate_sha256"] == review.fingerprint(review.files(out / "candidate"))
    assert result["draft_sha256"] == review.fingerprint(original)
    assert result["contract_sha256"] == digest(canonical(contract()))
    assert review.files(kit) == fixed_kit and review.files(draft) == original
    saved = review.files(out / "candidate")
    assert saved["bom.csv"] == original["bom.csv"]
    before = f'"{lot}",D910,"{sku}","{wrong}"'.encode()
    after = f'"{lot}",D910,"{sku}","{angle}"'.encode()
    assert saved["placements.csv"] == original["placements.csv"].replace(before, after)
    assert plan(kit, draft) == (result, saved)
    assert str(tmp_path).encode() not in canonical(result)


def test_partial_shortage_limits_shopping_to_implicated_lots(tmp_path, monkeypatch):
    kit, draft = inputs(tmp_path, monkeypatch, BASE, stocks={"BX1": 200, "BX3": 200})
    out = tmp_path / "repair"
    report = repair(kit, draft, out)
    assert report["issues"] == ["stock.BX1"]
    assert report["cost"]["eligible_lots"] == ["L01", "L03"]
    assert report["cost"]["changed_lots"] == 1
    assert report["cost"]["changed_csv_cells"] == 2
    assert report["cost"]["delta_cents"] == 200
    assert report["after"]["status"] == "clean"
    choices, _ = read(out / "candidate")
    assert choices["L02"] == list(BASE["L02"])
    assert sorted(row[0] for row in choices.values()) == ["BX1", "BX2", "BX3"]
    assert [choices[k][1] for k in BASE] == [a for _, a in BASE.values()]


def test_joint_replacement_only_when_all_lots_use_unavailable_sku(tmp_path, monkeypatch):
    orders = {"L01": ("BX3", 0), "L02": ("BX3", 90), "L03": ("BX3", 180)}
    kit, draft = inputs(tmp_path, monkeypatch, orders)
    report, saved = plan(kit, draft)
    assert report["status"] == "proposed" and saved
    assert report["issues"] == ["stock.BX3"]
    assert report["cost"]["changed_lots"] == 3
    assert report["cost"]["changed_fields"] == 4
    assert report["cost"]["changed_csv_cells"] == 7


def test_over_budget_does_not_trigger_unrelated_batch_changes(tmp_path, monkeypatch):
    kit, draft = inputs(tmp_path, monkeypatch, BASE | {"L01": ("BX2", 180)}, budget=1000)
    report, saved = plan(kit, draft)
    assert report["issues"] == ["budget"] and saved
    assert report["cost"]["changed_lots"] == 1
    assert report["cost"]["order_cents"] == 1000
    assert all(row["path"].startswith("L01.") for row in report["changes"])


@pytest.mark.parametrize("budget,expected", [(1000, "unchanged"), (100, "manual")])
def test_no_output_for_clean_or_infeasible_orders(tmp_path, monkeypatch, budget, expected):
    kit, draft = inputs(tmp_path, monkeypatch, BASE, budget=budget)
    out = tmp_path / "repair"
    result = repair(kit, draft, out)
    assert result["status"] == expected and result["candidate_sha256"] is None
    assert result["cost"]["candidate_checks"] == 0 and not (out / "candidate").exists()
    with pytest.raises(ValueError, match="output_exists"):
        repair(kit, draft, out)
    with pytest.raises(ValueError, match="protected_destination"):
        repair(kit, draft, draft / "nested")


def test_recheck_blocks_unconfirmed_candidate(tmp_path, monkeypatch):
    kit, draft = inputs(tmp_path, monkeypatch, BASE | {"L01": ("BX1", 180)})
    invoke = app.review

    def adverse(folder, original, candidate):
        record = invoke(folder, original, candidate)
        if original != candidate:
            record.after.update(status="issues", issues=["additional_check"])
        return record

    monkeypatch.setattr(app, "review", adverse)
    result, saved = plan(kit, draft)
    assert result["status"] == "manual" and result["reason"] == "candidate_recheck_failed"
    assert result["attempt_sha256"] and result["candidate_sha256"] is saved is None


def test_reject_invalid_link_and_order_drift(tmp_path, monkeypatch):
    kit, draft = inputs(tmp_path, monkeypatch, BASE)
    bom = draft / "bom.csv"
    raw = bom.read_bytes()
    bom.write_bytes(raw.replace(b"BX1", b"BX2", 1))
    with pytest.raises(ValueError, match="unlinked_order"):
        plan(kit, draft)
    bom.write_bytes(raw)
    invoke = app.review

    def drifting(folder, original, candidate):
        record = invoke(folder, original, candidate)
        bom.write_bytes(raw + b"\r\n")
        return record

    monkeypatch.setattr(app, "review", drifting)
    with pytest.raises(ValueError, match="inputs_changed"):
        plan(kit, draft)


def test_no_change_to_healthy_lot_even_if_different_order_would_pass(tmp_path, monkeypatch):
    from copperloop.repair import indicator

    kit, draft = inputs(tmp_path, monkeypatch, BASE | {"L01": ("BX1", 180)}, stocks={"BX3": 200})
    generate = indicator.revise

    def broaden(folder, source, before):
        edit = generate(folder, source, before)
        for name, table in edit.candidate.items():
            edit.candidate[name] = table.replace(b'"L03",D910,"BX1"', b'"L03",D910,"BX3"')
        return edit

    monkeypatch.setattr(indicator, "revise", broaden)
    with pytest.raises(ValueError, match="unrelated_lot_changed"):
        plan(kit, draft)
