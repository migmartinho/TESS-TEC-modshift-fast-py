#!/usr/bin/env bash
#
# Run the reference TEC chain (code/tec_chain_wrapper.py) over the 1k S14-86
# sample (250 x Tier1 / Tier2 / Tier3 / FluxTriage-fail), reusing the ALREADY
# pinned product cache (no MAST re-download). Runs all 1000 TCEs, then prints
# the ok / vetted-out / skip / error tally.
#
#   Why a manual script: long background runs launched from the agent sandbox
#   have been seen to freeze after ~47 min and can't be killed/watched from
#   there. Running this from a session YOU control (a tmux session on the node)
#   sidesteps that -- you can watch, kill, and relaunch it.
#
# Usage (in a tmux session so it survives a disconnect):
#   tmux new -s tec1k
#   bash <repo>/scripts/run_tec_chain_s14_86_sample1k.sh
#   # detach:  C-b d      re-attach later:  tmux attach -t tec1k
#
# Watching progress (in any shell):
#   tail -f /tmp/opencode/tec_s14_86_sample1k_20261104/fullrun.log
#
# Checking the tally after it finishes:
#   .venv/bin/python -c "import json;s=json.load(open('/tmp/opencode/tec_s14_86_sample1k_20261104/fullrun/summary.json'));print('ok',s['n_ok'],'vet-out',s['n_ok_vetted_out'],'skip',s['n_skip_ffi'],'error',s['n_error'],'wall_h',round(s['wall_s']/3600,1))"
#
# Optional: reclaim the OLD frozen 8-worker run (idle, ~no memory). Run from a
# shell that can see it (your host shell):
#   pkill -f code/tec_chain_wrapper.py
#
set -uo pipefail

# ---------------- tweakable ----------------
NPROC=16                 # safe start; you have ~66 free cores (LLM uses ~6). 12 or 24 also fine.
B=/tmp/opencode/tec_s14_86_sample1k_20261104   # scratch root (cache + output)
RETRIES=3                # per-product/download retry count
TIMEOUT_S=900            # per-attempt download socket timeout (s)
REQ_TIMEOUT=7200         # per-step wall cap (s) for required chain steps (SES long pole)
OPT_TIMEOUT=90           # per-step wall cap (s) for optional steps
# -------------------------------------------

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CSV="$REPO/data/tec_run_inputs_s14_86_sample1k_20261104.csv"
WORK="$B/fullrun"
LOG="$B/fullrun.log"

cd "$REPO"
mkdir -p "$WORK"

echo "== TEC chain S14-86 sample1k @ $(date)  nproc=$NPROC ==" | tee "$LOG"
echo "csv=$CSV" | tee -a "$LOG"
echo "workdir=$WORK   cache=$B/cache" | tee -a "$LOG"

"$REPO/.venv/bin/python" code/tec_chain_wrapper.py \
  --csv "$CSV" \
  --workdir "$WORK" \
  --xml-dir "$B/cache" \
  --fits-dir "$B/cache" \
  --cache-dir "$B/cache" \
  --no-skyline \
  --nproc "$NPROC" \
  --retries "$RETRIES" \
  --timeout-s "$TIMEOUT_S" \
  --req-timeout "$REQ_TIMEOUT" \
  --opt-timeout "$OPT_TIMEOUT" \
  2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}

echo
echo "== CHAIN EXIT=$rc  @ $(date) ==" | tee -a "$LOG"
# --- tally (no-op if the summary is not there yet) ---
"$REPO/.venv/bin/python" - "$WORK/summary.json" <<'PY' 2>/dev/null || true
import json, sys
p = sys.argv[1]
try:
    s = json.load(open(p))
except Exception as e:
    print("  (no summary.json yet: %s)" % e); sys.exit(0)
print("  ok=%d  vetted-out=%d  skip-ffi=%d  error=%d  wall_h=%.1f"
      % (s["n_ok"], s["n_ok_vetted_out"], s["n_skip_ffi"], s["n_error"], s["wall_s"]/3600))
PY
