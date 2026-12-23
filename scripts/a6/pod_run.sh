#!/usr/bin/env bash
# A6 Phase 2 runner (LOCAL, Git Bash). Do NOT run before the orchestrator's GO.
#   bash scripts/a6/pod_run.sh             # full run: create pod -> train/eval/predict -> fetch -> delete
#   DRY_RUN=1 bash scripts/a6/pod_run.sh   # everything up to pod creation (bundle, checks, plan); creates nothing
# Flow: privacy-checked bundle -> create pod (GPU fallback list) -> EXIT/INT/TERM trap deletes it -> dead-man switch
#   on the pod (self-delete at the hard deadline) -> upload (sha256-checked) -> scripts/a6/pod/run_pod.sh under nohup
#   -> poll -> fetch results (sha256-checked) -> delete pod -> confirm with `runpodctl pod list` that none is left.
# Run it in the FOREGROUND, or as the backgrounded command itself; never `bash pod_run.sh &` inside a shell that is
# already backgrounded (an orphaned runner cannot delete its pod). The dead-man switch bounds the damage anyway.
# Secrets: only RUNPOD_API_KEY is read from the secrets file, never printed or logged; HF_TOKEN is never loaded
# (both encoders are public).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
export PATH="${RUNPODCTL_DIR:-$HOME/bin}:$PATH" PYTHONUTF8=1 PYTHONIOENCODING=utf-8
PYL="$ROOT/.venv/Scripts/python.exe"
SECRETS="${A6_SECRETS:?set A6_SECRETS to the file that holds RUNPOD_API_KEY}"
IMAGE="${IMAGE:-runpod/pytorch:1.0.3-cu1281-torch291-ubuntu2404}"
# cloud|gpu-id, tried in order. Secure first (public SSH port guaranteed), cheapest expected total cost first.
GPU_PLAN="${GPU_PLAN:-SECURE|NVIDIA RTX 4000 Ada Generation;SECURE|NVIDIA GeForce RTX 3090;SECURE|NVIDIA A40;SECURE|NVIDIA L4;SECURE|NVIDIA RTX A6000;SECURE|NVIDIA GeForce RTX 4090;COMMUNITY|NVIDIA GeForce RTX 4090;COMMUNITY|NVIDIA GeForce RTX 3090}"
BUDGET_USD="${BUDGET_USD:-2.40}"         # hard cap for this run (orchestrator limit 2.50)
HARD_MAX_MIN="${HARD_MAX_MIN:-120}"      # never keep a pod longer than this
FETCH_RESERVE_MIN="${FETCH_RESERVE_MIN:-12}"
MIN_BALANCE_USD="${MIN_BALANCE_USD:-3.00}"
SSH_WAIT_MIN_SECURE="${SSH_WAIT_MIN_SECURE:-10}"
SSH_WAIT_MIN_COMMUNITY="${SSH_WAIT_MIN_COMMUNITY:-6}"
DRY_RUN="${DRY_RUN:-0}"
SSH_KEY="$HOME/.ssh/id_ed25519"
TS="$(date +%Y%m%d-%H%M%S)"
NAME="finpulse-a6-$TS"
OUT="$ROOT/models/a6/$TS"
BUNDLE="$ROOT/data/processed/labeling/a6_upload_$TS"
mkdir -p "$OUT/logs"
exec > >(tee -a "$OUT/runner.log") 2>&1

POD_ID=""; COST_HR=""; GPU_USED=""; CLOUD_USED=""; H=""; P=""; CREATED_AT=0; SPENT_PRIOR=0
JOB_STATUS="not started"; DEADMAN="not armed"; MAX_MIN=0; BAL_BEFORE=""
SSHO=(); SCPO=()

