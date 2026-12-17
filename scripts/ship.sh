#!/usr/bin/env bash
# Deploy a committed tree to Railway, wait until Railway says it's live, then check the live pages answer on that
# commit. Ported from Otty's scripts/ship.sh (credited in DEPENDENCIES.md).
#
#   scripts/ship.sh          ship HEAD (must be pushed to origin)
#   scripts/ship.sh <ref>    ship another commit
#
# Settings (all optional): SHIP_SERVICE (default temoin), SHIP_URL (default $TEMOIN_URL or the Railway domain),
# SHIP_TIMEOUT (seconds, default 900). It uploads a clean `git archive`, so nothing uncommitted or ignored (.env,
# footage/, scratch/, docs/) leaves this machine. It never reads or prints a secret.

set -euo pipefail

SERVICE="${SHIP_SERVICE:-temoin}"
URL="${SHIP_URL:-${TEMOIN_URL:-https://temoin-production.up.railway.app}}"
TIMEOUT="${SHIP_TIMEOUT:-900}"
REF="${1:-HEAD}"
PAGES=(/healthz / /llms.txt)

say() { printf '%s\n' "$*"; }
fail() { printf 'ship: %s\n' "$*" >&2; exit 1; }

for tool in git curl python3 railway; do
  command -v "$tool" >/dev/null || fail "$tool is not installed"
done
cd "$(git rev-parse --show-toplevel)"

SHA="$(git rev-parse --verify --quiet "$REF^{commit}")" || fail "no such commit: $REF"
SHORT="${SHA:0:7}"
git fetch -q origin
git merge-base --is-ancestor "$SHA" origin/main || fail "$SHORT is not on origin/main: push it first"
say "Shipping $SHORT ($(git log -1 --format=%s "$SHA")) to Railway service '$SERVICE'."

latest() {  # "id status" of the service's newest deployment; "none none" if it can't tell
  railway deployment list --service "$SERVICE" --json --limit 1 2>/dev/null |
    python3 -I -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(d[0]["id"], d[0]["status"]) if d else print("none none")
except Exception:
    print("none none")
' || echo "none none"
}

BEFORE="$(latest | cut -d' ' -f1)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git archive "$SHA" | tar -x -C "$WORK"
printf '%s\n' "$SHA" > "$WORK/COMMIT"
railway up "$WORK" --path-as-root --service "$SERVICE" --detach --message "ship $SHORT" >/dev/null
say "Uploaded. Waiting for the new deployment (up to ${TIMEOUT}s)..."

START=$SECONDS
ID=""
STATUS=""
while (( SECONDS - START < TIMEOUT )); do
  read -r NOW_ID NOW_STATUS <<<"$(latest)"
  if [[ "$NOW_ID" != "$BEFORE" && "$NOW_ID" != "none" ]]; then
    ID="$NOW_ID"
    if [[ "$NOW_STATUS" != "$STATUS" ]]; then
      STATUS="$NOW_STATUS"
      say "  $(( SECONDS - START ))s  $STATUS"
    fi
    case "$STATUS" in
      SUCCESS) break ;;
      FAILED | CRASHED | REMOVED | SKIPPED) fail "deployment $ID ended $STATUS (railway logs --deployment $ID)" ;;
    esac
  fi
  sleep 10
done
[[ "$STATUS" == "SUCCESS" ]] || fail "no SUCCESS after ${TIMEOUT}s (deployment ${ID:-not seen yet}, last status ${STATUS:-none})"

say "Deployment $ID is live. Checking $URL:"
BAD=0
for page in "${PAGES[@]}"; do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$URL$page" || true)"
  say "  $code  $page"
  [[ "$code" == "200" ]] || BAD=1
done
LIVE="$(curl -s --max-time 20 "$URL/healthz" | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("commit") or "")' || true)"
say "  live commit: ${LIVE:-unknown}"
[[ "$LIVE" == "$SHORT" ]] || BAD=1
(( BAD == 0 )) || fail "deployed $SHORT, but a check failed (see above)"
say "Shipped $SHORT: deployment $ID, every check passed."
