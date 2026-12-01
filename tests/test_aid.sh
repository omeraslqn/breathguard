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
    exec 3<&-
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
# Signal as soon as READY, BEGIN and RESULT arrive. The test timeout is
# shorter than the 60 s release period, so a lost wakeup fails the test.
start env BG_AID_PERIOD_MS=60000 "$aid" 1
dd bs=24 count=3 <&3 >"$dir/records" 2>/dev/null
kill -TERM "$pid"
cat <&3 >>"$dir/records"
wait "$pid"
pid=
exec 3<&-
bytes=$(($(wc -c <"$dir/records")))
[ "$bytes" -ge 72 ]
[ $((bytes % 24)) -eq 0 ]

# Demo windows: a killed detector is replaced and gives a fresh result.
start "$supervisor" "$aid"
expect 'spawn generation=1 pid=*'
first_worker=${line##*pid=}
expect 'result generation=1 breath=1 class=2'
kill -KILL "$first_worker"
expect 'fault generation=1 reason=* result=unavailable' 'result generation=1 *'
expect 'reaped generation=1'
expect 'spawn generation=2 pid=*'
expect 'ready generation=2 fault_to_ready_ms=*'
expect 'result generation=2 breath=1 class=2 fault_to_fresh_ms=*'
stop

# A is all zeros. B has constant pressure (0x41414141, about 12.08 cmH2O
# in either byte order) and zeros in the other three channels.
dd if=/dev/zero bs=4800 count=1 >"$dir/windows" 2>/dev/null
dd if=/dev/zero bs=1200 count=1 2>/dev/null | LC_ALL=C tr '\000' 'A' >>"$dir/windows"
dd if=/dev/zero bs=1200 count=3 >>"$dir/windows" 2>/dev/null
start env BG_AID_WINDOWS="$dir/windows" BG_AID_PERIOD_MS=20 "$supervisor" "$aid"
expect 'spawn generation=1 pid=*'
expect 'result generation=1 breath=1 class=1'
expect 'result generation=1 breath=2 class=0'
expect 'result generation=1 breath=3 class=1'
stop

# Both invalid sources must end supervision on the first pre-READY setup exit.
dd if=/dev/zero of="$dir/partial" bs=4801 count=1 2>/dev/null
mkfifo "$dir/writerless"
for source in "$dir/partial" "$dir/writerless"; do
    start env BG_AID_WINDOWS="$source" "$supervisor" "$aid"
    expect 'spawn generation=1 pid=*'
    if IFS= read -r line <&3; then
        echo "Unexpected event for $source: $line" >&2
        exit 1
    fi
    status=0
    wait "$pid" || status=$?
    pid=
    exec 3<&-
    [ "$status" -eq 1 ]
done
