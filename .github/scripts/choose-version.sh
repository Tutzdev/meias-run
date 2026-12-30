#!/usr/bin/env bash
set -Eeuo pipefail

VERSION="${VERSION//[[:space:]]/}"

die() { echo "::error::$*"; exit 1; }

if [[ -z "$VERSION" ]]; then
  SHA="$(git rev-parse origin/main)"
else
  [[ "$VERSION" =~ ^v[0-9]+$ ]] || die "Invalid version. Use v2, for example."
  SHA="$(git rev-parse --verify --quiet "refs/tags/$VERSION^{commit}")" || die "Version $VERSION does not exist."
fi

git merge-base --is-ancestor "$SHA" origin/main || die "$VERSION is not part of main."

PREVIOUS="$(git tag --list 'v[0-9]*' | grep -E '^v[0-9]+$' | sort -V | tail -1 || true)"
TAG="$(git tag --points-at "$SHA" | grep -E '^v[0-9]+$' | sort -V | tail -1 || true)"
IS_NEW=false

if [[ -z "$TAG" ]]; then
  IS_NEW=true
  NUMBER="${PREVIOUS#v}"
  TAG="v$((${NUMBER:-0} + 1))"
fi

{
  echo "sha=$SHA"
  echo "tag=$TAG"
  echo "previous=$PREVIOUS"
  echo "is_new=$IS_NEW"
} >> "$GITHUB_OUTPUT"

echo "### $TAG: $(git log -1 --format='%h %s' "$SHA")" >> "$GITHUB_STEP_SUMMARY"
