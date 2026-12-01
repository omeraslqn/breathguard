#!/bin/sh
# Run the detector standalone and under the supervisor, then check recovery.
set -eu
supervisor=$1
aid=$2
dir=$(mktemp -d)
pid=
cleanup() {
    if [ -n "$pid" ]; then
        kill -TERM "$pid" 2>/dev/null || true
        wait "$pid" || true
    fi
    exec 3<&- 2>/dev/null || true
    rm -f "$dir"/*
    rmdir "$dir"
}
trap cleanup EXIT
mkfifo "$dir/events"

# Hold the FIFO open until the supervisor exits, so later events never hit SIGPIPE.
start() {
    "$@" >"$dir/events" &
    pid=$!
    exec 3<"$dir/events"
}
stop() {
    kill -TERM "$pid"
    wait "$pid"
    pid=
    exec 3<&-
}
# expect PATTERN [SKIP]: the next event not matching SKIP must match PATTERN.
expect() {
    while IFS= read -r line <&3; do
        echo "$line"
        case "$line" in $1) return ;; esac
        if [ -n "${2:-}" ]; then
            case "$line" in $2) continue ;; esac
        fi
        echo "Expected: $1" >&2
        exit 1
    done
    echo "Missing event: $1" >&2
    exit 1
}
class='class=[0-4]'

# Standalone: SIGTERM is a clean exit after whole 24-byte records.
"$aid" 1 >"$dir/records" &
pid=$!
sleep 1
kill -TERM "$pid"
wait "$pid"
pid=
bytes=$(($(wc -c <"$dir/records")))
[ "$bytes" -ge 72 ] && [ $((bytes % 24)) -eq 0 ]

# Demo windows: a killed detector is replaced and gives a fresh result.
start "$supervisor" "$aid"
expect 'spawn generation=1 pid=*'
first_worker=${line##*pid=}
expect "result generation=1 breath=1 $class"
kill -KILL "$first_worker"
expect 'fault generation=1 reason=* result=unavailable' 'result generation=1 *'
expect 'reaped generation=1'
expect 'spawn generation=2 pid=*'
expect 'ready generation=2 fault_to_ready_ms=*'
expect "result generation=2 breath=1 $class fault_to_fresh_ms=*"
stop

# Physical windows from a file replay in a loop.
dd if=/dev/zero of="$dir/windows" bs=4800 count=2 2>/dev/null
start env BG_AID_WINDOWS="$dir/windows" BG_AID_PERIOD_MS=20 "$supervisor" "$aid"
expect 'spawn generation=1 pid=*'
expect "result generation=1 breath=1 $class"
expect "result generation=1 breath=2 $class"
expect "result generation=1 breath=3 $class"
stop

# A partial window is a setup error, so supervision stops instead of looping.
dd if=/dev/zero of="$dir/partial" bs=4801 count=1 2>/dev/null
if BG_AID_WINDOWS="$dir/partial" "$supervisor" "$aid" >/dev/null 2>&1; then
    echo 'Expected a fatal setup error for a partial window file' >&2
    exit 1
fi
