#!/bin/bash
# GCP autonomous driver for Stage 3 Arch A (loop.py levelset polish on L2_best).
# Runs on 1x n2-highmem-64 Toronto spot (WORKERS=4 x SCORE_NP=16 = 64 vCPU, plus Docker DAFoam for grad).
# Preemption-safe: per-case GCS checkpoints + state_snapshot.tgz + MIG auto-resume + self-delete on completion/deadline.
set -uo pipefail

export CLOUD=gcp
RUN_ID=${RUN_ID:?RUN_ID}
ARM=${ARM:-HA_L2_best}
STORE=${STORE:?STORE}
PREFIX="$STORE/runs/$RUN_ID"
GCP_MIG=${GCP_MIG:-}
WORKERS=${WORKERS:-4}
SCORE_NP=${SCORE_NP:-16}
DEADLINE_EPOCH=${DEADLINE_EPOCH:-$(( $(date +%s) + 28 * 3600 ))}
MAX_LAUNCHES=${MAX_LAUNCHES:-10}

W=/opt/ch
REPO="$W/repo"
ADJ_BASE="$W/adj_base"
SLOTS_DIR="$W/slots"
VENV_DIR="$W/venv"
export PATH="$VENV_DIR/bin:/usr/local/bin:/snap/bin:$PATH"

. "$REPO/carhybrid/cloud/store.sh"
say() { echo "[s3-loop $(date -u +%FT%TZ)] $*"; }

# ------------------------------------------------------------------ Helpers
push_status() {
  [ -f "$W/status.json" ] && store_cp "$W/status.json" "$PREFIX/status.json" 2>/dev/null || true
  [ -f "$W/instance.log" ] && store_cp "$W/instance.log" "$PREFIX/instance.log" 2>/dev/null || true
}

save_state_snapshot() {
  (
    cd "$REPO" && tar -czf "$W/state_snapshot.tgz" \
      carhybrid/loop -C "$W" status.json 2>/dev/null || true
  )
  [ -f "$W/state_snapshot.tgz" ] && store_cp "$W/state_snapshot.tgz" "$PREFIX/state_snapshot.tgz" 2>/dev/null || true
}

delete_self_mig() {
  local project zone region
  project=$(curl -sf -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/project/project-id || true)
  zone=$(curl -sf -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/instance/zone | awk -F/ '{print $NF}' || true)
  region=${zone%-*}
  [ -n "$GCP_MIG" ] && [ -n "$project" ] && [ -n "$region" ] || return 0
  say "deleting MIG $GCP_MIG (region=$region) and template $GCP_MIG"
  gcloud compute instance-groups managed delete "$GCP_MIG" --region "$region" --project "$project" --quiet >/dev/null 2>&1 || true
  gcloud compute instance-templates delete "$GCP_MIG" --project "$project" --quiet >/dev/null 2>&1 || true
}

finish() {
  local msg=$1
  say "FINISH: $msg"
  printf '%s\n' "$msg" > "$W/DONE"
  save_state_snapshot
  store_cp "$W/DONE" "$PREFIX/DONE" 2>/dev/null || true
  push_status
  delete_self_mig
  shutdown -h now || true
  exit 0
}

