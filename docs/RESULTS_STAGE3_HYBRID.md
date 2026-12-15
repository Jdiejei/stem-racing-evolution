# Stage 3 — Hybrid Architecture Bake-Off Results (`Arch A` vs. `Arch B` vs. `Arch D` on `levelset` + `BO-2`)

- **Date:** 2026-12-15 (`14:10 GST`)
- **Confirmation Batch:** `confirm_H` (`mxnviir/stem-racing-evolution` Run [`49477340421`](https://github.com/mxnviir/stem-racing-evolution/actions/runs/49477340421), **`18/18` = `100%` GREEN**, `claude/stage3-arch-b`)
- **GCP Final Audit:** **`0` active `ch-*` VMs** (`gcloud` verified `Listed 0 items`). MIG & template `ch-s3loop-20261214-060602` deleted. Total Stage 3 GCP spend: **`~$7.60`** (`Arch A` polish on `n2-highmem-64` spot; `Arch B` and `Arch D` ran `$0.00` on free GitHub Actions).

---

## 1. Executive Verdict (`≥ 3 SE` Pre-Registered Decision Rule)

- **WINNER (Locked for Stage 4): `Arch B` (Memetic, `--arch B`, `levelset` + `BO-2` + in-loop coarse unlayered `upwind` adjoint)** — **`0.70538 ± 0.190 ms`** (`4/4` frames, `HB L0098`, produced directly by `op = adjoint:a1.0`).
  - Beats **`Arch A`** (Explore → Polish, `0.70952 s`) by **`−4.135 ± 0.418 ms` (`t = −9.89 SE`, `4/4` frames)**.
  - Beats **`Arch D`** (Adjoint-Screened, `0.70676 s`) by **`−1.381 ± 0.573 ms` (`t = −2.41 SE`, `3/4` frames + `1` tie)** — within `< 3 SE` where **`Arch B` also wins the pre-registered simplicity/robustness tie-breaker** (`68.8%` overall legality, `94.4%` in `g6`, `2/2 = 100%` adjoint child legality vs. `Arch D`'s `34.7%` screened child legality).
  - Beats **`REF_team`** (`0.78781 s`) by **`−82.431 ± 0.286 ms` (`t = −287.85 SE`, `4/4` frames)**.
- **Both In-Loop Adjoint Architectures Beat Explore → Polish (`Arch A`):**
  - `Arch D` (`HD L0107`, `op = screened`) also beat `Arch A` past the `≥ 3 SE` gate (**`−2.754 ± 0.724 ms`, `t = −3.80 SE`, `4/4` frames**), with **`16/17` (`94.1%`)** legal screened children improving their parent (Spearman **`ρ = +0.672, p = 0.003`**, median `ΔT = −13.00 ms`, best `−17.56 ms`).
  - Meanwhile, `Arch A`'s post-hoc `loop.py` polish (`HA_L2_best` on GCP) converged `4/4` adjoints (`cos = 0.914–0.939`) yet accepted **`0` steps** (`r: 0.5 → 0.25 → 0.125 mm`, best `−0.39 ms`) because an already-converged pure-evolution champion sits up against tight geometric legality walls. **Putting the adjoint inside evolution (`Arch B` / `Arch D`) co-evolves the 3D body + layout together and unlocks `−4.1 ms` that post-hoc polish cannot reach.**

---

## 2. Paired 4-Frame `confirm_H` Results Table

| Rank | Architecture | Branch | Champion | Legal Frames | Confirmed `T` (mean ± SE) | `D_half` (mN) | `L_half` (mN) | `com_z` (mm) | `m_car` (g) | Foam / Print / Lead (g) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---|
| **#1** | **`Arch B`** (Memetic) | `claude/stage3-arch-b` | `HB L0098` (`g6`, `adjoint:a1.0`) | `4/4` | **`0.70538 ± 0.190 ms`** | `277.07` | `116.31` | **`28.67`** | `46.28` | `17.48 / 14.22 / 1.92` |
| **#2** | **`Arch D`** (Adjoint-Screened) | `Jdiejei:claude/stage3-arch-d` | `HD L0107` (`g6`, `screened`) | `4/4` | **`0.70676 ± 0.486 ms`** | **`251.18`** | `103.76` | `27.82` | `47.67` | `18.18 / 15.00 / 0.53` |
| **#3** | **`Arch A`** (Explore → Polish) | `claude/stage3-arch-a` | `L2 L0105` (`0` polish accepts) | `4/4` | **`0.70952 ± 0.562 ms`** | `250.25` | `71.54` | `27.63` | `42.67` | `16.44 / 12.43 / 5.53` |
| **Ref** | **`REF_team`** | `claude/stage3-arch-b` | Team CAD | `4/4` | **`0.78781 ± 0.124 ms`** | `233.98` | `105.19` | `23.25` | `50.68` | `25.61 / 10.53 / 0.00` |

### Paired Frame-by-Frame Deltas (`A − B`, Negative = `A` Faster)

| Comparison | Paired Frames | Mean Δ`T` ± SE (ms) | `t`-stat (SE) | Per-Frame Δ`T` (ms) |
|---|---:|---:|---:|---|
| **`HB_best − HD_best`** | `4` (`k0..k3`) | **`−1.381 ± 0.573`** | **`−2.41 SE`** | `[+0.00, -2.18, -0.89, -2.46]` |
| **`HB_best − HA_best`** | `4` (`k0..k3`) | **`−4.135 ± 0.418`** | **`−9.89 SE`** | `[-4.04, -5.18, -4.18, -3.14]` |
| **`HD_best − HA_best`** | `4` (`k0..k3`) | **`−2.754 ± 0.724`** | **`−3.80 SE`** | `[-4.04, -3.00, -3.29, -0.68]` |
| **`HB_best − REF_team`** | `4` (`k0..k3`) | **`−82.431 ± 0.286`** | **`−287.85 SE`** | `[-81.95, -82.13, -82.40, -83.24]` |
| **`HD_best − REF_team`** | `4` (`k0..k3`) | **`−81.050 ± 0.439`** | **`−184.54 SE`** | `[-81.96, -79.95, -81.51, -80.79]` |
| **`HA_best − REF_team`** | `4` (`k0..k3`) | **`−78.297 ± 0.662`** | **`−118.36 SE`** | `[-77.92, -76.94, -78.22, -80.10]` |

---

## 3. Multi-Stage Progression Summary (`Stages 1 → 3`)

| Stage | Locked Winner | Confirmed `T` (s) | Gain vs. `REF_team` |
|---|---|---:|---:|
| Baseline | `REF_team` (Team CAD) | `0.78781` | — |
| **Stage 1 (`Test R`)** | `levelset` pure evo (`L0094`) | `0.75222` | `−35.6 ms` |
| **Stage 2 (`Test L`)** | `levelset` + `BO-2` (`L2 L0105`) | `0.70952` | `−78.3 ms` |
| **Stage 3 (Hybrid)** | **`levelset` + `BO-2` + `Arch B` Memetic (`HB L0098`)** | **`0.70538`** | **`−82.43 ms` (`−287.9 SE`)** |

---

## 4. Champion Renders

- `Arch B` Winner (`HB L0098`, `0.70538 s`): [`docs/renders/2026-12-15/HB_best.png`](renders/2026-12-15/HB_best.png)
- `Arch D` Runner-Up (`HD L0107`, `0.70676 s`): [`docs/renders/2026-12-15/HD_best.png`](renders/2026-12-15/HD_best.png)
- `Arch A` Control (`L2 L0105`, `0.70952 s`): [`docs/renders/2026-12-15/HA_best.png`](renders/2026-12-15/HA_best.png)
