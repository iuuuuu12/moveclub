#!/usr/bin/env bash
# Run from a clean, reviewed release checkout after dev has been merged.
set -euo pipefail
cd "$(dirname "$0")/.."
repo=iuuuuu12/moveclub
version=$(cat VERSION)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && -z $(git status --porcelain) ]]
git fetch origin main
[[ $(git rev-parse HEAD) == $(git rev-parse origin/main) ]]
[[ $(git rev-parse "v$version^{commit}") == $(git rev-parse HEAD) ]]
python3 -m unittest discover -s tests -p 'test_*.py'
for js in web/*.js; do node --check "$js"; done
node tests/web_session_activity.js
node tests/web_auth_validation.js
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
git archive --format=tar.gz -o "$dir/moveclub.tar.gz" HEAD VERSION server web cloudbase/migrations/20261230*.sql
openssl dgst -sha256 -sign "${MOVECLUB_SIGN_KEY:?Set the local signing key path}" -out "$dir/moveclub.sig" "$dir/moveclub.tar.gz"
gh release create "v$version" "$dir/moveclub.tar.gz" "$dir/moveclub.sig" -R "$repo" --verify-tag --title "Move Club v$version" --notes "${1:?Supply release notes}"
