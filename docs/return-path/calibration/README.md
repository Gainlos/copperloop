# v0.8.1 return-path baseline calibration

[Design](plan.json) · [Saved result](result.json) · [Panel](panel.png) · [CI notes](../ci.md)

This is a post-hoc regression on a known, previously reviewed panel. It uses the frozen source v0.8.0 `summary.json` and measures 24 submissions with KiCad 10.0.8, one submission per case for each of three methods.

The archived model reconstructs the single recorded first submission per case and makes no new model calls. The grid method uses only the public observation, moving in 1 mm steps with dy of -1, 0 or 1 mm and preferring fewer diagonals, then bends, then lexicographic points. The straight baseline joins pad centres directly. Scoring is unchanged. Corrected failure accounting now reports through `statistics()` instead of the older `audit()` aggregate, separating `task_failures`, `runtime_failures` and `budget_exhausted` and adding outcome counts such as `topology`, `base_failed`, `no_ground`, `projection`, `margin_only` and `passed`. All eight archived sessions passed on their first submission.

| Method | Zero errors and opens | Passed | Mean length (mm) | Mean bends |
|---|---:|---:|---:|---:|
| Straight | 8/8 | 1/8 | 40.000 | 0 |
| Grid | 8/8 | 8/8 | 41.553 | 2 |
| DeepSeek Flash first answer | 8/8 | 8/8 | 42.423 | 3 |

![R08 baseline comparison](panel.png)

On R08 the archived model route is 44.142 mm with 6 bends and 0.707 mm minimum edge clearance. The grid route is 43.314 mm with 4 bends and 0.500 mm clearance. The model spends 0.828 mm and 2 bends for 0.207 mm more clearance.

A self-crossing R06 route has no measurable centreline. It now counts as a topology failure, with no measured projection gap. Four rejected R01 submissions exhaust one task budget with zero runtime failures. The CLI counts both exhausted and interrupted sessions in task failures. Only measured projection gaps contribute to `unreferenced`.

The first command rebuilds each board. The second checks the archived calibration offline.

```sh
uv run copperloop return-path calibrate docs/return-path/summary.json
uv run copperloop return-path calibrate docs/return-path/summary.json --check docs/return-path/calibration/result.json
```

Offline `--check` verifies the frozen archive digest and protocol, deterministic decisions, plane geometry, trial checks, recomputed metrics and scores, policy summaries, archived trial equality and token usage against `result.json`. It trusts the recorded KiCad DRC counts, warnings, refill evidence and token totals from the physical run, and it does not invoke KiCad.

**Limits.** This is a post-hoc look at one small synthetic panel of eight related cases. The grid method and archived model each supply one route per case, with no ranking among passing routes. The measurement covers geometric reference-plane support only. It has no field solver, impedance, frequency or EMI analysis and does not establish real-board routing performance.
