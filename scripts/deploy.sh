#!/usr/bin/env bash
# Deploy the rating site: build here, copy image and data to the VM over ssh, restart.
#   scripts/deploy.sh <ssh-host>            # e.g. scripts/deploy.sh vm.example.org
# Needs on the VM: docker usable by your ssh user. No registry involved: the image never
# leaves your two machines. Everything private (catalog, friends, ratings) stays in DATA_DIR.
set -euo pipefail

HOST="${1:?usage: scripts/deploy.sh <ssh-host>}"
DATA_DIR="${DATA_DIR:?set DATA_DIR to the data directory on the VM}"
NAME="${NAME:-vicc}"
PORT="${PORT:-8544}"                              # bound to 127.0.0.1 on the VM only
cd "$(dirname "$0")/.."

for f in data/jokes.db data/friends.json config.toml; do
  [ -f "$f" ] || { echo "missing $f"; exit 1; }
done
grep -q '^public_url = "https://' config.toml || echo "warning: [rating] public_url is not set in config.toml"
[ -z "$(git status --porcelain src Dockerfile pyproject.toml uv.lock)" ] || echo "warning: uncommitted code goes into this image"

TAG="$NAME:$(git rev-parse --short HEAD)"
echo "== build $TAG"
docker build -t "$TAG" .

echo "== copy image"
docker save "$TAG" | gzip | ssh "$HOST" 'gunzip | docker load'

echo "== copy data to $HOST:$DATA_DIR"
ssh "$HOST" "umask 077 && mkdir -p '$DATA_DIR'"
# each file is replaced atomically; rating.db and ratings.jsonl are never touched
FILES="data/jokes.db data/friends.json config.toml"
[ -f data/personal.json ] && FILES="$FILES data/personal.json"   # the closing pages' summaries (jokes results personal); optional
for f in $FILES; do
  scp -q "$f" "$HOST:$DATA_DIR/.$(basename "$f").new"
  ssh "$HOST" "mv '$DATA_DIR/.$(basename "$f").new' '$DATA_DIR/$(basename "$f")'"
done

echo "== restart"
ssh "$HOST" bash -s <<REMOTE
set -e
docker rm -f $NAME >/dev/null 2>&1 || true
docker run -d --name $NAME --restart unless-stopped \
  --user "\$(id -u):\$(id -g)" \
  -p 127.0.0.1:$PORT:8000 \
  -v '$DATA_DIR':/data \
  $TAG
sleep 3
docker ps --filter name=$NAME --format '{{.Names}} {{.Status}}'
curl -fsS http://127.0.0.1:$PORT/healthz && echo
REMOTE
echo "deployed $TAG"