say() { echo "[$(date +%H:%M:%S)] $*"; }
jget() {  # jget FILE PY_EXPR (d = parsed JSON) -> value or empty
  "$PYL" -I -X utf8 - "$1" "$2" <<'PY' | tr -d '\r'
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    v = eval(sys.argv[2], {"d": d})
    print("" if v is None else v)
except Exception:
    print("")
PY
}
calc() { "$PYL" -I -c "import math; print($1)" | tr -d '\r'; }
balance() { runpodctl user -o json 2>/dev/null | "$PYL" -I -c \
  "import json,sys; print(round(float(json.load(sys.stdin).get('clientBalance', 0)), 4))" 2>/dev/null | tr -d '\r' || true; }
remote() { ssh "${SSHO[@]}" "root@$H" "$@"; }
delete_pod() { local id="$1" i; for i in 1 2 3; do runpodctl pod delete "$id" >/dev/null 2>&1 && return 0; sleep 5; done; return 1; }
our_pods() { runpodctl pod list -a -o json > "$OUT/logs/pod_list.json" 2>/dev/null || true
  jget "$OUT/logs/pod_list.json" "' '.join(p['id'] for p in d if str(p.get('name', '')).startswith('$NAME'))"; }

write_run_info() {
  "$PYL" -I -X utf8 - "$OUT/RUN_INFO.json" <<PY
import json, sys, time
info = {"name": "$NAME", "pod_id": "$POD_ID", "gpu": "$GPU_USED", "cloud": "$CLOUD_USED", "cost_per_hr": "$COST_HR",
        "uptime_s": "${UPTIME:-}", "est_cost_usd": "${EST_COST:-}", "spent_on_failed_attempts_usd": "$SPENT_PRIOR",
        "balance_before": "$BAL_BEFORE", "balance_after": "${BAL_AFTER:-}", "max_minutes": "$MAX_MIN",
        "deadman": "$DEADMAN", "job_status": "$JOB_STATUS", "pods_left_ours": "${LEFT:-}",
        "pods_listed_after": "${NPODS:-}", "image": "$IMAGE", "dry_run": "$DRY_RUN",
        "written": time.strftime("%Y-%m-%dT%H:%M:%S")}
json.dump(info, open(sys.argv[1], "w", encoding="utf-8"), indent=1)
PY
}

cleanup() {
  local rc=$?
  set +e
  trap - EXIT INT TERM HUP
  if [ -n "$POD_ID" ]; then
    runpodctl pod get "$POD_ID" -o json > "$OUT/logs/pod_final.json" 2>/dev/null
    UPTIME="$(jget "$OUT/logs/pod_final.json" "d.get('uptimeSeconds') or ''")"
    [ -n "$UPTIME" ] || UPTIME=$(( $(date +%s) - CREATED_AT ))
    EST_COST="$(calc "round($UPTIME / 3600 * ${COST_HR:-0} + $SPENT_PRIOR, 3)")"
    say "deleting pod $POD_ID (uptime ${UPTIME}s, est. \$${EST_COST})"
    delete_pod "$POD_ID" || say "WARNING: delete call failed for $POD_ID; retrying via sweep"
  fi
  if [ "$DRY_RUN" != "1" ]; then
    for i in 1 2 3 4 5 6; do
      LEFT="$(our_pods)"
      [ -z "$LEFT" ] && break
      say "still listed: $LEFT -> deleting"
      for id in $LEFT; do delete_pod "$id"; done
      sleep 10
    done
    runpodctl pod list -o json > "$OUT/logs/pod_list_final.json" 2>/dev/null
    NPODS="$(jget "$OUT/logs/pod_list_final.json" "len(d)")"
    say "runpodctl pod list: ${NPODS:-?} pod(s) on the account; ours left: ${LEFT:-none}"
    BAL_AFTER="$(balance)"
    say "balance before \$$BAL_BEFORE -> after \$$BAL_AFTER (billing can lag a few minutes)"
  fi
  if [ "${KEEP_BUNDLE:-0}" != "1" ]; then rm -rf "$BUNDLE" "$OUT/upload.tar"; fi  # masked text: do not leave it around
  write_run_info
  say "runner exit rc=$rc; results in $OUT"
  exit $rc
}
trap cleanup EXIT
trap 'say "interrupted"; exit 130' INT TERM HUP

