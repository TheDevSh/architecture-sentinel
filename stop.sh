#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
source scripts/app-process.sh
app_init stop "$@"

app_check_port
if [[ -z $APP_PID ]]; then
    if [[ -n $APP_LISTENERS ]]; then
        app_error "Port $APP_PORT is in use, but not by Arch Sentinel from this checkout. Nothing stopped."
    fi
    printf 'Arch Sentinel is not running on port %s\n' "$APP_PORT"
    exit 0
fi

pid=$APP_PID
kill -TERM "$pid" || app_error "Could not signal Arch Sentinel on port $APP_PORT."
deadline=$((SECONDS + 30))
while (( SECONDS < deadline )); do
    app_check_port
    if [[ -z $APP_PID ]] && ! app_owns_process "$pid"; then
        printf 'Arch Sentinel stopped on port %s\n' "$APP_PORT"
        exit 0
    fi
    sleep 1
done

app_error "Arch Sentinel did not shut down within 30 seconds on port $APP_PORT."
