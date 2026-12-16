# SimScale Cloud CFD Runner (`carhybrid/cloud/simscale/`)

Drop-in parallel SimScale CFD evaluator for `carhybrid` whole-car designs, rebuilt from the repo's proven historical `simscale_sdk` route (`e65fbe83`) and upgraded for the Stage 4 whole-car `levelset` + 6-spoke wheel pipeline.

## Setup
```bash
pip install simscale-sdk
export SIMSCALE_API_KEY="<your-api-key>"
# Or multiple keys for automatic rotation on quota exhaustion:
# export SIMSCALE_API_KEYS="key1,key2"
```
*(API keys are never written to disk; `state.json` stores only 10-char SHA-256 fingerprints.)*

## Physics & Mesh Settings (Matched to OpenFOAM Audit Protocol)
- **Solver:** Incompressible steady-state `k-omega SST`, `1,000` iterations, `20 m/s` freestream.
- **Boundary Conditions:** Moving ground `(20, 0, 0) m/s`, rotating `wheelF` & `wheelR` (`ω = -20 / r` at each wheel's exact centre), symmetry `y = 0`, slip side/top, no-slip `car`.
- **Mesher:** Simmetrix fluid mesher (`fineness = 6`, `1.5 mm` car refinement box, `AutomaticLayerOn`, `physics_based_meshing = True`, `small_feature_tolerance = 0.8 mm`).
- **Output:** Writes `carhybrid`-compatible `result.json` (`drag_mN`, `lift_mN`, `cells`, `converged`, `drag_block_se_mN`) directly ingestible by `evolve.py advance`.

## Usage
```bash
# 1. Dry-run mesh-only smoke (stops before spending a solver run):
SIMSCALE_HOLD_RUNS=1 SIMSCALE_API_KEY=... \
  python carhybrid/cloud/simscale/simscale_runner.py score-one /tmp/car/evo /tmp/out/result.json

# 2. Score a single car end-to-end:
SIMSCALE_API_KEY=... \
  python carhybrid/cloud/simscale/simscale_runner.py score-one /tmp/car/evo /tmp/out/result.json

# 3. Run a full batch in parallel (up to 10-20 concurrent SimScale jobs):
SIMSCALE_API_KEY=... \
  python carhybrid/cloud/simscale/simscale_runner.py run-batch batch_manifest.json \
  --state simscale_state.json --max-concurrent 10
```
