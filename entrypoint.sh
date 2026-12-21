#!/usr/bin/env bash
# eclipse-entrypoint.sh — Docker entrypoint for eclipse-cli
#
# If a volume is mounted at /data, use it as ECLIPSE_DATA_DIR.
# On first run, seed it from the bundled dataset so `eclipse init --force`
# updates persist across container restarts.
set -e

if [ -d /data ] && [ -w /data ]; then
    if [ ! -f /data/master/eclipse_master.tsv.gz ]; then
        if [ -d /usr/local/share/eclipse/data ]; then
            echo "Seeding /data from bundled ECLIPSE dataset..." >&2
            cp -r /usr/local/share/eclipse/data/. /data/
            echo "Seed complete." >&2
        fi
    fi
    export ECLIPSE_DATA_DIR=/data
fi

exec eclipse "$@"
