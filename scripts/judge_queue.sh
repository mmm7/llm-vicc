#!/usr/bin/env bash
# Runs the local judges one after another, unattended: fast models first, then the thinking
# models, then the very slow ones. Resumable: starting it again continues where it stopped.
#   scripts/judge_queue.sh            run the queue
#   scripts/judge_queue.sh M1 M2 ...  run only these models, in this order (no tiers)
#   DRY=1 scripts/judge_queue.sh      only print what it would run
# Progress: data/judge_queue.log (not tracked).
# Stop it:  touch data/judge_queue.stop    after the current model's run ends (can take hours for a slow one)
#           kill $(cat data/judge_queue.pid)   now; also stops the model run in progress. A call in
#                                              flight is lost (it is not logged), everything else is kept.
set -u
cd "$(dirname "$0")/.."
LOG=data/judge_queue.log
EVENTS=(-e xmas-en -e xmas-hu -e xmas-de)
REPEATS=2
TRIES=6          # a model that keeps failing (server down, timeouts) is skipped after this many runs
PAUSE=180        # seconds between tries

TIER1=(command-r-35b aya-expanse-32b olmo-3.1-32b glm4-9b llama3.1-8b phi4-14b)
TIER2=(gpt-oss-20b qwen3.8-27B gemma4-31b gemma4-26b)
TIER3=(qwen3-14b qwen3-30b qwen3.6-35b-a3b qwen3.6-27b)
if [ $# -gt 0 ]; then TIER1=("$@"); TIER2=(); TIER3=(); fi

CHILD=""
stop() { [ -n "$CHILD" ] && kill -TERM -- "-$CHILD" 2>/dev/null; say "stopped"; rm -f data/judge_queue.pid; exit 130; }
trap stop TERM INT
should_stop() { [ -e data/judge_queue.stop ] && { say "stop file found, stopping"; rm -f data/judge_queue.stop data/judge_queue.pid; exit 0; }; }

say() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }

run_model() {
  local m=$1 try out
  for try in $(seq 1 $TRIES); do
    if [ "${DRY:-0}" = 1 ]; then say "[dry] uv run jokes judge run -m $m ${EVENTS[*]} --repeats $REPEATS"; return; fi
    should_stop
    setsid uv run jokes judge run -m "$m" "${EVENTS[@]}" --repeats $REPEATS --workers 1 > data/judge_queue.out 2>&1 &
    CHILD=$!
    wait $CHILD; CHILD=""
    out=$(cat data/judge_queue.out)
    say "$m try $try: $(echo "$out" | grep -E '=== |judgments added' | tr '\n' ' ')"
    echo "$out" | grep -q "=== $m: 0 to do" && { say "$m done"; return; }
    echo "$out" | grep -E '!!' | tail -1 | cut -c1-160 | while read -r l; do say "  last error: $l"; done
    should_stop
    sleep $PAUSE
  done
  say "$m: giving up after $TRIES tries, moving on"
}

echo $$ > data/judge_queue.pid
say "queue started (repeats=$REPEATS)"
for tier in TIER1 TIER2 TIER3; do
  declare -n models=$tier
  [ ${#models[@]} -gt 0 ] || continue
  say "== $tier: ${models[*]}"
  for m in "${models[@]}"; do run_model "$m"; done
done
say "queue finished"
rm -f data/judge_queue.pid data/judge_queue.out
