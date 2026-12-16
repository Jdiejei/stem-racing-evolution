"""Parallel stateful SimScale CFD runner for carhybrid batches.

Reads SIMSCALE_API_KEYS (or SIMSCALE_API_KEY) from environment — never writes raw keys to disk
(only 10-char SHA-256 fingerprints in state.json). Writes carhybrid-compatible result.json files
so `evolve.py advance` and `bo.py advance` can ingest SimScale scores directly.

Usage:
  # Score a single built car folder (containing body_full.stl, wheelF.stl, wheelR.stl, wheels.json):
  SIMSCALE_API_KEY=... python carhybrid/cloud/simscale/simscale_runner.py score-one /tmp/car/evo /tmp/out/result.json

  # Run a batch of built car folders in parallel (up to --max-concurrent simultaneous SimScale runs):
  SIMSCALE_API_KEY=... python carhybrid/cloud/simscale/simscale_runner.py run-batch manifest.json --state state.json --max-concurrent 10
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import simscale_domain as SD  # noqa: E402
import simscale_template as ST  # noqa: E402

PROJECT_NAME = "STEM Racing Whole-Car Hybrid"
FACE_RETRIES = (14000, 11000, 17000, 9000)
QUOTA_WORDS = (
    "quota", "credit", "insufficient", "limit exceeded", "core hour",
    "core-hour", "cpu hour", "not enough", "subscription", "payment", "balance",
)


def keys_from_env() -> list[str]:
    raw = os.environ.get("SIMSCALE_API_KEYS") or os.environ.get("SIMSCALE_API_KEY") or ""
    return [k for k in re.split(r"[\s,;]+", raw.strip()) if k]


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:10]


def parse_forces(txt: str, tail: float = 0.15) -> tuple[float, float, dict]:
    rows = [r for r in csv.reader(io.StringIO(txt)) if r]
    head = [h.strip().lower() for h in rows[0]]

    def col(axis: str):
        want = [i for i, h in enumerate(head) if "force" in h and re.search(rf"(^|[^a-z]){axis}([^a-z]|$)", h)]
        tot = [i for i in want if "total" in head[i]]
        if tot:
            return tot, "total"
        pv = [i for i in want if "pressure" in head[i] or "viscous" in head[i]]
        if pv:
            return pv, "pressure+viscous"
        raise ValueError(f"no force {axis} column in {head}")

    ix, kind = col("x")
    iz, _ = col("z")
    D = np.array([
        [float(r[0]), sum(float(r[i]) for i in ix), sum(float(r[i]) for i in iz)]
        for r in rows[1:]
        if re.match(r"^[-+0-9.eE]+$", r[0].strip())
    ])
    n = len(D)
    w = D[int((1 - tail) * n):]
    prev = D[int((1 - 2 * tail) * n): int((1 - tail) * n)]
    return float(w[:, 1].mean()), float(w[:, 2].mean()), {
        "iters": int(D[-1, 0]),
        "force_columns": kind,
        "Fx_window_std": float(w[:, 1].std()),
        "Fx_prev_window_mean": float(prev[:, 1].mean()) if len(prev) else None,
    }


def diverged_forces(Fx: float, Fz: float, info: dict, max_spread: float = 0.02, max_force: float = 2.0) -> bool:
    sd = info.get("Fx_window_std")
    if not (np.isfinite(Fx) and np.isfinite(Fz)) or (sd is not None and not np.isfinite(sd)):
        return True
    if abs(Fx) > max_force or abs(Fz) > max_force:
        return True
    return sd is not None and sd > max(max_spread, 0.1 * abs(Fx))


class SimScaleRunner:
    def __init__(
        self,
        state_path: Path,
        fineness: float = 6.0,
        box_mm: float = 1.5,
        iters: int = 1000,
        max_concurrent: int = 10,
        max_cost: float | None = None,
        project_id: str | None = None,
    ):
        import simscale_sdk as sdk

        self.sim = sdk
        self.state_path = Path(state_path)
        self.st = json.loads(self.state_path.read_text()) if self.state_path.exists() else {"keys": {}, "cases": {}, "done": {}}
        self.fineness, self.box_mm, self.iters = fineness, box_mm, iters
        self.max_concurrent, self.max_cost, self.fixed_project = max_concurrent, max_cost, project_id
        self._clients: dict[str, object] = {}
        self.keys = {fingerprint(k): k for k in keys_from_env()}
        if not self.keys:
            raise RuntimeError("Set SIMSCALE_API_KEY (or SIMSCALE_API_KEYS) in environment")
        for fp in self.keys:
            self.st["keys"].setdefault(fp, {"runs": 0, "project": None, "box": None, "retired": None})
        self._save()

    def _save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.st, indent=2, default=float))

    def _api(self, fp: str):
        if fp not in self._clients:
            s = self.sim
            cfg = s.Configuration()
            cfg.host = os.environ.get("SIMSCALE_API_URL", "https://api.simscale.com") + "/v0"
            cfg.api_key = {"X-API-KEY": self.keys[fp]}
            api = s.ApiClient(cfg)
            api.rest_client.pool_manager.connection_pool_kw["timeout"] = 120
            self._clients[fp] = api
        return self._clients[fp]

    def _account(self, fp: str):
        k, api = self.st["keys"][fp], self._api(fp)
        if not k["project"]:
            if self.fixed_project and len(self.keys) == 1:
                k["project"] = str(self.fixed_project)
            else:
                p_api = self.sim.ProjectsApi(api)
                found = None
                for p in (p_api.get_projects(limit=100, page=1).embedded or []):
                    if p.name == PROJECT_NAME:
                        found = p.project_id
                if not found:
                    found = p_api.create_project(
                        self.sim.Project(
                            name=PROJECT_NAME,
                            description="STEM Racing Whole-Car Hybrid CFD (automated)",
                            measurement_system="SI",
                            tags=["stem-racing", "carhybrid"],
                        )
                    ).project_id
                k["project"] = str(found)
            self._save()
        if not k["box"]:
            k["box"] = ST.make_box(self.sim, api, k["project"])
            self._save()
        return api, k["project"], k["box"]

    def _live_keys(self) -> list[str]:
        return [fp for fp in self.keys if not self.st["keys"][fp]["retired"]]

    def _active_count(self) -> int:
        return sum(1 for c in self.st["cases"].values() if c["phase"] != "wait")

    def submit(self, cid: str, evo_folder: Path, result_out: Path):
        if cid in self.st["cases"] or cid in self.st["done"]:
            return
        self.st["cases"][cid] = {
            "folder": str(evo_folder),
            "result_out": str(result_out),
            "phase": "wait",
            "fp": None,
            "attempt": 0,
            "t0": time.time(),
        }
        self._save()

    def _upload_step(self, api, project_id: str, step: Path, name: str) -> str:
        s = self.sim
        z = step.with_suffix(".zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(step, step.name)
        st = s.StorageApi(api).create_storage()
        api.rest_client.PUT(url=st.url, headers={"Content-Type": "application/octet-stream"}, body=z.read_bytes())
        req = s.GeometryImportRequest(
            name=name,
            location=s.GeometryImportRequestLocation(st.storage_id),
            format="STEP",
            input_unit="mm",
            options=s.GeometryImportRequestOptions(
                facet_split=False, sewing=False, improve=True, optimize_for_lbm_solver=False
            ),
        )
        return s.GeometryImportsApi(api).import_geometry(project_id, req).geometry_import_id

    def _download_forces(self, api, project_id: str, sim_id: str, run_id: str):
        s = self.sim
        res = s.SimulationRunsApi(api).get_simulation_run_results(project_id, sim_id, run_id, limit=100, page=1)
        items = [api.sanitize_for_serialization(x) for x in (res.embedded or [])]
        cand = [d for d in items if "FORCE" in (d.get("category") or "").upper() and (d.get("download") or {}).get("url")]
        if not cand:
            raise ValueError(f"no force result among {[(d.get('category'), d.get('name')) for d in items]}")
        txt = api.rest_client.GET(
            cand[0]["download"]["url"], headers={"X-API-KEY": api.configuration.api_key["X-API-KEY"]}
        ).data
        txt = txt.decode() if isinstance(txt, bytes) else txt
        return parse_forces(txt)

    def _fail(self, cid: str, why: str):
        c = self.st["cases"].pop(cid)
        out = {
            "converged": False,
            "solver_converged": False,
            "protocol": "simscale k-omega SST",
            "error": str(why)[:500],
            "wall_s": round(time.time() - c["t0"], 1),
        }
        Path(c["result_out"]).parent.mkdir(parents=True, exist_ok=True)
        Path(c["result_out"]).write_text(json.dumps(out, indent=2))
        self.st["done"][cid] = out

    def _advance(self, cid: str):
        s, c = self.sim, self.st["cases"][cid]
        if c["phase"] == "wait":
            if self._active_count() >= self.max_concurrent:
                return
            live = self._live_keys()
            if not live:
                raise RuntimeError("No live SimScale API keys remaining (all retired)")
            c["fp"] = min(live, key=lambda fp: self.st["keys"][fp]["runs"])
            c["phase"] = "step"

        api, P, box = self._account(c["fp"])

        if c["phase"] == "step":
            faces = FACE_RETRIES[c["attempt"]]
            step_path = Path(c["folder"]) / f"domain_{faces}.step"
            try:
                rep = SD.build_air_volume(Path(c["folder"]), step_path, faces=faces)
                if not rep["ok"]:
                    raise SD.GeometryError(f"STEP checks failed: {rep}")
            except SD.GeometryError as e:
                c.setdefault("tries", []).append(f"{faces}: {e}")
                if c["attempt"] + 1 < len(FACE_RETRIES):
                    c["attempt"] += 1
                    return
                return self._fail(cid, f"STEP build failed: {c['tries']}")
            c["wheels"] = rep["wheels"]
            c["import_id"] = self._upload_step(api, P, step_path, f"{cid}_try{c['attempt']}")
            c["project"] = P
            c["phase"] = "import"
            return

        if c["phase"] == "import":
            gi = s.GeometryImportsApi(api).get_geometry_import(P, c["import_id"])
            if gi.status in ("FAILED", "CANCELED"):
                c.setdefault("tries", []).append(f"{FACE_RETRIES[c['attempt']]}: import {gi.status}")
                if c["attempt"] + 1 < len(FACE_RETRIES):
                    c["attempt"] += 1
                    c["phase"] = "step"
                    return
                return self._fail(cid, f"SimScale import failed: {c['tries']}")
            if gi.status != "FINISHED":
                return
            sid, mo = ST.create_case(
                s, api, P, gi.geometry_id, cid, box, c["wheels"],
                fineness=self.fineness, box_mm=self.box_mm, iters=self.iters,
            )
            s.MeshOperationsApi(api).start_mesh_operation(P, mo, simulation_id=sid)
            c.update(geometry_id=gi.geometry_id, sim_id=sid, mesh_op=mo, phase="mesh")
            return

        if c["phase"] == "mesh":
            m_api, s_api = s.MeshOperationsApi(api), s.SimulationsApi(api)
            mo = m_api.get_mesh_operation(P, c["mesh_op"])
            if mo.status in ("FAILED", "CANCELED"):
                c.setdefault("tries", []).append(f"{FACE_RETRIES[c['attempt']]}: mesh {mo.status}")
                if c["attempt"] + 1 < len(FACE_RETRIES):
                    c["attempt"] += 1
                    c["phase"] = "step"
                    return
                return self._fail(cid, f"SimScale mesh failed: {c['tries']}")
            if mo.status != "FINISHED":
                return
            try:
                c["cells"] = s.MeshesApi(api).get_mesh(P, mo.mesh_id).number_of_cells
            except Exception:
                pass
            if os.environ.get("SIMSCALE_HOLD_RUNS"):
                return
            spec = s_api.get_simulation(P, c["sim_id"])
            spec.mesh_id = mo.mesh_id
            s_api.update_simulation(P, c["sim_id"], spec)
            chk = s_api.check_simulation_setup(P, c["sim_id"])
            errs = [getattr(e, "message", str(e)) for e in (chk.entries or []) if e.severity == "ERROR"]
            if errs:
                return self._fail(cid, f"setup check failed: {errs}")
            cost = None
            try:
                est = s_api.estimate_simulation_setup(P, c["sim_id"])
                cost = est.compute_resource.value if est.compute_resource is not None else None
            except s.ApiException as e:
                if e.status != 422:
                    raise
            if self.max_cost is not None and cost is not None and cost > self.max_cost:
                return self._fail(cid, f"cost estimate {cost} > max_cost {self.max_cost}")
            r_api = s.SimulationRunsApi(api)
            run = r_api.create_simulation_run(P, c["sim_id"], s.SimulationRun(name=f"{cid}_run"))
            r_api.start_simulation_run(P, c["sim_id"], run.run_id)
            self.st["keys"][c["fp"]]["runs"] += 1
            c.update(run_id=run.run_id, cost_estimate=cost, phase="run")
            return

        if c["phase"] == "run":
            r_api = s.SimulationRunsApi(api)
            run = r_api.get_simulation_run(P, c["sim_id"], c["run_id"])
            if run.status in ("FAILED", "CANCELED"):
                return self._fail(cid, f"SimScale run {run.status} at progress={run.progress}")
            if run.status != "FINISHED":
                c["progress"] = getattr(run, "progress", None)
                return
            Fx_half, Fz_half, info = self._download_forces(api, P, c["sim_id"], c["run_id"])
            if diverged_forces(Fx_half, Fz_half, info):
                c.setdefault("tries", []).append(f"{FACE_RETRIES[c['attempt']]}: diverged Fx={Fx_half:.3g}")
                if c["attempt"] + 1 < len(FACE_RETRIES):
                    c["attempt"] += 1
                    c["phase"] = "step"
                    return
                return self._fail(cid, f"diverged: {c['tries']}")
            # Write carhybrid-compatible result.json (half-car mN matching audit/run_case.py)
            out = {
                "converged": True,
                "solver_converged": True,
                "protocol": "simscale k-omega SST",
                "wall_s": round(time.time() - c["t0"], 1),
                "cells": c.get("cells"),
                "drag_mN": float(Fx_half * 1e3),
                "lift_mN": float(Fz_half * 1e3),
                "drag_block_se_mN": float(info.get("Fx_window_std", 0.0) * 1e3),
                "iterations_run": info.get("iters", self.iters),
                "simscale": {
                    "project": P,
                    "sim_id": c["sim_id"],
                    "run_id": c["run_id"],
                    "key_fp": c["fp"],
                    "cost_estimate": c.get("cost_estimate"),
                    **info,
                },
            }
            Path(c["result_out"]).parent.mkdir(parents=True, exist_ok=True)
            Path(c["result_out"]).write_text(json.dumps(out, indent=2))
            self.st["cases"].pop(cid)
            self.st["done"][cid] = out

    def tick(self) -> int:
        for cid in list(self.st["cases"]):
            try:
                self._advance(cid)
                if cid in self.st["cases"]:
                    self.st["cases"][cid].pop("last_error", None)
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"[:400]
                c = self.st["cases"].get(cid)
                if c is not None:
                    c["last_error"] = msg
                    st_code = getattr(e, "status", None)
                    if c.get("fp") and (st_code in (401, 402, 403) or any(w in msg.lower() for w in QUOTA_WORDS)):
                        self.st["keys"][c["fp"]]["retired"] = msg[:200]
                        c.update(fp=None, phase="wait", attempt=0)
            self._save()
        return len(self.st["cases"])

    def wait_all(self, poll_s: int = 30):
        while True:
            rem = self.tick()
            phases = {}
            for c in self.st["cases"].values():
                phases[c["phase"]] = phases.get(c["phase"], 0) + 1
            print(f"[simscale] done={len(self.st['done'])} remaining={rem} phases={phases}", flush=True)
            if rem == 0:
                break
            time.sleep(poll_s)


def main():
    ap = argparse.ArgumentParser(description="Parallel SimScale CFD runner for carhybrid")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("score-one", help="Score one built car evo folder and write result.json")
    p1.add_argument("evo_folder")
    p1.add_argument("result_out")
    p1.add_argument("--name", default=None)
    p1.add_argument("--fineness", type=float, default=6.0)
    p1.add_argument("--box-mm", type=float, default=1.5)
    p1.add_argument("--iters", type=int, default=1000)
    p1.add_argument("--poll", type=int, default=30)

    p2 = sub.add_parser("run-batch", help="Run a JSON manifest [{id, evo_folder, result_out}] in parallel")
    p2.add_argument("manifest")
    p2.add_argument("--state", default="simscale_state.json")
    p2.add_argument("--max-concurrent", type=int, default=10)
    p2.add_argument("--fineness", type=float, default=6.0)
    p2.add_argument("--box-mm", type=float, default=1.5)
    p2.add_argument("--iters", type=int, default=1000)
    p2.add_argument("--max-cost", type=float, default=None)
    p2.add_argument("--poll", type=int, default=30)

    a = ap.parse_args()
    if a.cmd == "score-one":
        cid = a.name or Path(a.evo_folder).parent.name
        r = SimScaleRunner(Path(a.result_out).with_suffix(".state.json"), a.fineness, a.box_mm, a.iters, max_concurrent=1)
        r.submit(cid, Path(a.evo_folder), Path(a.result_out))
        r.wait_all(poll_s=a.poll)
    elif a.cmd == "run-batch":
        items = json.loads(Path(a.manifest).read_text())
        r = SimScaleRunner(Path(a.state), a.fineness, a.box_mm, a.iters, a.max_concurrent, a.max_cost)
        for it in items:
            r.submit(it["id"], Path(it["evo_folder"]), Path(it["result_out"]))
        r.wait_all(poll_s=a.poll)


if __name__ == "__main__":
    main()
