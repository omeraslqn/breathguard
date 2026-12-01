#!/bin/sh
# Verify that supervisor logs lungd backup entry once per outage with the observed tick.
# Host-only (CTest): fractional `sleep 0.05` is not POSIX; it spans several 10 ms supervisor polls.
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
    rm -f "$dir/events" "$dir/lung.tmp" "$dir/lung"
    rmdir "$dir" 2>/dev/null || true
}
trap cleanup EXIT

cat >"$dir/lung" <<'EOF'
tick=100 p_aw_cmH2O=5.000000 flow_Lps=0.000000 phase=0 backup=0 omitted=0 bad_commands=0 full_samples=0 send_errors=0 signal_overruns=0
EOF

mkfifo "$dir/events"
"$supervisor" "$worker" "$dir/lung" >"$dir/events" &
pid=$!

expect() {
    IFS= read -r line || { echo "Missing event: $1" >&2; exit 1; }
    echo "$line"
    case "$line" in
        $1) ;;
        *) echo "Expected: $1" >&2; exit 1 ;;
    esac
}

update_lung() {
    printf 'tick=%s p_aw_cmH2O=12.000000 flow_Lps=0.400000 phase=1 backup=%s omitted=0 bad_commands=1 full_samples=0 send_errors=0 signal_overruns=0\n' \
        "$1" "$2" >"$dir/lung.tmp"
    mv "$dir/lung.tmp" "$dir/lung"
}

{
    expect 'spawn generation=1 pid=*'
    expect 'result generation=1 breath=1 class=0'
    update_lung 2680 1
    expect 'backup source=lungd observed_tick=2680'
    update_lung 2690 1
    sleep 0.05
    update_lung 2700 1
    sleep 0.05
    kill -TERM "$pid"
    if IFS= read -r extra; then
        echo "Unexpected extra event: $extra" >&2
        exit 1
    fi
} <"$dir/events"
wait "$pid"
pid=
