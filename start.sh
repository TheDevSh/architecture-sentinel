#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
source scripts/app-process.sh
app_init start "$@"
command -v curl >/dev/null 2>&1 || app_error "Install curl to check application health."

healthy() {
    local response
    response=$(curl --noproxy '*' -fsS --max-time 1 "$APP_URL/health/" 2>/dev/null) ||
        return 1
    [[ $response == '{"status":"ok","service":"arch-sentinel"}' ]]
}

app_check_port
if [[ -n $APP_PID ]]; then
    deadline=$((SECONDS + 30))
    while (( SECONDS < deadline )); do
        if healthy; then
            printf 'Arch Sentinel is already running at %s\n' "$APP_URL"
            exit 0
        fi
        sleep 1
    done
    app_error "Arch Sentinel is listening on port $APP_PORT but did not become healthy."
elif [[ -n $APP_LISTENERS ]]; then
    app_error "Port $APP_PORT is already in use by another process. Try ./start.sh with a different port."
fi

command -v uv >/dev/null 2>&1 || app_error "Install uv before starting Arch Sentinel."
uv run python - <<'PY'
from app.config import validate_provider_keys

try:
    validate_provider_keys()
except RuntimeError as exc:
    raise SystemExit(str(exc)) from None
PY

log_dir="$APP_ROOT/.cache/arch-sentinel"
mkdir -p -- "$log_dir"
log_file="$log_dir/uvicorn-$APP_PORT.log"
nohup uv run uvicorn app.main:app --reload --host 127.0.0.1 --port "$APP_PORT" \
    </dev/null >"$log_file" 2>&1 &
launcher=$!

deadline=$((SECONDS + 30))
while (( SECONDS < deadline )); do
    if ! kill -0 "$launcher" 2>/dev/null; then
        app_error "Arch Sentinel exited during startup. See $log_file"
    fi
    if healthy; then
        app_check_port
        if [[ -n $APP_PID ]]; then
            printf 'Arch Sentinel is running at %s\nLogs: %s\n' "$APP_URL" "$log_file"
            exit 0
        fi
    fi
    sleep 1
done

kill -TERM "$launcher" 2>/dev/null || true
app_error "Arch Sentinel did not become healthy within 30 seconds. See $log_file"
