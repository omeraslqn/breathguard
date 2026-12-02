#!/bin/sh
# Run the idle timer benchmark and load probes from the QNX console.
set -eu

demo=${BG_RT_DEMO:-"${GUEST_DATA_DIR:-/data}/bg_rt_demo"}
cpu_hogs=${CPU_HOG_COUNT:-4}
if [ ! -x "$demo" ]; then
    printf 'Stage bg_rt_demo in the guest or set BG_RT_DEMO to its path: %s\n' "$demo" >&2
    exit 1
fi
case "$cpu_hogs" in
    0*|*[!0-9]*)
        printf '%s\n' 'CPU_HOG_COUNT must be a positive integer.' >&2
        exit 1
        ;;
esac

pids=
scratch_dir=
stop_load() {
    for pid in $pids; do
        kill "$pid" 2>/dev/null || true
    done
    for pid in $pids; do
        wait "$pid" 2>/dev/null || true
    done
    pids=
}
cleanup() {
    stop_load
    if [ -n "$scratch_dir" ]; then
        rm -f "$scratch_dir/io.bin"
        rmdir "$scratch_dir"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run() {
    printf '\n== %s ==\n' "$1"
    shift
    "$demo" ${1+"$@"}  # QNX ksh: "$@" with no args trips set -u
}
start_hogs() {
    remaining=$1
    while [ "$remaining" -gt 0 ]; do
        (while :; do :; done) &
        pids="$pids $!"
        remaining=$((remaining - 1))
    done
}

run 'QNX idle, RT'
start_hogs "$cpu_hogs"
run "QNX + $cpu_hogs CPU hogs, RT"
run "QNX + $cpu_hogs CPU hogs, default priority" --no-rt
stop_load

scratch_dir=$(mktemp -d "${TMPDIR:-/tmp}/bg-qnx-load.XXXXXX")
(
    while dd if=/dev/zero of="$scratch_dir/io.bin" bs=64k count=256 2>/dev/null; do
        :
    done
) &
pids="$pids $!"
start_hogs 2
run 'QNX + 2 CPU hogs + disk I/O, RT'
