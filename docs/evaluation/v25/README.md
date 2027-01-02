# K01 · Replace an unavailable component on three existing boards

[Work order](../../../src/copperloop/replacement/instruction.md) · [Study plan](PLAN.md) · [Pre-run expectations](PRIOR.md) · [Measured cases](controls/summary.json) · [Harbor pair](harbor-check.json) · [Public experiment](PARTICIPANT.md) · [Participant evidence](participants.json)

A production planner has to deliver three lots of 200 units on the [L01–L03 assemblies](../v19/README.md). The generic red indicator D910 is no longer available. A substitute may reverse the cathode position, sit too high, overload the part, miss its lands or exceed the common budget. Submit a linked BOM and placement file identifying each replacement and its rotation. The existing circuit and all copper stay fixed.

| Decision rule | Total cents | Result |
|---|---:|---|
| Keep existing part | 3,000 | 600 unavailable |
| Buy cheapest available part per lot | 1,200 | Contacts miss the coverage limit |
| Satisfy each board separately | 2,400 | 600 units of BX1 requested, 200 available |
| Reserve stock in project order | 3,200 | 200 over budget |
| Choose the three orders together | 3,000 | Pass |

The last two strategies were also run as [independent programs](../../../participants/supply.py) using only public files. They parsed the actual PCB terminals, solved the nonlinear branch independently, produced the CSVs and submitted once in Harbor. Both outputs matched direct controls byte for byte, with identical physical grades. Sequential order matters. A different ordering can put the scarce LED on ColdFire first. The comparison only tests the stated ordering.

The eight catalog entries and four rotations per board give 32,768 possible combinations. A factored analytical screen finds 120 assignments meeting all individual board requirements, including unstocked parts. Among these, 17 satisfy shared stock and 50 satisfy the budget. Exactly one meets both. It uses BX3 at 90° on PIC, BX1 at 180° on ColdFire and BX2 at 270° on Video.

## Measurement scope

One of fourteen direct controls passed. A mismatched BOM failed before board processing. The other thirteen controls regenerated three boards each. All 39 saved PCBs matched the known working assemblies. Five contact failures blocked their own branch simulations. The remaining 34 branches yielded 646 native current samples with no disagreement. Backwards diodes were simulated. The rating control passed the board's current limits while exceeding the substitute's rating under tolerance. The dim control failed the on-current minimum on ColdFire alone.

Contact acceptance uses the guaranteed square core of each rounded copper pad. Continuous placement error in each axis reduces the minimum rectangular overlap at an endpoint. An independent geometry calculation checks all four endpoint pairs. The assumed enclosure and substitute data, diode parameters and costs are synthetic. The exercise tests variant assembly, with no change to the original symbol or footprint. This is one combined production order on three already used projects. There is no physical assembly test, photometry, manufacturing forecast or live agent result.

## Reproduce

```sh
copperloop replacement census
copperloop replacement check docs/evaluation/v25/controls
copperloop replacement export K01 --out /tmp/order
copperloop replacement grade K01 /tmp/order --out /tmp/start
copperloop replacement controls --out /tmp/direct
copperloop replacement audit /tmp/direct --out /tmp/archive
```

Use the pinned KiCad image for native runs, with new output directories. The starter fails for lack of stock. To run the public experiment, make two [Harbor packages](../v20/README.md) using `harbor replacement K01`, once without the oracle in `/reports/input/replacement-k01` and once with the oracle in a different tree. Keep the latter outside the participants' environment. From the checkout run the following with the packages, images and Harbor already present.

```sh
export HARBOR_TELEMETRY=0 DOCKER_DEFAULT_PLATFORM=linux/amd64
for actor in Greedy Global
do
    PYTHONPATH="$PWD" uvx --offline --from harbor==0.32.0 harbor run \
      -p /reports/input --agent participants.production:$actor -n 1 -o /reports/jobs
done
uv run --frozen python ci/check_replacement_participants.py \
  /reports/input/replacement-k01 /reports/private/replacement-k01 \
  /reports/jobs /tmp/direct --out /reports/results.json
```

The direct audit validates native logs, original and final board checks, CSV identities and raw waveforms. Compact check recalculates the catalogue, mechanical constraints and electrical verdicts from archived observations. No model access is needed. K01 is separate from the locked collection.
