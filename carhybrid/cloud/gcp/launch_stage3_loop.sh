#!/bin/bash
# Launch Stage 3 Arch A (loop.py levelset polish on L2_best) on GCP Toronto spot
# (1x n2-highmem-64, WORKERS=4 x SCORE_NP=16, SPOT-ONLY, DISK_GB=240, MAX_HOURS=28).
set -euo pipefail

ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"
CONF=${CONF:-$HOME/.config/carhybrid/gcp.env}
[ -f "$CONF" ] || { echo "no $CONF"; exit 1; }
. "$CONF"

STORE="gs://$BUCKET"
. carhybrid/cloud/store.sh
say() { echo "[launch_s3_loop] $*"; }

ARM=${ARM:-HA_L2_best}
RUN_ID=${RESUME:-${RUN_ID:-s3loop_$(date -u +%Y%m%d_%H%M%S)}}
PREFIX="$STORE/runs/$RUN_ID"
T=${TYPE:-n2-highmem-64}
REGIONS=${REGIONS:-northamerica-northeast2,asia-south2,europe-west8}
ONDEMAND_REGIONS=""   # SPOT-ONLY lock
WORKERS=${WORKERS:-4}
SCORE_NP=${SCORE_NP:-16}
MAX_HOURS=${MAX_HOURS:-28}
MAX_LAUNCHES=${MAX_LAUNCHES:-10}
DISK=${DISK_GB:-240}
START_WAIT_S=${START_WAIT_S:-300}
DEADLINE_EPOCH=$(( $(date +%s) + MAX_HOURS * 3600 ))

git cat-file -e "HEAD:carhybrid/loop/${ARM}.json" 2>/dev/null || { say "ERROR: carhybrid/loop/${ARM}.json missing in HEAD"; exit 1; }

WORKD=$(mktemp -d)
trap 'rm -rf "$WORKD"' EXIT

mkdir -p "$WORKD/repo"
git archive HEAD | tar -x -C "$WORKD/repo" --exclude="carhybrid/results" --exclude="audit/results"
mkdir -p "$WORKD/repo/carhybrid/results"
tar -czf "$WORKD/code.tgz" -C "$WORKD" repo
say "packaged HEAD $(git rev-parse --short HEAD) -> code.tgz ($(du -h "$WORKD/code.tgz" | cut -f1))"

NAME=$(echo "ch-$RUN_ID" | tr 'A-Z_' 'a-z-' | tr -cd 'a-z0-9-' | cut -c1-63 | sed 's/-$//')

cat > "$WORKD/startup.sh" <<EOF
#!/bin/bash
exec > /var/log/carhybrid-boot.log 2>&1
set -x
export CLOUD=gcp STORE=$STORE RUN_ID=$RUN_ID ARM=$ARM BUCKET=$BUCKET WORKERS=$WORKERS SCORE_NP=$SCORE_NP \\
       GCP_MIG=$NAME DEADLINE_EPOCH=$DEADLINE_EPOCH MAX_LAUNCHES=$MAX_LAUNCHES \\
       PATH=\$PATH:/snap/bin:/usr/local/bin
command -v gcloud || snap install google-cloud-cli --classic
mkdir -p /opt/ch && cd /opt/ch
if ! { gcloud storage cp --quiet $PREFIX/code.tgz code.tgz && tar -xzf code.tgz; }; then
  gcloud storage cp --quiet /var/log/carhybrid-boot.log $PREFIX/boot.log 2>/dev/null || true
  shutdown -h now; exit 1
fi
nohup bash /opt/ch/repo/carhybrid/cloud/gcp/stage3_loop_run.sh > /opt/ch/instance.log 2>&1 &
EOF

# Guard 1: no active carhybrid VMs
ACTIVE_CH=$(gcloud compute instances list --project "$PROJECT" --filter="name~^ch-" --format='value(name)' 2>/dev/null | grep -c . || true)
[ "$ACTIVE_CH" -eq 0 ] || { say "ERROR: $ACTIVE_CH active ch-* VM(s) already running"; exit 1; }

# Guard 2: >= 64 vCPUs free
FREE_VCPUS=$(gcloud compute project-info describe --project "$PROJECT" --format="json(quotas)" | python3 -c '
import json, sys
for q in json.load(sys.stdin)["quotas"]:
    if q["metric"] == "CPUS_ALL_REGIONS":
        print(int(q["limit"] - q["usage"])); break
')
[ "${FREE_VCPUS:-0}" -ge 64 ] || { say "ERROR: only ${FREE_VCPUS:-0} free vCPUs"; exit 1; }

store_cp "$WORKD/code.tgz" "$PREFIX/code.tgz"
store_rm "$PREFIX/DONE" 2>/dev/null || true

gcloud compute instance-templates describe "$NAME" --project "$PROJECT" >/dev/null 2>&1 && \
  gcloud compute instance-templates delete "$NAME" --project "$PROJECT" --quiet
gcloud compute instance-templates create "$NAME" --project "$PROJECT" --machine-type "$T" \
  --provisioning-model=SPOT --instance-termination-action=STOP \
  --service-account "$SA_EMAIL" --scopes cloud-platform \
  --network-interface "network=$NETWORK,network-tier=PREMIUM" \
  --image-family ubuntu-2404-lts-amd64 --image-project ubuntu-os-cloud \
  --boot-disk-size "${DISK}GB" --boot-disk-type pd-ssd \
  --metadata-from-file "startup-script=$WORKD/startup.sh" \
  --labels "carhybrid=stage3-loop,run=$RUN_ID" --quiet >/dev/null

IFS=, read -ra RLIST <<< "$REGIONS"
for reg in "${RLIST[@]}"; do
  say "launching spot MIG $NAME in $reg ($T, WORKERS=$WORKERS, SCORE_NP=$SCORE_NP, MAX_HOURS=$MAX_HOURS)"
  gcloud compute instance-groups managed create "$NAME" --project "$PROJECT" --region "$reg" \
    --template "$NAME" --size 1 --quiet >/dev/null || continue
  t0=$(date +%s)
  while [ $(( $(date +%s) - t0 )) -lt "$START_WAIT_S" ]; do
    st=$(gcloud compute instances list --project "$PROJECT" --filter="name~^$NAME" --format='value(status)' | head -1)
    if [ "$st" = "RUNNING" ]; then
      say "RUNNING in $reg! Monitor: gcloud storage cat $PREFIX/status.json"
      echo "RUN_ID=$RUN_ID"
      echo "PREFIX=$PREFIX"
      echo "MIG=$NAME"
      echo "REGION=$reg"
      exit 0
    fi
    sleep 10
  done
  say "no spot capacity in $reg within ${START_WAIT_S}s; cleaning up"
  gcloud compute instance-groups managed delete "$NAME" --project "$PROJECT" --region "$reg" --quiet >/dev/null 2>&1 || true
done
gcloud compute instance-templates delete "$NAME" --project "$PROJECT" --quiet >/dev/null 2>&1 || true
say "ERROR: no spot capacity in $REGIONS"
exit 1
