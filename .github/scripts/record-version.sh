#!/usr/bin/env bash
set -Eeuo pipefail

# A versão marcada como "Latest" é sempre a que está no ar.
if [[ "$IS_NEW" != true ]]; then
  gh release edit "$TAG" --latest
  exit 0
fi

RANGE="$SHA"
[[ -z "$PREVIOUS" ]] || RANGE="$PREVIOUS..$SHA"

TITLE="${DESCRIPTION:-$(git log -1 --format=%s "$SHA")}"
NOTES="$(git log -n 50 --format='- %s (%h)' "$RANGE")"

gh release create "$TAG" --target "$SHA" --title "$TAG: $TITLE" --notes "$NOTES" --latest
