#!/bin/sh
# Run the detector standalone and under the supervisor, then check recovery.
set -eu
supervisor=$1
aid=$2
dir=$(mktemp -d)
pid=
timer=
helper=
stage=setup
fail() { echo "test_aid: $stage: $*" >&2; exit 1; }

cleanup() {
    if [ -n "$timer" ]; then
        kill -TERM "$timer" 2>/dev/null || :
        wait "$timer" 2>/dev/null || :
    fi
    if [ -n "$helper" ]; then
        kill -KILL "$helper" 2>/dev/null || :
        wait "$helper" 2>/dev/null || :
    fi
    if [ -n "$pid" ]; then
        # Give the supervisor a chance to reap its worker before escalation.
        if kill -TERM "$pid" 2>/dev/null; then
            sleep 1
            kill -KILL "$pid" 2>/dev/null || :
        fi
        wait "$pid" 2>/dev/null || :
    fi
    rm -f "$dir"/*
    rmdir "$dir"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
trap 'echo "test_aid: timed out during $stage" >&2; exit 124' USR1

# Cover a hung wait across the whole run when invoked directly on the guest.
# On a slow guest exceeding ~6 s total runtime, raise this to 20 s (and CTest TIMEOUT to 30 s).
owner=$$
(
    sleep 8 &
    delay=$!
    trap 'kill "$delay" 2>/dev/null || :; wait "$delay" 2>/dev/null || :; exit 0' TERM
    wait "$delay"
    kill -USR1 "$owner"
) </dev/null &
timer=$!

# A shell can defer traps while a foreground utility runs. Use interruptible
# wait for helpers too, and supply stdin explicitly for background commands.
run_tool() {
    input=$1
    shift
    "$@" <"$input" &
    helper=$!
    wait "$helper" || fail "$1 exited $?"
    helper=
}

terminate_child() {
    stage="$stage (SIGTERM exit)"
    kill -TERM "$pid"
    wait "$pid" || fail "child exited $?"
    pid=
}

# Read only finite regular files. Keep binary records out of shell variables.
check_record() {
    offset=$1
    expected=$2
    run_tool "$dir/records" od -An -j "$offset" -N 16 -tu8 >"$dir/fields"
    read -r generation breath <"$dir/fields"
    run_tool "$dir/records" od -An -j "$((offset + 16))" -N 8 -tu4 >"$dir/fields"
    read -r event class <"$dir/fields"
    actual="$generation $breath $event $class"
    [ "$actual" = "$expected" ] || fail "at byte $offset expected [$expected], got [$actual]"
}

record_size() {
    run_tool "$dir/records" wc -c >"$dir/size"
    read -r bytes <"$dir/size"
}

stage='standalone READY/BEGIN/RESULT'
# QNX ksh returns 1 when unsetting a variable that was never set; keep set -e quiet.
unset BG_AID_WINDOWS BG_AID_PERIOD_MS 2>/dev/null || :
: >"$dir/records"
BG_AID_PERIOD_MS=60000 "$aid" 1 >"$dir/records" &
pid=$!
while record_size && [ "$bytes" -lt 72 ]; do
    kill -0 "$pid" 2>/dev/null || fail 'aid exited before writing three records'
    sleep 1 || fail 'startup poll interrupted'
done
terminate_child
record_size
[ "$bytes" -eq 72 ] || fail 'expected exactly three records'
# Each tuple is generation, breath, event, class.
check_record 0  '1 0 1 0'
check_record 24 '1 1 2 0'
check_record 48 '1 1 3 2'

start_supervisor() {
    : >"$dir/events"
    "$supervisor" "$aid" >"$dir/events" &
    pid=$!
    exec <"$dir/events"
}

# The supervisor flushes each complete event line. At the current end of
# the log the next poll resumes at the same offset.
expect() {
    while :; do
        if IFS= read -r line; then
            echo "$line"
            case "$line" in $1) return 0 ;; esac
            if [ -n "${2:-}" ]; then
                case "$line" in $2) continue ;; esac
            fi
            fail "expected $1"
        fi
        [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null || fail "missing $1"
        sleep 1 || fail 'event poll interrupted'
    done
}

stage='demo recovery'
start_supervisor
expect 'spawn generation=1 pid=*'
first_worker=${line##*pid=}
expect 'result generation=1 breath=1 class=2'
kill -KILL "$first_worker"
expect 'fault generation=1 reason=* result=unavailable' 'result generation=1 *'
expect 'reaped generation=1'
expect 'spawn generation=2 pid=*'
expect 'ready generation=2 fault_to_ready_ms=*'
expect 'result generation=2 breath=1 class=2 fault_to_fresh_ms=*'
terminate_child

# A is all zeros. B has constant pressure (0x41414141, about 12.08 cmH2O
# in either byte order) and zeros in the other three channels.
stage='file replay'
run_tool /dev/zero dd bs=4800 count=1 >"$dir/windows"
run_tool /dev/zero dd bs=1200 count=1 >"$dir/channel"
LC_ALL=C run_tool "$dir/channel" tr '\000' 'A' >>"$dir/windows"
run_tool /dev/zero dd bs=1200 count=3 >>"$dir/windows"
export BG_AID_WINDOWS="$dir/windows" BG_AID_PERIOD_MS=20
start_supervisor
expect 'spawn generation=1 pid=*'
expect 'result generation=1 breath=1 class=1'
expect 'result generation=1 breath=2 class=0'
expect 'result generation=1 breath=3 class=1'
terminate_child

# Both invalid sources must end supervision on the first pre-READY setup exit.
run_tool /dev/zero dd bs=4801 count=1 >"$dir/partial"
mkfifo "$dir/writerless"
for source in "$dir/partial" "$dir/writerless"; do
    stage="setup rejection of $source"
    BG_AID_WINDOWS=$source
    start_supervisor
    status=0
    wait "$pid" || status=$?
    pid=
    [ "$status" -eq 1 ] || fail "supervisor exited $status"
    expect 'spawn generation=1 pid=*'
    if IFS= read -r line; then
        fail "unexpected event: $line"
    fi
done