update_status() {
  python3 - "$W/status.json" "$1" "$2" <<'PY'
import json, sys, time
p, stage, detail = sys.argv[1:4]
try:
    s = json.load(open(p))
except Exception:
    s = {}
s.update(stage=stage, detail=detail, updated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
json.dump(s, open(p, "w"), indent=1)
PY
}

# Launch counter guard
LAUNCHES=0
if store_exists "$PREFIX/launches.txt"; then
  LAUNCHES=$(store_cat "$PREFIX/launches.txt" 2>/dev/null || echo 0)
fi
LAUNCHES=$((LAUNCHES + 1))
printf '%s\n' "$LAUNCHES" > "$W/launches.txt"
store_cp "$W/launches.txt" "$PREFIX/launches.txt" 2>/dev/null || true
say "boot #$LAUNCHES / $MAX_LAUNCHES (ARM=$ARM, WORKERS=$WORKERS, SCORE_NP=$SCORE_NP)"
if [ "$LAUNCHES" -gt "$MAX_LAUNCHES" ]; then
  finish "aborted: exceeded MAX_LAUNCHES=$MAX_LAUNCHES"
fi

# Background heartbeat + deadline + preemption watcher
(
  while :; do
    sleep 60
    push_status
    if [ "$(date +%s)" -ge "$DEADLINE_EPOCH" ]; then
      say "DEADLINE REACHED: stopping cleanly"
      save_state_snapshot
      finish "deadline: stopped at $(date -u +%FT%TZ)"
    fi
    PRE=$(curl -sf -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/instance/preempted 2>/dev/null || echo FALSE)
    if [ "$PRE" = "TRUE" ]; then
      say "PREEMPTION DETECTED: saving snapshot"
      save_state_snapshot
      push_status
      exit 0
    fi
  done
) &
WATCH_PID=$!
trap 'kill $WATCH_PID 2>/dev/null || true' EXIT

# ------------------------------------------------------------------ 1. One-time machine setup (OpenFOAM + Docker DAFoam)
cd "$REPO" || finish "failed: missing $REPO"
update_status setup "installing python 3.11, openfoam v2412, docker + dafoam v5.1.1"
push_status

PY_DEPS=$(python3 -c '
import re
t = open(".github/workflows/carhybrid.yml").read()
print(re.search(r"^\s*PY_DEPS:\s*(.+)$", t, re.M).group(1).strip())
')

export DEBIAN_FRONTEND=noninteractive
if [ ! -f "$VENV_DIR/bin/activate" ] || [ ! -f /usr/lib/openfoam/openfoam2412/etc/bashrc ] || ! command -v docker >/dev/null 2>&1; then
  for i in 1 2 3 4 5 6; do timeout 300 apt-get update -q && break; sleep 20; done
  for i in 1 2 3 4; do
    apt-get install -y -q git curl ca-certificates time docker.io libopengl0 libglu1-mesa libegl1 libgl1 libgomp1 libxkbcommon0 && break
    sleep 30
  done
  systemctl start docker || true
  command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh || finish "failed: uv"
  uv python install 3.11 && uv venv -q --allow-existing -p 3.11 "$VENV_DIR" || finish "failed: python 3.11"
  . "$VENV_DIR/bin/activate"
  # shellcheck disable=SC2086
  uv pip install -q $PY_DEPS || finish "failed: python deps"
  rm -rf "$ADJ_BASE" && cp -r vendor/adjoint "$ADJ_BASE"
  OF_DEBS="$W/ofdebs" bash "$ADJ_BASE/.github/scripts/install_openfoam.sh" || finish "failed: OpenFOAM"
  for i in 1 2 3; do docker pull -q dafoam/opt-packages:v5.1.1 && break; sleep 30; done
else
  . "$VENV_DIR/bin/activate"
  systemctl start docker || true
  [ -d "$ADJ_BASE" ] || cp -r vendor/adjoint "$ADJ_BASE"
fi

python seedhybrid/patch_adj.py "$ADJ_BASE" || finish "failed: patch_adj"
python carhybrid/patch_mesh.py "$ADJ_BASE" || finish "failed: patch_mesh"
python carhybrid/patch_daf.py "$ADJ_BASE" || finish "failed: patch_daf"
rm -rf "$REPO/adj" && cp -a "$ADJ_BASE" "$REPO/adj"

set +u
. /usr/lib/openfoam/openfoam2412/etc/bashrc
set -u
export OMPI_MCA_rmaps_base_oversubscribe=1 OMPI_MCA_hwloc_base_use_hwthreads_as_cpus=1
export OMPI_ALLOW_RUN_AS_ROOT=1 OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1
export REPO ADJ_BASE SLOTS_DIR SCORE_NP

DOMAIN_JSON=$(python3 -c 'import json; print(json.dumps(json.load(open("carhybrid/request.json"))["domain_m"]))')
DEFAULT_BGDIV=$(python3 -c 'import json; print(json.load(open("carhybrid/request.json"))["bg_div"])')
export DOMAIN_JSON DEFAULT_BGDIV

say "setup complete: $(python --version 2>&1), OpenFOAM v2412, Docker DAFoam ready"
rm -rf "$SLOTS_DIR" && mkdir -p "$SLOTS_DIR"

# Restore snapshot on preemption resume
if store_exists "$PREFIX/state_snapshot.tgz"; then
  say "restoring state_snapshot.tgz from GCS"
  store_cp "$PREFIX/state_snapshot.tgz" "$W/state_snapshot.tgz"
  tar -xzf "$W/state_snapshot.tgz" -C "$REPO" 2>/dev/null || true
  [ -f "$REPO/status.json" ] && mv "$REPO/status.json" "$W/status.json"
fi

# ------------------------------------------------------------------ 2. Parallel batch runner with per-case GCS checkpoints
run_batch() {
  local batch=$1
  local workers=${2:-$WORKERS}
  say "=== RUN BATCH $batch (workers=$workers, SCORE_NP=$SCORE_NP) ==="
  update_status "batch:$batch" "workers=$workers"
  push_status
  python3 - "$batch" "$workers" "$REPO" "$PREFIX" "$W/status.json" <<'PY'
import concurrent.futures, json, queue, subprocess, sys, threading, time
from pathlib import Path

batch, workers, repo, prefix, status_p = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], Path(sys.argv[5])
cases = json.loads((repo / f"carhybrid/loop/batches/{batch}.json").read_text())
print(f"[pool {batch}] {len(cases)} cases, workers={workers}", flush=True)
slots = queue.Queue()
for i in range(workers):
    slots.put(i)
lock = threading.Lock()
done_cnt = 0
active = {}

def update_batch_status():
    with lock:
        try:
            s = json.loads(status_p.read_text())
        except Exception:
            s = {"batches": {}}
        s.setdefault("batches", {})[batch] = {
            "total": len(cases), "done": done_cnt, "active": dict(active),
            "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        status_p.write_text(json.dumps(s, indent=1))

def gcs_exists(url):
    return subprocess.run(["gcloud", "storage", "ls", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

def run_one(c):
    global done_cnt
    name = c["name"]
    out_dir = repo / "carhybrid/results" / batch / name
    ckpt_url = f"{prefix}/cases/{batch}/{name}.tgz"
    if (out_dir / ".case_done").exists():
        with lock:
            done_cnt += 1
        update_batch_status()
        return
    if gcs_exists(ckpt_url):
        out_dir.mkdir(parents=True, exist_ok=True)
        tgz = out_dir.parent / f"{name}.tgz"
        if subprocess.run(["gcloud", "storage", "cp", "--quiet", ckpt_url, str(tgz)]).returncode == 0:
            subprocess.run(["tar", "-xzf", str(tgz), "-C", str(out_dir.parent)], check=False)
            tgz.unlink(missing_ok=True)
            if (out_dir / ".case_done").exists():
                print(f"[pool {batch}] restored {name} from GCS", flush=True)
                with lock:
                    done_cnt += 1
                update_batch_status()
                return
    slot = slots.get()
    with lock:
        active[name] = {"slot": slot, "started": time.strftime("%H:%M:%SZ", time.gmtime())}
    update_batch_status()
    try:
        cj = repo / "carhybrid/results" / batch / f"{name}_case_input.json"
        cj.parent.mkdir(parents=True, exist_ok=True)
        cj.write_text(json.dumps(c, indent=1))
        rc = subprocess.run(["bash", str(repo / "carhybrid/cloud/gcp/stage3_loop_case.sh"), batch, str(cj), str(slot)]).returncode
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / ".case_done").write_text(f"rc={rc}\n")
        tgz = out_dir.parent / f"{name}.tgz"
        subprocess.run([
            "tar", "-czf", str(tgz), "-C", str(out_dir.parent),
            "--exclude=*.stl", "--exclude=*.vtu", "--exclude=*.vtk", name,
        ], check=False)
        subprocess.run(["gcloud", "storage", "cp", "--quiet", str(tgz), ckpt_url], check=False)
        tgz.unlink(missing_ok=True)
    finally:
        with lock:
            active.pop(name, None)
            done_cnt += 1
        update_batch_status()
        slots.put(slot)

with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
    futs = [ex.submit(run_one, c) for c in cases]
    for fut in concurrent.futures.as_completed(futs):
        fut.result()
print(f"[pool {batch}] ALL {len(cases)} CASES FINISHED", flush=True)
PY
  push_status
}

# ------------------------------------------------------------------ 3. Loop.py stage machine
while :; do
  STATUS=$(python3 -c "import json; a=json.load(open('carhybrid/loop/${ARM}.json')); print(a.get('status') or '')")
  STAGE=$(python3 -c "import json; a=json.load(open('carhybrid/loop/${ARM}.json')); print(a.get('stage') or '')")
  BATCH=$(python3 -c "import json; a=json.load(open('carhybrid/loop/${ARM}.json')); print(a.get('pending') or '')")
  ITER=$(python3 -c "import json; a=json.load(open('carhybrid/loop/${ARM}.json')); print(a.get('i'))")
  say "$ARM state: status=$STATUS iter=$ITER stage=$STAGE pending=$BATCH"
  [ "$STATUS" = "active" ] && [ -n "$BATCH" ] || break

  W_NOW=$WORKERS
  [ "$STAGE" = "grad" ] && W_NOW=1
  run_batch "$BATCH" "$W_NOW"

  set +e
  python carhybrid/loop.py advance "carhybrid/results/$BATCH" "gcp_${RUN_ID}" --arm "$ARM" 2>&1 | tee "$W/loop_adv_${BATCH}.log"
  ARC=${PIPESTATUS[0]}
  set -e
  say "$ARM advance($BATCH) rc=$ARC"
  save_state_snapshot
  if [ "$ARC" -eq 3 ]; then
    break
  elif [ "$ARC" -ne 0 ]; then
    finish "failed: $ARM advance($BATCH) rc=$ARC"
  fi
done

# ------------------------------------------------------------------ 4. Package final results & stop
mkdir -p "$W/bundle"
cp "$W"/loop_adv_*.log "$W/status.json" "$W/bundle/" 2>/dev/null || true
(
  cd "$REPO" && tar -czf "$W/stage3_loop_results.tgz" \
    --exclude='*.stl' --exclude='*.vtu' --exclude='*.vtk' --exclude='*_case_input.json' \
    carhybrid/loop carhybrid/results -C "$W" bundle
)
store_cp "$W/stage3_loop_results.tgz" "$PREFIX/stage3_loop_results.tgz"
say "uploaded stage3_loop_results.tgz ($(du -h "$W/stage3_loop_results.tgz" | cut -f1))"

finish "done: Stage 3 Arch A ($ARM) complete"
