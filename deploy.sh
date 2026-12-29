#!/usr/bin/env bash
# Put the latest origin/master on the frame: ./deploy.sh [user@host]
# The host can also be saved in .deploy-host (not committed).
# Rolls back by itself if the new version does not come up.
set -euo pipefail
cd "$(dirname "$0")"

host="${1:-$(cat .deploy-host 2>/dev/null || true)}"
[ -n "$host" ] || { echo "Usage: ./deploy.sh user@host (or put it in .deploy-host)"; exit 1; }

git fetch -q origin
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/master)" ] || [ -n "$(git status --porcelain)" ]; then
  echo "Note: deploying origin/master ($(git rev-parse --short origin/master)), not your local changes."
fi

ssh -o ServerAliveInterval=30 "$host" bash -s <<'REMOTE'
set -euo pipefail
cd ~/inky-frame
image=inky-frame-inky-frame
compose() { docker compose -f docker-compose.yml -f docker-compose.pi.yml "$@"; }

git fetch -q origin
git checkout -q master
before=$(git rev-parse HEAD)
git merge -q --ff-only origin/master
export INKY_VERSION=$(git rev-parse --short HEAD)

echo "Building $INKY_VERSION (the frame keeps running)"
docker image inspect $image:latest >/dev/null 2>&1 && docker tag $image:latest $image:previous
compose build -q </dev/null
compose up -d </dev/null

for _ in $(seq 1 30); do
  if curl -fs http://localhost:5001/api/health | grep -q "\"$INKY_VERSION\""; then
    echo "Running $INKY_VERSION"
    docker image prune -f >/dev/null
    exit 0
  fi
  sleep 2
done

echo "The new version did not start. Its last log lines:"
docker logs --tail 20 inky-frame 2>&1 || true
echo "Going back to the previous version"
git reset -q --keep "$before"
docker tag $image:previous $image:latest
compose up -d --no-build --force-recreate </dev/null
exit 1
REMOTE