# ---------------------------------------------------------------------------------------------- 0. pre-checks
command -v runpodctl >/dev/null || { say "ERROR: runpodctl not on PATH"; exit 1; }
[ -f "$SECRETS" ] || { say "ERROR: secrets file missing"; exit 1; }
RUNPOD_API_KEY="$(grep -E '^RUNPOD_API_KEY=' "$SECRETS" | head -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"//' -e 's/"$//')"
export RUNPOD_API_KEY
[ -n "$RUNPOD_API_KEY" ] || { say "ERROR: RUNPOD_API_KEY empty"; exit 1; }
BAL_BEFORE="$(balance)"
[ -n "$BAL_BEFORE" ] || { say "ERROR: cannot read the RunPod balance (key valid?)"; exit 1; }
say "balance \$$BAL_BEFORE; budget cap \$$BUDGET_USD; hard max ${HARD_MAX_MIN} min"
[ "$(calc "int($BAL_BEFORE >= $MIN_BALANCE_USD)")" = "1" ] || { say "ERROR: balance below \$$MIN_BALANCE_USD"; exit 1; }
runpodctl pod list -o json > "$OUT/logs/pod_list_start.json" 2>/dev/null || true
EXISTING="$(jget "$OUT/logs/pod_list_start.json" "' '.join(p['id'] for p in d if str(p.get('name', '')).startswith('finpulse-a6'))")"
[ -z "$EXISTING" ] || { say "ERROR: finpulse-a6 pods already exist ($EXISTING); delete them first"; exit 1; }
say "pods on the account now: $(jget "$OUT/logs/pod_list_start.json" "len(d)")"

# ---------------------------------------------------------------------------------------------- 1. bundle
say "building the privacy-checked bundle"
"$PYL" -I -X utf8 "$HERE/prepare_data.py" --out "$BUNDLE"
[ "$(jget "$BUNDLE/manifest.json" "int(all(d['privacy_checks'].values()) and d['files']['labeled.parquet']['rows'] == 4850)")" = "1" ] \
  || { say "ERROR: manifest privacy checks failed"; exit 1; }
"$PYL" -I -X utf8 - "$ROOT" "$BUNDLE" "$OUT/upload.tar" <<'PY'
import sys, tarfile
from pathlib import Path
root, bundle, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
files = [f"scripts/a6/{n}" for n in ("common.py", "train.py", "predict.py", "aggregate.py", "zeroshot.py",
                                     "preflight.py", "pod/run_pod.sh", "pod/requirements.txt")]
files += ["scripts/jeb_infer.py", "scripts/zeroshot_baseline.py"]
with tarfile.open(out, "w") as t:
    for f in files:
        t.add(root / f, arcname=f)
    for f in ("labeled.parquet", "infer.parquet", "label_schema.json", "manifest.json"):
        t.add(bundle / f, arcname=f"data/{f}")
print(f"upload.tar: {len(files) + 4} files, {Path(out).stat().st_size / 1e6:.1f} MB")
PY
cp "$BUNDLE/manifest.json" "$OUT/logs/bundle_manifest.json"

# ---------------------------------------------------------------------------------------------- 2. plan
runpodctl gpu list -o json > "$OUT/logs/gpu_list.json" 2>/dev/null || true
say "GPU plan (in order; price from 'gpu list'; max minutes under the \$$BUDGET_USD cap):"
IFS=';' read -ra PLAN <<< "$GPU_PLAN"
for entry in "${PLAN[@]}"; do
  ct="${entry%%|*}"; g="${entry#*|}"
  key=$([ "$ct" = SECURE ] && echo securePricePerHr || echo communityPricePerHr)
  price="$(jget "$OUT/logs/gpu_list.json" "next((x.get('$key') for x in d if x.get('gpuId') == '$g'), None)")"
  mm=""; [ -n "$price" ] && mm="$(calc "min($HARD_MAX_MIN, int($BUDGET_USD / $price * 60))")"
  say "   $ct  $g  \$${price:-n/a}/h  max ${mm:-?} min"
