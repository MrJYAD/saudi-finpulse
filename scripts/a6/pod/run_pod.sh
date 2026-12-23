#!/usr/bin/env bash
# A6 job. Runs ON the RunPod pod (launched by scripts/a6/pod_run.sh), or locally as the CPU smoke test:
#   A6_SMOKE=1 A6_DEVICE=cpu A6_ROOT=<dir holding data/> A6_SCRIPTS=<repo>/scripts A6_PY=<python> \
#   A6_JEB_DIR=<repo>/models/jeb bash scripts/a6/pod/run_pod.sh
# Stages: install -> preflight -> grid (seeds x encoders, interleaved) -> select (val only) -> CV over train+val
#   (selected encoder) -> package model -> corpus predictions -> zero-shot baseline -> summary -> checksums.
# Writes out/PROGRESS (current stage), out/STATUS (EXIT:0[:partial:<stages>] or EXIT:<stage>:<rc>),
# out/logs/timings.tsv. Never prints review text or secrets (no secret is needed: both encoders are public).
set -uo pipefail
# No transformers "hub kernels": they fetch compiled code from the Hub at model.train()/.eval() on CUDA and fail
# under HF_HUB_OFFLINE=1 (run 1: every MARBERTv2 grid run). common.py also sets this and passes use_kernels=False.
export USE_HUB_KERNELS=NO
A6_ROOT="${A6_ROOT:-/workspace/a6}"
cd "$A6_ROOT" || exit 1
SCRIPTS="${A6_SCRIPTS:-$A6_ROOT/scripts}"
PY="${A6_PY:-$(command -v python || command -v python3)}"
SMOKE="${A6_SMOKE:-0}"
DEVICE="${A6_DEVICE:-auto}"
JEB_DIR="${A6_JEB_DIR:-$A6_ROOT/models/jeb}"
DATA="$A6_ROOT/data"
SCHEMA="$DATA/label_schema.json"
mkdir -p out/metrics out/predictions out/logs runs cv
rm -f out/STATUS out/logs/timings.tsv
export TOKENIZERS_PARALLELISM=false HF_HUB_DISABLE_TELEMETRY=1 PYTHONUNBUFFERED=1

if [ "$SMOKE" = "1" ]; then
  ENCODERS="${A6_ENCODERS:-marbertv2 jeb}"; SEEDS="${A6_SEEDS:-13}"; FOLDS="${A6_FOLDS:-2}"
  TRAIN_EXTRA=(--device "$DEVICE" --max-steps 1 --epochs 1 --batch-size 16 --bootstrap 200)
  AGG_EXTRA=(--bootstrap 200)
  PRE_EXTRA=(--random-init-marbert --device "$DEVICE")
  ZS_EXTRA=(--limit 4 --bootstrap 200 --device "$DEVICE")
else
  ENCODERS="${A6_ENCODERS:-marbertv2 jeb}"; SEEDS="${A6_SEEDS:-13 42 2026}"; FOLDS="${A6_FOLDS:-5}"
  TRAIN_EXTRA=(--device "$DEVICE")
  AGG_EXTRA=()
  PRE_EXTRA=(--download --require-cuda --device "$DEVICE")
  ZS_EXTRA=(--device "$DEVICE")
  export HF_HOME="$A6_ROOT/hf"
fi

T0=$(date +%s)
STAGE=init
STAGE_T=$T0
PARTIAL=""
begin() { STAGE="$1"; STAGE_T=$(date +%s); echo "$1" > out/PROGRESS; echo "=== [$(date -u +%H:%M:%S)] $1 ==="; }
end() { printf "%s\t%s\t%s\n" "$STAGE" "$(( $(date +%s) - STAGE_T ))" "$1" >> out/logs/timings.tsv; }
fail() { end "$1"; echo "EXIT:$STAGE:$1" > out/STATUS; echo "FAILED at $STAGE (rc=$1)"; exit "$1"; }
soft() { PARTIAL="$PARTIAL $STAGE"; echo "WARNING: stage $STAGE failed (rc=$1); continuing"; }
pyrun() { "$PY" -I -u -X utf8 "$@"; }
envval() { grep -E "^$1=" "$2" | tail -1 | cut -d= -f2- | tr -d '\r'; }

