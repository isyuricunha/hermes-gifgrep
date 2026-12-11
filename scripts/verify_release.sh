#!/usr/bin/env bash
# Detect a partially published release even when semantic-release exits cleanly on a rerun.
set -euo pipefail
git fetch origin main --tags
version=$(git show origin/main:plugin.yaml | sed -n 's/^version: //p')
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Invalid manifest version' >&2; exit 1; }
tag="v$version"
[[ $(git show origin/main:skills/gifgrep/SKILL.md | sed -n 's/^version: //p') == "$version" ]]
git merge-base --is-ancestor "refs/tags/$tag" origin/main
[[ $(git show "refs/tags/$tag:plugin.yaml" | sed -n 's/^version: //p') == "$version" ]]
[[ $(git show "refs/tags/$tag:skills/gifgrep/SKILL.md" | sed -n 's/^version: //p') == "$version" ]]
git ls-remote --exit-code origin "refs/notes/semantic-release-$tag" >/dev/null
gh release view "$tag" --json tagName,isDraft,isPrerelease --jq '.tagName + " " + (.isDraft|tostring) + " " + (.isPrerelease|tostring)' | grep -Fx "$tag false false"
