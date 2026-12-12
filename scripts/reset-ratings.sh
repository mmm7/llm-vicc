#!/usr/bin/env bash
# Wipe the TEST ratings on the VM (batches, ratings.jsonl, backups). Friends/links stay.
#   scripts/reset-ratings.sh <ssh-host>            # test friends: Otter
#   TEST_ALIASES="Otter Fox" scripts/reset-ratings.sh <ssh-host>
# The site refuses to wipe if anybody outside TEST_ALIASES has a batch, so this cannot
# destroy real ratings by mistake. You must type the host name to confirm.
set -euo pipefail

HOST="${1:?usage: scripts/reset-ratings.sh <ssh-host>}"
NAME="${NAME:-vicc}"
ARGS=""
for a in ${TEST_ALIASES:-Otter}; do ARGS="$ARGS -a $a"; done

echo "== what would be deleted on $HOST"
ssh "$HOST" "docker exec $NAME jokes reset-ratings $ARGS"
read -r -p "Type the host name to delete these test ratings: " answer
[ "$answer" = "$HOST" ] || { echo "not confirmed, nothing deleted"; exit 1; }
ssh "$HOST" "docker exec $NAME jokes reset-ratings $ARGS --yes"