# ---- install (pod only): pin the stack used by the local smoke test; never touch the image's torch ----------
if [ "$SMOKE" != "1" ] && [ "${A6_SKIP_INSTALL:-0}" != "1" ]; then
  begin install
  TV=$("$PY" -c "import torch; print(torch.__version__)" 2>/dev/null | tr -d '\r')
  [ -n "$TV" ] || fail 10
  echo "torch==$TV" > /tmp/a6_constraints.txt
  PIP_BREAK_SYSTEM_PACKAGES=1 "$PY" -m pip install -q --break-system-packages --disable-pip-version-check \
    -c /tmp/a6_constraints.txt -r "$SCRIPTS/a6/pod/requirements.txt" > out/logs/pip.log 2>&1
  rc=$?; [ $rc -eq 0 ] || fail $rc
  end 0
fi

# ---- preflight: GPU, pinned downloads, sha256, tokenizer equality, one forward pass per encoder ---------------
begin preflight
pyrun "$SCRIPTS/a6/preflight.py" --labeled "$DATA/labeled.parquet" --jeb-dir "$JEB_DIR" \
  --out out/logs/preflight.json --encoders "$ENCODERS" "${PRE_EXTRA[@]}" > out/logs/preflight.log 2>&1
rc=$?
tail -n 2 out/logs/preflight.log
ENCODERS_OK=$(grep '^ENCODERS_OK=' out/logs/preflight.log | tail -1 | cut -d= -f2- | tr -d '\r')
if [ -z "$ENCODERS_OK" ]; then [ "$rc" -eq 0 ] && rc=3; fail "$rc"; fi
end 0
export HF_HUB_OFFLINE=1  # every weight file is local from here on

# ---- grid: seeds x encoders, interleaved so a cut-short run still has both encoders --------------------------
begin grid
GRID_OK=0
for seed in $SEEDS; do
  for enc in $ENCODERS_OK; do
    run="${enc}_s${seed}"
    echo "grid $run" > out/PROGRESS
    RI=(); { [ "$SMOKE" = "1" ] && [ "$enc" = "marbertv2" ]; } && RI=(--random-init)
    pyrun "$SCRIPTS/a6/train.py" --data "$DATA/labeled.parquet" --schema "$SCHEMA" --encoder "$enc" \
      --jeb-dir "$JEB_DIR" --seed "$seed" --out "runs/$run" "${TRAIN_EXTRA[@]}" ${RI[@]+"${RI[@]}"} \
      > "out/logs/train_$run.log" 2>&1
    rc=$?
    tail -n 2 "out/logs/train_$run.log"
    if [ $rc -eq 0 ]; then GRID_OK=$((GRID_OK + 1)); else echo "run $run failed (rc=$rc)"; PARTIAL="$PARTIAL grid:$run"; fi
  done
done
[ $GRID_OK -gt 0 ] || fail 4
end 0

# ---- select on val only -------------------------------------------------------------------------------------
begin select
pyrun "$SCRIPTS/a6/aggregate.py" select --root . --schema "$SCHEMA" ${AGG_EXTRA[@]+"${AGG_EXTRA[@]}"} \
  > out/logs/select.log 2>&1
rc=$?; tail -n 1 out/logs/select.log; [ $rc -eq 0 ] || fail $rc
SEL_ENCODER=$(envval SEL_ENCODER out/metrics/selection.env)
SEL_RUN=$(envval SEL_RUN out/metrics/selection.env)
SEL_SEED=$(envval SEL_SEED out/metrics/selection.env)
E_STAR=$(envval E_STAR out/metrics/selection.env)
[ -n "$SEL_RUN" ] && [ -d "runs/$SEL_RUN/model" ] || fail 5
end 0

