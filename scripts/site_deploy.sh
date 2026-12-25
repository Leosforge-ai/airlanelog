#!/usr/bin/env bash
# Deploy site/dist to the Cloudflare Pages project airlanelog.
# Usage: scripts/site_deploy.sh BRANCH   (main is production; any other name makes a preview deployment)
# Production (main) is then checked as a visitor sees it, airlanelog check-public: pages and data answer 200, the security headers of site/public/_headers,
# no cookie, and the files are the ones just built. A preview is only checked to stay behind Cloudflare Access (a warning, airlanelog check-access).
# Deploys to Pages only. It never touches R2, DNS or Access, and never uses --force. If the public check fails, roll back (README, "Daily operation").
set -euo pipefail
branch="${1:?usage: $0 BRANCH}"
root="$(cd "$(dirname "$0")/.." && pwd)"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
(cd "$root" && WRANGLER_HIDE_BANNER=true npx --yes wrangler@4 pages deploy site/dist --project-name airlanelog --branch "$branch") | tee "$log"
hosts="$(grep -oE '[a-z0-9]{8}\.airlanelog\.pages\.dev' "$log" | sort -u)"
[ -n "$hosts" ] || { echo "no address found in the deploy output" >&2; exit 1; }
cd "$root"
if [ "$branch" = main ]; then
  uv run --locked airlanelog check-public --dist site/dist
  # shellcheck disable=SC2086
  uv run --locked airlanelog check-access $hosts || true   # a warning, never a failure
else
  # shellcheck disable=SC2086
  uv run --locked airlanelog check-access $hosts || true
fi