done
if [ "$DRY_RUN" = "1" ]; then JOB_STATUS="dry run (no pod)"; say "DRY_RUN=1: stopping before pod creation"; exit 0; fi

# ---------------------------------------------------------------------------------------------- 3. pod
[ -f "$SSH_KEY" ] || ssh-keygen -t ed25519 -N "" -f "$SSH_KEY" >/dev/null
runpodctl ssh add-key --key-file "$SSH_KEY.pub" >/dev/null 2>&1 || true

wait_ssh() {  # wait_ssh MINUTES -> 0 when sshd answers
  local deadline=$(( $(date +%s) + $1 * 60 ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    runpodctl pod get "$POD_ID" -o json > "$OUT/logs/pod_get.json" 2>/dev/null || true
    H="$(jget "$OUT/logs/pod_get.json" "(d.get('ssh') or {}).get('ip', '')")"
    P="$(jget "$OUT/logs/pod_get.json" "(d.get('ssh') or {}).get('port', '')")"
    if [ -n "$H" ] && [ -n "$P" ]; then
      SSHO=(-i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$OUT/logs/known_hosts"
            -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=10 -o BatchMode=yes -p "$P")
      SCPO=(-i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$OUT/logs/known_hosts"
            -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=10 -o BatchMode=yes -P "$P")
      remote true 2>/dev/null && return 0
    fi
    sleep 10
  done
  return 1
}

for entry in "${PLAN[@]}"; do
  ct="${entry%%|*}"; g="${entry#*|}"
  say "creating pod: $ct / $g"
  # No --volume-mount-path: /workspace is the default, and Git Bash (MSYS) rewrites a leading-slash argument to a
  # native .exe into "C:/Program Files/Git/workspace" (first GO attempt, 06:43; rejected by the API, no pod made).
  runpodctl pod create --name "$NAME" --image "$IMAGE" --gpu-id "$g" --cloud-type "$ct" --gpu-count 1 \
    --container-disk-in-gb 30 --volume-in-gb 20 --ports "22/tcp" \
    --min-cuda-version 12.8 -o json > "$OUT/logs/pod_create.json" 2> "$OUT/logs/pod_create.err" || true
  POD_ID="$(jget "$OUT/logs/pod_create.json" "d.get('id', '')")"
  if [ -z "$POD_ID" ]; then
    say "   not available: $(cat "$OUT/logs/pod_create.err" "$OUT/logs/pod_create.json" | head -c 160 | tr '\n' ' ')"
    ORPHANS="$(our_pods)"  # a create whose reply we could not parse may still have made a pod: never leave it billing
    for id in $ORPHANS; do say "   deleting unparsed-create pod $id"; delete_pod "$id" || true; done
    continue
  fi
  CREATED_AT=$(date +%s)
  COST_HR="$(jget "$OUT/logs/pod_create.json" "d.get('costPerHr', '')")"
  say "   pod $POD_ID created at \$$COST_HR/h; waiting for ssh"
  wl=$SSH_WAIT_MIN_SECURE; [ "$ct" = COMMUNITY ] && wl=$SSH_WAIT_MIN_COMMUNITY
  if wait_ssh "$wl"; then GPU_USED="$g"; CLOUD_USED="$ct"; break; fi
  say "   ssh never came up within ${wl} min: deleting $POD_ID, trying the next option"
  SPENT_PRIOR="$(calc "round($SPENT_PRIOR + ($(date +%s) - $CREATED_AT) / 3600 * ${COST_HR:-0.9}, 4)")"
  delete_pod "$POD_ID"; POD_ID=""
done
[ -n "$POD_ID" ] || { say "ERROR: no GPU option produced a reachable pod"; exit 1; }
[ -n "$COST_HR" ] || COST_HR=0.89   # unknown price: budget as if it were the dearest allowed option
MAX_MIN="$(calc "max(15, min($HARD_MAX_MIN, int(($BUDGET_USD - $SPENT_PRIOR) / $COST_HR * 60)))")"
say "pod $POD_ID ready ($CLOUD_USED $GPU_USED, \$$COST_HR/h); hard limit ${MAX_MIN} min from creation"

# dead-man switch: the pod deletes itself (pod-scoped RUNPOD_API_KEY/RUNPOD_POD_ID from PID 1's environment)
DEADMAN_S=$(( (MAX_MIN + 3) * 60 - ($(date +%s) - CREATED_AT) ))
DEADMAN="$(remote "bash -s -- $DEADMAN_S" <<'EOS' 2>/dev/null | tail -1 | tr -d '\r' || true
cat > /root/a6_deadman.sh <<'EOF2'
#!/usr/bin/env bash
sleep "$1"
E=/proc/1/environ
PODID=$(tr '\0' '\n' < "$E" | sed -n 's/^RUNPOD_POD_ID=//p')
KEY=$(tr '\0' '\n' < "$E" | sed -n 's/^RUNPOD_API_KEY=//p')
export RUNPOD_API_KEY="$KEY"
runpodctl pod delete "$PODID" >/dev/null 2>&1 || runpodctl remove pod "$PODID" >/dev/null 2>&1 \
  || curl -s -X DELETE "https://rest.runpod.io/v1/pods/$PODID" -H "Authorization: Bearer $KEY" >/dev/null 2>&1
EOF2
chmod +x /root/a6_deadman.sh
nohup setsid /root/a6_deadman.sh "$1" >/dev/null 2>&1 < /dev/null &
E=/proc/1/environ
echo "armed ${1}s pod_id=$(tr '\0' '\n' < $E | grep -c '^RUNPOD_POD_ID=') key=$(tr '\0' '\n' < $E | grep -c '^RUNPOD_API_KEY=') runpodctl=$(command -v runpodctl >/dev/null && echo yes || echo no) curl=$(command -v curl >/dev/null && echo yes || echo no)"
EOS
)"
say "dead-man switch: ${DEADMAN:-FAILED TO ARM (local watchdog still applies)}"

# ---------------------------------------------------------------------------------------------- 4. upload + run
say "uploading $(du -h "$OUT/upload.tar" | cut -f1)"
for i in 1 2 3; do
  scp "${SCPO[@]}" "$OUT/upload.tar" "root@$H:/workspace/a6_upload.tar" >/dev/null && break
  [ $i = 3 ] && { say "ERROR: upload failed 3 times"; exit 1; }
  say "   upload attempt $i failed; retrying"; sleep 5
done
remote 'mkdir -p /workspace/a6 && tar -xf /workspace/a6_upload.tar -C /workspace/a6 && rm -f /workspace/a6_upload.tar &&
  sed -i "s/\r$//" /workspace/a6/scripts/a6/pod/run_pod.sh /workspace/a6/scripts/a6/pod/requirements.txt &&
  cd /workspace/a6/data && sha256sum labeled.parquet infer.parquet' > "$OUT/logs/remote_sha.txt"
for f in labeled.parquet infer.parquet; do
  want="$(jget "$BUNDLE/manifest.json" "d['files']['$f']['sha256']")"
  grep -q "^$want  $f" "$OUT/logs/remote_sha.txt" || { say "ERROR: upload checksum mismatch for $f"; exit 1; }
done
say "upload verified (sha256); launching the job"
# Only the nohup command goes to the background, with every fd redirected. Run 1 used `cd ... && nohup ... &`, which
# backgrounds the whole && list in a subshell that keeps the ssh channel's stdout open: the launch call then blocked
# until the job ended and the poll loop (progress, time-cap stop) never ran. The pod's dead-man switch still held.
remote 'cd /workspace/a6 || exit 1; nohup setsid bash scripts/a6/pod/run_pod.sh > run.log 2>&1 < /dev/null & echo launched' \
  | tr -d '\r'
JOB_STATUS="running"

FAILS=0
while :; do
  sleep 45
  el=$(( ($(date +%s) - CREATED_AT) / 60 ))
  if ST="$(remote 'cd /workspace/a6; s=$(cat out/STATUS 2>/dev/null); p=$(cat out/PROGRESS 2>/dev/null);
        l=$(tail -n 1 run.log 2>/dev/null | cut -c1-150); echo "$s|$p|$l"' 2>/dev/null | tr -d '\r')"; then
    FAILS=0
    status="${ST%%|*}"; rest="${ST#*|}"; prog="${rest%%|*}"; last="${rest#*|}"
    say "[${el} min] ${prog:-?} | $last"
    if [ -n "$status" ]; then JOB_STATUS="$status"; break; fi
  else
    FAILS=$((FAILS + 1)); say "[${el} min] ssh poll failed ($FAILS)"
    [ $FAILS -ge 12 ] && { JOB_STATUS="lost contact"; say "lost contact with the pod"; break; }
  fi
  if [ "$el" -ge $(( MAX_MIN - FETCH_RESERVE_MIN )) ]; then
    JOB_STATUS="stopped at time cap"; say "time/budget cap reached: stopping the job, fetching what exists"
    remote 'pkill -f run_pod.sh; pkill -f scripts/a6/' >/dev/null 2>&1 || true
    break
  fi
done
say "job status: $JOB_STATUS"

# ---------------------------------------------------------------------------------------------- 5. fetch
if [ "$JOB_STATUS" != "lost contact" ]; then
  remote 'cd /workspace/a6 && tar -cf /workspace/res_small.tar --ignore-failed-read out/STATUS out/PROGRESS out/metrics \
      out/logs out/predictions out/SHA256SUMS run.log runs/*/metrics.json runs/*/preds.npz cv/*/metrics.json \
      cv/*/oof.parquet ablation/*/metrics.json ablation/*/preds.npz 2>/dev/null; if [ -d out/model ]; then tar -cf /workspace/res_model.tar out/model; fi;
      cd /workspace && sha256sum res_*.tar' > "$OUT/logs/result_sha.txt" 2>/dev/null || true
  for f in res_small.tar res_model.tar; do
    want="$(grep " $f\$" "$OUT/logs/result_sha.txt" | cut -d' ' -f1 || true)"
    [ -n "$want" ] || { say "no $f on the pod"; continue; }
    ok=0
    for i in 1 2 3; do
      scp "${SCPO[@]}" "root@$H:/workspace/$f" "$OUT/$f" >/dev/null 2>&1 || true
      if [ -f "$OUT/$f" ] && [ "$(sha256sum "$OUT/$f" | cut -d' ' -f1)" = "$want" ]; then ok=1; break; fi
      say "   $f transfer attempt $i failed; retrying"
    done
    if [ $ok = 1 ]; then tar -xf "$OUT/$f" -C "$OUT" && rm -f "$OUT/$f"; say "fetched $f (sha256 ok)"
    else say "ERROR: could not fetch $f intact"; fi
  done
fi
if [ -f "$OUT/out/metrics/summary.md" ]; then say "summary: $OUT/out/metrics/summary.md"; else say "no summary.md fetched"; fi
case "$JOB_STATUS" in EXIT:0*) exit 0 ;; *) exit 2 ;; esac
# cleanup() runs on exit: deletes the pod, sweeps by name, verifies with `pod list`, records cost and balance
