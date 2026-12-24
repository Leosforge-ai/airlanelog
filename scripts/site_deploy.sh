#!/usr/bin/env bash
# Deploy site/dist to the Cloudflare Pages project airlanelog and check the access wall on every address.
# Usage: scripts/site_deploy.sh BRANCH   (a preview branch such as wall-check first; main is production)
# Deploys to Pages only. It never touches R2, DNS or Access, and never uses --force.
set -euo pipefail
branch="${1:?usage: $0 BRANCH}"
root="$(cd "$(dirname "$0")/.." && pwd)"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
(cd "$root" && WRANGLER_HIDE_BANNER=true npx --yes wrangler@4 pages deploy site/dist --project-name airlanelog --branch "$branch") | tee "$log"
hosts="$(grep -oE '[a-z0-9-]+(\.[a-z0-9-]+)*\.pages\.dev' "$log" | sort -u)"
[ -n "$hosts" ] || { echo "no address found in the deploy output" >&2; exit 1; }
[ "$branch" != main ] || hosts="$hosts airlanelog.pages.dev"
# shellcheck disable=SC2086
"$root/scripts/site_wall_check.sh" $hosts
