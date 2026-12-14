# Stage 2 (Test L) & Stage 3 Gate `G3` Results (`levelset` Only)

- **Date:** 2026-12-13 (confirmed `2026-12-14`)
- **Base Branch:** `claude/geo-fix-engine` (`carhybrid/DISPATCH_PAUSED` intact)
- **Confirmation Batch:** `confirm_L` (`mxnviir/stem-racing-evolution` Run [`49117308293`](https://github.com/mxnviir/stem-racing-evolution/actions/runs/49117308293), `claude/stage2-test-l-bo0 @ a30c6ec4`)
- **GCP Final Audit:** **`0` active `ch-*` VMs**, MIG `ch-testl-20261211-163956` and instance template deleted (`gcloud` verified `Listed 0 items`). Final GCP spend: **`~$18.90`** (`~45.0 h × $0.42/h`, `0` preemptions).

---

## 1. Executive Verdict (`≥ 3 SE` Pre-Registered Decision Rule)

- **WINNER (Locked for Stage 3): `BO-2` (Upfront BO → Free `levelset` Evolution)** — **`0.70957 ± 0.592 ms`** (`4/4` frames, `L2 L0105`).
  - Beats **`BO-3`** (`0.71310 s`, `130` jobs) by **`−3.537 ± 0.902 ms` (`t = −3.92 SE`, `4/4` frames)**.
  - Beats **`BO-4`** (`0.72772 s`, `130` jobs) by **`−18.150 ± 0.598 ms` (`t = −30.37 SE`, `4/4` frames)**.
  - Beats **`BO-0`** (`0.74978 s`, `130` jobs) by **`−39.316 ± 0.076 ms` (`t = −514.8 SE`, `2/2` paired frames)**.
  - Beats **`REF_team`** (`0.78798 s`, `4/4` frames) by **`−78.415 ± 0.806 ms` (`t = −97.3 SE`, `4/4` frames)**.
- **Equal-Compute Standout:** At strictly equal compute (`130` jobs, `0` upfront BO stage), **`BO-3` (`--bo-mode champion`)** crushed **`BO-0`** by **`−37.070 ± 1.117 ms` (`t = −33.18 SE`)** and **`BO-4`** by **`−14.613 ± 0.610 ms` (`t = −23.94 SE`)**, landing within `3.54 ms` of `BO-2` using 68 fewer CFD jobs.
- **Owner Lock (2026-12-14):** Keep **`BO-2`** (`L2_layouts.json`) + **`levelset` only** for Stage 3 (`Arch A` vs. `Arch B` vs. `Arch D`); skip conditional `+3` gens on `BO-0`.

---

## 2. Paired 4-Frame `confirm_L` Results Table

| Rank | Arm | Branch / Archive | Champion | Jobs | Legal Frames | Confirmed `T` (mean ± SE) | `D_half` (mN) | `L_half` (mN) | `com_z` (mm) | `m_car` (g) | Foam / Print / Lead (g) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **#1** | **`BO-2`** (Upfront BO → Evo) | `claude/stage2-test-l-bo2` | `L2 L0105` (`g6`) | `198` (`68+130`) | `4/4` | **`0.70957 ± 0.592 ms`** | `250.37` | `70.30` | `27.63` | `42.67` | `16.44 / 12.43 / 5.53` |
| **#2** | **`BO-3`** (`--bo-mode champion`) | `claude/stage2-test-l-bo3 @ 0f36c302` | `L3 L0101` (`g6`, `bo:champion`) | `130` | `4/4` | **`0.71310 ± 0.441 ms`** | `265.74` | `160.04` | `27.72` | `47.89` | `19.82 / 12.94 / 0.31` |
| **#3** | **`BO-4`** (`--bo-mode operator`) | `Jdiejei:claude/stage2-test-l-bo4` | `L4 L0084` (`g5`, `bo:operator`) | `130` | `4/4` | **`0.72772 ± 0.189 ms`** | `250.32` | `128.95` | `27.06` | `49.62` | `21.91 / 13.70 / 0.00` |
| **#4** | **`BO-0`** (Pure Evo, no BO) | `claude/stage2-test-l-bo0` | `L0 L0105` (`g6`) | `130` | `2/4`\* | **`0.74978 ± 0.511 ms`** | `238.64` | `73.41` | `24.67` | `47.63` | `24.24 / 8.84 / 0.57` |
| **Ref** | **`REF_team`** | `claude/stage2-test-l-bo0` | Team CAD | — | `4/4` | **`0.78798 ± 0.240 ms`** | `234.44` | `106.37` | `23.25` | `50.68` | `25.61 / 10.53 / 0.00` |

*\*`L0_best` `k2` and `k3` failed `T8.7_front_wing_clear_air_all_parts` (`com_z = 23.84`, `m_car = 53.47 g`).*

### Paired Frame-by-Frame Deltas (`A − B`, Negative = `A` Faster)

| Comparison | Paired Frames | Mean Δ`T` ± SE (ms) | `t`-stat (SE) | Per-Frame Δ`T` (ms) |
|---|---:|---:|---:|---|
| **`L2_best − L3_best`** | `4` (`k0..k3`) | **`−3.537 ± 0.902`** | **`−3.92 SE`** | `[-3.44, -1.05, -5.18, -4.48]` |
| **`L2_best − L4_best`** | `4` (`k0..k3`) | **`−18.150 ± 0.598`** | **`−30.37 SE`** | `[-17.90, -16.83, -18.15, -19.72]` |
| **`L3_best − L4_best`** | `4` (`k0..k3`) | **`−14.613 ± 0.610`** | **`−23.94 SE`** | `[-14.46, -15.78, -12.97, -15.25]` |
| **`L2_best − L0_best`** | `2` (`k0, k1`) | **`−39.316 ± 0.076`** | **`−514.76 SE`** | `[-39.39, -39.24]` |
| **`L3_best − L0_best`** | `2` (`k0, k1`) | **`−37.070 ± 1.117`** | **`−33.18 SE`** | `[-35.95, -38.19]` |
| **`L4_best − L0_best`** | `2` (`k0, k1`) | **`−21.953 ± 0.457`** | **`−47.99 SE`** | `[-21.50, -22.41]` |
| **`L2_best − REF_team`** | `4` (`k0..k3`) | **`−78.415 ± 0.806`** | **`−97.30 SE`** | `[-78.02, -76.48, -78.80, -80.36]` |
| **`L3_best − REF_team`** | `4` (`k0..k3`) | **`−74.878 ± 0.498`** | **`−150.30 SE`** | `[-74.58, -75.43, -73.62, -75.88]` |
| **`L4_best − REF_team`** | `4` (`k0..k3`) | **`−60.263 ± 0.238`** | **`−253.60 SE`** | `[-60.12, -59.65, -60.65, -60.63]` |
| **`L0_best − REF_team`** | `2` (`k0, k1`) | **`−37.935 ± 0.695`** | **`−54.58 SE`** | `[-38.63, -37.24]` |

---

## 3. Inline BO Child Telemetry & Physics Breakdown

- **`BO-3` (`L3`, `--bo-mode champion`):** `bo:champion` children were **`7/12` (`58.3%`) legal** vs. ordinary mutations `74/96` (`77.1%`) — and produced **3 of the top 4 cars in `L3`**, including champion `L0101` (`0.71310 s`).
- **`BO-4` (`L4`, `--bo-mode operator`):** `bo:operator` children were **`2/10` (`20.0%`) legal** vs. ordinary `81/98` (`82.7%`), yet champion `L0084` (`g5`, `bo:operator`) jumped `−25.1 ms` in one step.
- **Physics of the `−39 ms` BO gain:** Pure evolution (`BO-0`) never unlocked the coupled 10-D layout trade-off (`W = 126 mm` compact wheelbase + high-mounted rear wing/support shifting `~4 g` from low-CG foam into high-CG 3D-printed mass, raising `com_z` from `24.67 mm` → `27.63–27.72 mm` at `a_z ≈ −15.2 ms/mm`). Both `BO-2` and `BO-3` found this basin cleanly.

---

## 4. Champion Renders

- `BO-2` Winner (`L2 L0105`, `0.70957 s`): [`docs/renders/2026-12-13/L2_best.png`](renders/2026-12-13/L2_best.png)
- `BO-3` Equal-Compute Champion (`L3 L0101`, `0.71310 s`): [`docs/renders/2026-12-13/L3_best.png`](renders/2026-12-13/L3_best.png)
- `BO-4` Champion (`L4 L0084`, `0.72772 s`): [`docs/renders/2026-12-13/L4_best.png`](renders/2026-12-13/L4_best.png)
- `BO-0` Champion (`L0 L0105`, `0.74978 s`): [`docs/renders/2026-12-13/L0_best.png`](renders/2026-12-13/L0_best.png)

---

## 5. Stage 3 Gate `G3` (`levelset` Coarse Unlayered `upwind` Adjoint) — Completed on Free GH (`$0.00`)

Executed on `Jdiejei/stem-racing-evolution` (`claude/stage3-g3-levelset`) during Stage 2 free runner windows:

1. **Part 1 (`g3_adj_ls`, Run [`49077562800`](https://github.com/Jdiejei/stem-racing-evolution/actions/runs/49077562800)):** **PASSED `5/6`** (`≥ 5/6` bar met) at locked `BG_DIV_HOSTED_COARSE = 10.0` (`~50–52 k` unlayered `upwind`, `4` ranks, `23–38 min` each). `G3_L2_best` (`L0059`), `G3_L4_best` (`L0084`), `G3_L0_team` (`L0005`), `G3_L0_stream` (`L0006`), and `G3_L0_pods` (`L0008`) all passed `F1/F2/F3` (`D & L`); only `G3_L0_best` (`L0105`) stalled (`PetscConvergedReason -3` at `6,000` iters).
2. **Part 2 v1 (`g3_p2_eval`, Run [`49088273293`](https://github.com/Jdiejei/stem-racing-evolution/actions/runs/49088273293)):** Caught a critical bug in `carhybrid/evolve.py:337` — calling `LP.direction()` on unbounded `levelset` B-spline coefficients blew up a nominal `0.5 mm` step to `max|dc| = 1,302 mm` due to near-zero eigenvalues in `genome_grad.py`'s `M`.
3. **Part 2 v2 (`g3_p2_damped`, Run [`49112473409`](https://github.com/Jdiejei/stem-racing-evolution/actions/runs/49112473409)):** Replaced with 3D Gaussian-smoothed L2 descent (`sigma = 1.5`, `0.5 mm` RMS, `max|dc| ≤ 2.5 mm`; now ported into `carhybrid/loop.py:levelset_direction` and `carhybrid/evolve.py:grad_children`):
   - **`G3_L2_best`:** `plus − base = −0.90 ms`, **`plus − minus = −11.06 ms`** (`ΔD = −15.95 mN`), `rand − base = −0.25 ms` (**PASS**)
   - **`G3_L4_best`:** **`plus − base = −20.14 ms`** (`rand = +1.50 ms`, `minus` rejected by `T5.5_chamber_clear`) (**HUGE PASS**)
   - **`G3_L0_team`:** **`plus − base = −34.65 ms`**, **`plus − minus = −44.87 ms`** (`rand = −5.83 ms`) (**HUGE PASS**)
   - **`G3_L0_stream`:** Both `±` tripped nose/front-wing legality (`nose_joint_bond_stress` / `T8.7`)
   - **`G3_L0_pods`:** `base` was underweight (`40.12 g` < `46 g` ballast floor); `plus` `+5.67 ms` (still beat `rand` `+10.28 ms` by `−4.61 ms`).
