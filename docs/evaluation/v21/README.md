# Public-input controls in Harbor

[Predeclared comparison](PLAN.md) · [Standalone policy](../../../participants/receiver.py) · [Harbor driver](../../../participants/actors.py) · [Results](controls/summary.json) · [Evidence](controls/evidence.json)

Three deterministic policies used the public receiver tasks from [the locked collection](../v20/README.md). The participant container received only the original projects, brief and the same standalone Python program. There was no solution directory. The program parsed KiCad footprints and connections, recovered branch assignments, combined current limits across channels and searched the stock list. Each policy produced a single changes.json for a separate offline verifier. Programs had no native score feedback or model access.

| Original project | First nominal fit | Best nominal margin | Best corner margin | Nominal / robust options found |
|---|---|---|---|---|
| StickHub | 0.0151 | 0.1652 | 0.1652 | 33 / 21 |
| ColdFire | −0.0423 | −0.1173 | 0.0133 | 181 / 5 |
| PIC programmer | 0.0296 | 0.1332 | 0.1470 | 52 / 28 |
| Video | 0.1063 | 0.1250 | 0.1250 | 46 / 19 |

Entries are the verifier's worst normalized interval margin. A negative value fails. The three policies passed 3/4, 3/4 and 4/4. All twelve designs passed at nominal values. The twelve submissions represent eleven distinct project and file pairs. An independent calculation agreed with the recorded native results on all 3,444 readings. Candidate counts come from the participant's analytical search. They are replayed from the discovered terminals in tests.

**One consequential difference.** On ColdFire the first nominal design reached 0.500283 V during the contact pulse, above the 0.48 V limit. Optimizing nominal clearance instead increased the release voltage to 0.312856 V under the worst corner, exceeding 0.28 V. Testing tolerance endpoints selected 7.5 kΩ, 56 kΩ and 200 nF. Its worst pulse reading was 0.473594 V. The other three boards showed no change in binary outcome. This is one observed project difference on four known boards. It cannot support an agent ranking.

An earlier nominal batch overlapped other container work. One verifier failed to start because a Docker parent snapshot was missing. Its artifact was retained and no reward was recorded. All four nominal submissions were reproduced byte for byte in the serial comparison, and the three available earlier grades were identical. Earlier outcomes remain in a separate stratum. The serial twelve trials had no runtime failures or retries.

## Reproduce locally

Build the receiver packages without an oracle using [the package instructions](../v20/README.md). The program and orchestration driver should stay outside the package tree. From the repository root with Harbor 0.32.0 and both local base images available, run the following.

```sh
export HARBOR_TELEMETRY=0 DOCKER_DEFAULT_PLATFORM=linux/amd64
for actor in Nominal Center Envelope
do
    PYTHONPATH="$PWD" uvx --offline --from harbor==0.32.0 harbor run \
      -p /reports/input --agent participants.actors:$actor -n 1 -o /reports/policies
done
uv run --frozen copperloop suite policies /reports/input /reports/policies \
  --verifier-image copperloop:dev --out /reports/policy-audit
uv run --frozen copperloop suite check-policies docs/evaluation/v21/controls
```

An optional earlier nominal job may be compared with `--prior DIR`. Check uses archived measurements, submitted values and traces. The raw audit additionally verifies the package, paired job locks, submitted files, recorded native checks and rewards. Neither reruns KiCad. These programs know the circuit family, assume a passive divider with an optional capacitor and use a closed-form branch model. They are baselines for an eventual model experiment.
