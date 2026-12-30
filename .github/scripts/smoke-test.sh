#!/usr/bin/env bash
set -Eeuo pipefail

BASE=http://localhost:8085

fetch() {
  curl --silent --show-error --fail --max-time 10 --retry 20 --retry-delay 2 --retry-all-errors "$BASE$1"
}

fetch /saude/ > /dev/null
echo "ok /saude/"

HOME_PAGE="$(fetch /)"
echo "ok /"

STYLESHEET="$(grep -oE '/static/css/app[^"]*\.css' <<< "$HOME_PAGE" | head -1)"
[[ -n "$STYLESHEET" ]] || { echo "the home page has no stylesheet" >&2; exit 1; }

fetch "$STYLESHEET" > /dev/null
echo "ok $STYLESHEET"

fetch /meias/ > /dev/null
echo "ok /meias/"
