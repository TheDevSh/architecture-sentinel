# Shared by start.sh and stop.sh. Source this from the repository root.

app_error() {
    printf '%s\n' "$*" >&2
    exit 1
}

app_init() {
    local action=$1
    shift
    local usage="Usage: ./$action.sh [PORT] (default: 8000)"
    if [[ $# -eq 1 && ( $1 == --help || $1 == -h ) ]]; then
        printf '%s\n' "$usage"
        exit 0
    fi
    [[ $# -le 1 ]] || app_error "$usage"
    APP_PORT=${1-8000}
    if [[ ! $APP_PORT =~ ^[1-9][0-9]{0,4}$ ]] || (( APP_PORT > 65535 )); then
        app_error "Invalid port '$APP_PORT'. Use an integer from 1 to 65535."
    fi
    APP_ROOT=$(pwd -P)
    APP_URL="http://127.0.0.1:$APP_PORT"
}

app_owns_process() {
    local pid=$1 args cwd
    args=$(ps -ww -p "$pid" -o args= 2>/dev/null) || return 1
    [[ $args =~ (^|[[:space:]/])uvicorn[[:space:]] &&
       $args =~ (^|[[:space:]])app\.main:app([[:space:]]|$) ]] || return 1
    if [[ -d /proc ]]; then
        cwd=$(readlink "/proc/$pid/cwd" 2>/dev/null) || return 1
    else
        cwd=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | awk '/^n/ {print substr($0, 2)}') ||
            return 1
    fi
    [[ $cwd == "$APP_ROOT" ]]
}

app_check_port() {
    local remaining pids='' pid parent lsof_status=0
    if command -v ss >/dev/null 2>&1; then
        APP_LISTENERS=$(ss -H -ltnp "sport = :$APP_PORT") ||
            app_error "Could not inspect port $APP_PORT with ss."
        remaining=$APP_LISTENERS
        while [[ $remaining =~ pid=([0-9]+) ]]; do
            pids+="${BASH_REMATCH[1]}"$'\n'
            remaining=${remaining#*"${BASH_REMATCH[0]}"}
        done
    elif command -v lsof >/dev/null 2>&1; then
        APP_LISTENERS=$(lsof -nP -t -iTCP:"$APP_PORT" -sTCP:LISTEN) || lsof_status=$?
        (( lsof_status <= 1 )) || app_error "Could not inspect port $APP_PORT with lsof."
        pids=$APP_LISTENERS
    else
        app_error "Install ss (Linux) or lsof to identify the server on port $APP_PORT."
    fi

    APP_PID=''
    while IFS= read -r pid; do
        [[ $pid =~ ^[0-9]+$ ]] || continue
        if app_owns_process "$pid"; then
            APP_PID=$pid
            return
        fi
        # A reload worker may hold the socket while its Uvicorn parent owns it.
        parent=$(ps -p "$pid" -o ppid= 2>/dev/null) || continue
        parent=${parent//[[:space:]]/}
        if [[ $parent =~ ^[0-9]+$ ]] && app_owns_process "$parent"; then
            APP_PID=$parent
            return
        fi
    done <<< "$pids"
}
