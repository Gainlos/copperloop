# Physical return-path CI

The [workflow](../../.github/workflows/test.yml) keeps the general Python job
and adds an independent KiCad job. The [image](../../Dockerfile.kicad) uses
the [KiCad headless CLI](https://github.com/orgs/kicad/packages/container/package/kicad)
pinned to 10.0.8 for Linux amd64 by manifest digest, Python 3.12 and frozen
dependencies. Building requires a network connection. Apple Silicon hosts
need Docker's amd64 emulation.

```sh
docker build --platform linux/amd64 -f Dockerfile.kicad -t copperloop-kicad-smoke:ci .
docker run --rm --platform linux/amd64 --network none --cap-drop ALL \
  --security-opt no-new-privileges:true copperloop-kicad-smoke:ci
```

The [entrypoint](../../ci/run_kicad_smoke.sh) checks KiCad, runs both return-path
test modules and inspects JUnit results. Missing required physical cases,
test failures or any skips fail the job. The tests include protected edits,
independent board exports, failure classification and physical reconstruction
of the [calibration panel](calibration/README.md). They use no live model,
upstream project downloads or credentials. The gate covers the synthetic
return-path suite only. Multi-board ECO studies need their own source cache.

To run the same checks natively with a local KiCad 10.0.8 installation use
`uv run bash ci/run_kicad_smoke.sh`.
