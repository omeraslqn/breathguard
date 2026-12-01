#!/bin/sh
# Exercise the public worker protocol and check each observed recovery in order.
set -eu
supervisor=$1
worker=$2
dir=$(mktemp -d)
pid=
cleanup() {
    if [ -n "$pid" ]; then
        kill -TERM "$pid" 2>/dev/null || true
        wait "$pid" || true
    fi
    rm -rf "$dir"
}
trap cleanup EXIT
mkfifo "$dir/events"
"$supervisor" "$worker" >"$dir/events" &
pid=$!

expect() {
    IFS= read -r line || { echo "Missing event: $1" >&2; exit 1; }
    echo "$line"
    case "$line" in
        $1) ;;
        *) echo "Expected: $1" >&2; exit 1 ;;
    esac
}

{
    expect 'spawn generation=1 pid=*'
    first_worker=${line##*pid=}
    expect 'result generation=1 breath=1 class=0'
    kill -KILL "$first_worker"
    expect 'fault generation=1 reason=* result=unavailable'
    expect 'reaped generation=1'
    expect 'spawn generation=2 pid=*'
    expect 'ready generation=2 fault_to_ready_ms=*'
    expect 'fault generation=2 reason=stall result=unavailable'
    expect 'reaped generation=2'
    expect 'spawn generation=3 pid=*'
    expect 'ready generation=3 fault_to_ready_ms=*'
    expect 'fault generation=3 reason=* result=unavailable'
    expect 'reaped generation=3'
    expect 'spawn generation=4 pid=*'
    expect 'ready generation=4 fault_to_ready_ms=*'
    expect 'result generation=4 breath=4 class=0 fault_to_fresh_ms=*'
} <"$dir/events"
kill -TERM "$pid"
wait "$pid"
pid=

# The launcher's pre-READY exit 126 must still terminate supervision.
if "$supervisor" "$dir/missing-worker" >"$dir/setup"; then
    echo 'Expected a fatal worker setup error' >&2
    exit 1
fi
[ "$(wc -l <"$dir/setup")" -eq 1 ]
