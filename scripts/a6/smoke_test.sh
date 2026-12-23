#!/usr/bin/env bash
# A6 CPU smoke test (LOCAL). Allowed by the hard rules: a few dozen rows, 1 optimizer step, CPU only.
#   bash scripts/a6/smoke_test.sh
# 1) builds the privacy-checked bundle over the full corpus and cuts a 64-row subset
#    (32 train_label_set / 16 val / 16 test_silver + 64 infer rows);
# 2) unit checks (metrics vs sklearn, label spaces, MARBERTv2-style .bin loading, temperature recovery);
# 3) runs scripts/a6/pod/run_pod.sh end to end in smoke mode with the GPU hidden: both encoders (MARBERTv2 random
#    init from its pinned config/tokenizer, jeb with its real local weights), 1 step each, select, 2-fold CV,
#    package, corpus predictions, zero-shot on 4 rows, summary, checksums;
# 4) checks every output and scans them for leaked review text;
# 5) deletes the smoke data (masked text) and model weights; keeps metrics/logs (no text) for the work log.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PYL="$ROOT/.venv/Scripts/python.exe"
SP="${A6_SCRATCH:-${TMPDIR:-/tmp}/finpulse-a6-smoke}"
SM="$SP/smoke_root"
export CUDA_VISIBLE_DEVICES=-1   # never use this PC's GPU ("" leaves is_available() True on this Windows build)
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8

clean_text_files() {
  rm -f "$SM/data/labeled.parquet" "$SM/data/infer.parquet"
  rm -rf "$SM/runs"/*/model "$SM/out/model"
  rm -f "$SM/runs"/*/preds.npz "$SM/ablation"/*/preds.npz "$SM/cv"/*/oof.parquet "$SM/out/predictions"/*.parquet
}
trap clean_text_files EXIT

rm -rf "$SM"; mkdir -p "$SM/data"
T0=$(date +%s)
echo "### 1/4 bundle (full privacy checks) + 64-row smoke subset"
"$PYL" -I -X utf8 "$HERE/prepare_data.py" --out "$SM/data" --smoke 64
echo "### 2/4 unit checks"
"$PYL" -I -X utf8 "$HERE/smoke_checks.py" unit
echo "### 3/4 run_pod.sh in smoke mode (CPU)"
A6_SMOKE=1 A6_DEVICE=cpu A6_ROOT="$SM" A6_SCRIPTS="$ROOT/scripts" A6_PY="$PYL" A6_JEB_DIR="$ROOT/models/jeb" \
  bash "$HERE/pod/run_pod.sh"
echo "### 4/4 output checks"
"$PYL" -I -X utf8 "$HERE/smoke_checks.py" outputs --root "$SM"
echo "smoke test wall time: $(( $(date +%s) - T0 ))s"
