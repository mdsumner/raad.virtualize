#!/usr/bin/env bash
# hpc/vm/standing.sh publish against credentials of different ages, with
# stand-ins for source-coop, sleep and docker-run.sh (no network, no write):
# enough time left publishes at once, little time left waits and renews, no
# credentials or too short a lifetime refuses.
#
#   bash tests/standing_credentials.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/repo/hpc/vm" "$T/repo/.git" "$T/repo/r-lib" "$T/repo/products/g" "$T/repo/work/standing-d/build/out"
cp "$HERE/hpc/vm/standing.sh" "$T/repo/hpc/vm/"
printf 'd\tg\tc.sh\t-\n' > "$T/repo/hpc/vm/standing.tsv"
echo '{"public_base": "https://data.source.coop/x/y"}' > "$T/repo/products/g/product.json"
touch "$T/repo/work/standing-d/build/out/verify.json"
printf '#!/bin/sh\necho "$*" >> "%s/calls"\necho " SAME"\n' "$T" > "$T/repo/hpc/vm/docker-run.sh"
# state: minutes left, then minutes after a renewal; sleep moves to the second
cat > "$T/bin/source-coop" <<S
#!/bin/sh
[ "\$3" = env ] && { echo "export AWS_TEST=1"; exit 0; }
m=\$(cat "$T/left"); [ "\$m" = none ] && exit 1
date -u -d "+\$m minutes +20 seconds" '+{"Expiration": "%Y-%m-%dT%H:%M:%S.000+00:00"}'
S
printf '#!/bin/sh\necho "$1" > "%s/slept"\ncp "%s/after" "%s/left"\n' "$T" "$T" "$T" > "$T/bin/sleep"
chmod +x "$T/bin/"*
fail=0
case_() { # name, left, after, expect rc, expect slept, expect calls
  rm -f "$T/slept" "$T/calls"; echo "$2" > "$T/left"; echo "$3" > "$T/after"
  local rc=0 slept calls
  PATH="$T/bin:$PATH" bash "$T/repo/hpc/vm/standing.sh" publish d > "$T/out" 2>&1 || rc=$?
  slept=$(cat "$T/slept" 2>/dev/null || echo 0); calls=$([ -f "$T/calls" ] && echo yes || echo no)
  if [ "$rc $slept $calls" = "$4 $5 $6" ]; then echo "ok   $1"
  else echo "FAIL $1: rc $rc, slept $slept, published $calls; expected $4 $5 $6"; cat "$T/out"; fail=1; fi
}
case_ "an hour left: publishes at once" 59 59 0 0 yes
case_ "exactly the minimum: publishes at once" 30 59 0 0 yes
case_ "12 minutes left: waits, renews, publishes" 12 59 0 780 yes
case_ "none: refuses without waiting" none none 1 0 no
case_ "still short after renewal: refuses" 5 15 1 360 no
exit $fail
