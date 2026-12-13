#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
. scripts/env.sh
umask 077
mkdir -p "$D01_RUNTIME" "$D01_SOCKET"
case "${1:-start}" in
 start)
   if [ ! -f "$D01_RUNTIME/postgres/PG_VERSION" ]; then initdb -A trust --no-locale -E UTF8 -U d01 -D "$D01_RUNTIME/postgres" >/dev/null; fi
   if ! pg_ctl -D "$D01_RUNTIME/postgres" status >/dev/null; then
     pg_ctl -D "$D01_RUNTIME/postgres" -l "$D01_RUNTIME/postgres.log" -o "-k $D01_SOCKET -p 48212 -c listen_addresses='' -c unix_socket_permissions=0700" -w start
   fi
   if ! psql -h "$D01_SOCKET" -p 48212 -U d01 -d postgres -Atc "select datname from pg_database where datname='atelier'" | grep -qx atelier; then
      createdb -h "$D01_SOCKET" -p 48212 -U d01 atelier
   fi
   python services/core/db.py ;;
 stop) pg_ctl -D "$D01_RUNTIME/postgres" -w stop ;;
 *) exit 2 ;;
esac