# ---- stratified CV over train_label_set + val (thin-class report) --------------------------------------------
begin cv
CV_OK=0
for k in $(seq 0 $((FOLDS - 1))); do
  run="${SEL_ENCODER}_f${k}"
  echo "cv $run" > out/PROGRESS
  RI=(); { [ "$SMOKE" = "1" ] && [ "$SEL_ENCODER" = "marbertv2" ]; } && RI=(--random-init)
  pyrun "$SCRIPTS/a6/train.py" --data "$DATA/labeled.parquet" --schema "$SCHEMA" --encoder "$SEL_ENCODER" \
    --jeb-dir "$JEB_DIR" --seed "$SEL_SEED" "${TRAIN_EXTRA[@]}" --epochs "$E_STAR" --schedule-epochs 8 --cv-folds "$FOLDS" \
    --cv-fold "$k" --no-save-model --out "cv/$run" ${RI[@]+"${RI[@]}"} > "out/logs/cv_$run.log" 2>&1
  rc=$?
  tail -n 1 "out/logs/cv_$run.log"
  [ $rc -eq 0 ] && CV_OK=$((CV_OK + 1))
done
if [ $CV_OK -eq "$FOLDS" ]; then
  pyrun "$SCRIPTS/a6/aggregate.py" cv --root . --schema "$SCHEMA" ${AGG_EXTRA[@]+"${AGG_EXTRA[@]}"} \
    > out/logs/cv_aggregate.log 2>&1 || soft $?
  tail -n 1 out/logs/cv_aggregate.log
else
  soft "cv_folds_ok_$CV_OK"
fi
end 0

# ---- package the selected model -------------------------------------------------------------------------------
begin package_model
rm -rf out/model && cp -r "runs/$SEL_RUN/model" out/model || fail 6
end 0

# ---- corpus predictions (every uploaded usable review; test_human was never uploaded) ---------------------------
begin predict
pyrun "$SCRIPTS/a6/predict.py" --model out/model --data "$DATA/infer.parquet" \
  --out out/predictions/a6_corpus_predictions.parquet --device "$DEVICE" > out/logs/predict.log 2>&1 || soft $?
tail -n 1 out/logs/predict.log
end 0

# ---- zero-shot jeb baseline with the v1.3 options on test_silver (same eval view) ------------------------------
begin zeroshot
pyrun "$SCRIPTS/a6/zeroshot.py" --run --labeled "$DATA/labeled.parquet" --schema "$SCHEMA" --jeb-dir "$JEB_DIR" \
  --split test_silver --out out/metrics/zeroshot_test_silver_v13.json \
  --pred-out out/predictions/zeroshot_jeb_test_silver_v13.parquet "${ZS_EXTRA[@]}" > out/logs/zeroshot.log 2>&1 \
  || soft $?
tail -n 1 out/logs/zeroshot.log
end 0

# ---- text-only ablation (orchestrator D1): selected encoder + seed without the app/stars prefix; never selectable --
if [ "${A6_ABLATION:-1}" = "1" ]; then
  begin ablation
  RI=(); { [ "$SMOKE" = "1" ] && [ "$SEL_ENCODER" = "marbertv2" ]; } && RI=(--random-init)
  pyrun "$SCRIPTS/a6/train.py" --data "$DATA/labeled.parquet" --schema "$SCHEMA" --encoder "$SEL_ENCODER" \
    --jeb-dir "$JEB_DIR" --seed "$SEL_SEED" --no-meta --no-save-model --out "ablation/${SEL_RUN}_textonly" \
    "${TRAIN_EXTRA[@]}" ${RI[@]+"${RI[@]}"} > out/logs/ablation.log 2>&1 || soft $?
  tail -n 1 out/logs/ablation.log
  end 0
fi

# ---- summary + checksums ---------------------------------------------------------------------------------------
begin final
pyrun "$SCRIPTS/a6/aggregate.py" final --root . --schema "$SCHEMA" > out/logs/final.log 2>&1 || soft $?
tail -n 1 out/logs/final.log
printf "%s\t%s\t%s\n" "TOTAL" "$(( $(date +%s) - T0 ))" "0" >> out/logs/timings.tsv
end 0
(cd out && find . -type f ! -name SHA256SUMS ! -name STATUS ! -name PROGRESS -print0 | sort -z \
   | xargs -0 sha256sum > SHA256SUMS)
if [ -n "$PARTIAL" ]; then echo "EXIT:0:partial:${PARTIAL# }" > out/STATUS; else echo "EXIT:0" > out/STATUS; fi
echo "done in $(( $(date +%s) - T0 ))s: $(cat out/STATUS)"
