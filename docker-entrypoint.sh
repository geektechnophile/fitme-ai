#!/bin/sh
# fitme long-running images (Dockerfile.server / Dockerfile.api): hand the
# data volume to the unprivileged runtime user, then drop privileges.
#
# The chown only walks the volume when something is not already owned by
# appuser (first boot on a volume created by the old root images, or a
# bind-mounted host directory). When the container itself starts as a
# non-root user (`docker run --user ...`), privileges are already dropped
# and the command runs directly.
set -e

if [ "$(id -u)" = "0" ]; then
    if [ -d /data ] && { [ "$(stat -c %u /data 2>/dev/null || echo 0)" != "10001" ] \
        || [ -n "$(find /data -maxdepth 2 ! -user appuser -print -quit 2>/dev/null)" ]; }; then
        chown -R appuser:appuser /data 2>/dev/null || true
    fi
    exec runuser -u appuser -- "$@"
fi

exec "$@"
