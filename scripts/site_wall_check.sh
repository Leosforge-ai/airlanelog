#!/usr/bin/env bash
# Wall check: every given hostname must answer, without any cookie, with a 302 to *.cloudflareaccess.com
# for the page, a deep path, a data JSON and an asset. Anything else (content, 404, no redirect) fails.
# Usage: scripts/site_wall_check.sh HOST [HOST...]   (assets are taken from site/dist)
set -u
[ "$#" -ge 1 ] || { echo "usage: $0 HOST [HOST...]" >&2; exit 2; }
dist="$(dirname "$0")/../site/dist"
asset="$(ls "$dist"/assets/*.js 2>/dev/null | head -1 | xargs -r basename)"
[ -n "$asset" ] || { echo "no built asset in site/dist" >&2; exit 2; }
fail=0
for host in "$@"; do
  for path in / /impressum /data/index.json "/assets/$asset"; do
    out="$(curl -s -o /dev/null --max-time 20 -w '%{http_code} %{redirect_url}' "https://$host$path")"
    code="${out%% *}"; loc="${out#* }"
    if [ "$code" = 302 ] && [[ "$loc" == https://*.cloudflareaccess.com/* ]]; then
      echo "WALLED  $host$path"
    else
      echo "OPEN    $host$path (HTTP $code)"; fail=1
    fi
  done
done
[ "$fail" = 0 ] || echo "WALL CHECK FAILED: delete the deployment (wrangler pages deployment delete) and do not go on." >&2
exit "$fail"
