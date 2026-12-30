#!/usr/bin/env bash
# Installed separately by the operator. Only signed application bundles are accepted.
set -Eeuo pipefail
umask 077
exec 9>/run/moveclub-release.lock
flock -n 9 || exit 0
root=/opt/moveclub
state=/etc/moveclub
repo=iuuuuu12/moveclub
src=$(mktemp -d /opt/moveclub-stage.XXXXXXXX)
trap 'rm -rf "$src"' EXIT
cd "$src"
fetch(){ curl -qfsSL --proto '=https' --proto-redir '=https' --max-time 75 --max-filesize 10485760 "$1" -o "$2"; }
current=$(cat "$root/VERSION" 2>/dev/null || echo 1.0.0)
newer(){ [[ $1 != "$current" && $(printf '%s\n' "$current" "$1"|sort -V|tail -1) == "$1" ]]; }
if [[ $# == 1 ]]; then
  cp "$1"/moveclub.{tar.gz,sig} .
else
  fetch "https://api.github.com/repos/$repo/releases/latest" latest.json
  tag=$(python3.12 -c 'import json; print(json.load(open("latest.json"))["tag_name"])')
  [[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]
  newer "${tag#v}" || exit 0
  for file in moveclub.tar.gz moveclub.sig; do
    fetch "https://github.com/$repo/releases/download/$tag/$file" "$file"
  done
fi
openssl dgst -sha256 -verify "$state/publisher.pem" -signature moveclub.sig moveclub.tar.gz
python3.12 - <<'PY'
import tarfile
with tarfile.open('moveclub.tar.gz') as f:
 for m in f:
  if not (m.isdir() or m.isfile()) or m.name.startswith('/') or '..' in m.name.split('/'):
   raise ValueError('Unexpected archive entry')
 f.extractall(filter='data')
PY
v=$(cat VERSION)
[[ $v =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${tag:-v$v} == "v$v" ]]
newer "$v" || exit 0
cmp server/requirements.txt "$root/server/requirements.txt"
test -f web/index.html
test -f server/wsgi.py
python3.12 -B -c 'import ast,pathlib; [ast.parse(f.read_text()) for f in pathlib.Path("server").glob("*.py")]'
pg(){ (cd /; runuser -u postgres -- env PGHOST=/run/moveclub-pg PGPORT=15432 "$@"); }
sql(){ pg psql -XqAt -d moveclub -v ON_ERROR_STOP=1 "$@"; }
[[ $(sql -c 'SHOW data_directory') == /var/lib/pgsql/moveclub ]]
grep -qx 'FIT_TABLE_PREFIX=moveclub_live_' "$state/app.env"
backup=/var/backups/moveclub/$(date -u +%Y%m%dT%H%M%SZ)-v$current
mkdir -m700 "$backup"
pg pg_dump -Fc moveclub >"$backup/database.dump"
pg_restore -l "$backup/database.dump" | grep 'TABLE DATA public moveclub_live_users ' >/dev/null
cp -a "$root"/{web,server} "$backup/"
printf '%s\n' "$current" >"$backup/VERSION"
# The initial upgrade is additive. Never run the original database import.
if [[ $current == 1.0.0 ]]; then
  [[ $# == 1 && $v == 1.1.0 ]]
  if [[ $(sql -c "SELECT to_regclass('public.moveclub_live_meals') IS NULL") == t ]]; then
    cat cloudbase/migrations/20261230*.sql | sql -1
  fi
  sql -c 'SELECT guide_pending FROM moveclub_live_users LIMIT 0; SELECT items FROM moveclub_live_meals LIMIT 0'
fi
chmod -R u=rwX,go=rX server web
test ! -e "$root/server/data"
rollback(){
  trap - ERR
  set +e
  for part in server web; do
    if [[ -d "$src/old-$part" ]]; then
      if [[ -d "$root/$part" ]]; then mv "$root/$part" "$src/failed-$part"; fi
      mv "$src/old-$part" "$root/$part"
    fi
  done
  install -m644 "$backup/VERSION" "$root/VERSION"
  systemctl restart moveclub-app
  echo 'Application rolled back. Additive schema retained.' >&2
  exit 1
}
trap rollback ERR
for part in server web; do
  mv "$root/$part" "$src/old-$part"
  mv "$src/$part" "$root/$part"
done
systemctl restart moveclub-app
verify(){
  curl -qfsS --max-time 4 http://127.0.0.1:18791/api/health | grep -F "\"version\": \"$v\"" >/dev/null &&
  curl -qfsS --max-time 4 http://127.0.0.1:18791/meals.js | cmp - "$root/web/meals.js" &&
  curl -qfsS --max-time 4 http://127.0.0.1:18791/admin | cmp - "$root/web/admin.html"
}
for i in {1..20}; do if verify 2>/dev/null; then break; fi; sleep 1; done
verify || rollback
install -m644 VERSION "$root/VERSION"
trap - ERR
echo "Move Club v$v ready. Backup: $backup"
