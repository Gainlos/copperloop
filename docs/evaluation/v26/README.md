# When an allowed 0.01 mm displacement is rejected

[Scope](PLAN.md) · [Original verdicts](initial.json) · [Paired audit](controls/summary.json) · [Tests](../../../tests/test_boundary.py)

The [indicator contract](../../../src/copperloop/indicator/runner.py) permits orthogonal or diagonal steps of at least 0.01 mm on the largest axis. Subtracting binary decimal approximations rejected 5 of 9 equal-length minimum steps, depending on their origin. The corrected parser checks submitted decimals before float conversion and converts each permitted coordinate to integer nanometres before subtraction. Total path length is checked by comparing the square of the remaining budget with twice the squared diagonal displacement.

Of 30 purpose-selected submissions, the original validator accepted 16 of 21 valid files and rejected all nine below the threshold. The new validator accepted all 21 and rejected all nine. Identical input hashes were used for both checks. Fresh KiCad verification passed every admitted design. The 399 current observations matched the original three working branches. This measures input validation on a targeted sample. The historical rejection precedes KiCad and has no original native score.

```sh
copperloop suite check-boundary docs/evaluation/v26/controls
copperloop suite boundary docs/evaluation/v26/initial.json --out /tmp/boundary
copperloop suite audit-boundary /tmp/boundary --out /tmp/boundary-audit
```

Only the middle command launches the native tools. It reconstructs the original files and checks them against the recorded fingerprints before running. The audit reopens saved projects, native reports and electrical logs. The compact check trusts the recorded native results.
