#!/usr/bin/env bash
# Run the WSL2 timer baseline and load probes with the QNX VM stopped.
set -euo pipefail

repo_dir=${REPO_DIR:-"$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"}
build_dir=${LINUX_BUILD_DIR:-"$repo_dir/build-linux"}
demo=${BG_RT_DEMO:-"$build_dir/bg_rt_demo"}
cpu_hogs=${CPU_HOG_COUNT:-$(nproc)}
if [[ ! -x "$demo" ]]; then
    printf 'Build bg_rt_demo first or set BG_RT_DEMO to its path: %s\n' "$demo" >&2
    exit 1
fi
if [[ ! "$cpu_hogs" =~ ^[1-9][0-9]*$ ]]; then
    printf '%s\n' 'CPU_HOG_COUNT must be a positive integer.' >&2
    exit 1
fi

pids=()
scratch_dir=
stop_load() {
    if (("${#pids[@]}" > 0)); then
        kill "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
        pids=()
    fi
}
cleanup() {
    stop_load
    if [[ -n "$scratch_dir" ]]; then
        rm -f -- "$scratch_dir/io.bin"
        rmdir -- "$scratch_dir"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run() {
    printf '\n== %s ==\n' "$1"
    shift
    "$@" "$demo"
}

sudo -v
run 'Linux idle, RT (chrt -f 80)' sudo chrt -f 80
run 'Linux idle, default'

for ((i = 0; i < cpu_hogs; ++i)); do
    yes > /dev/null &
    pids+=("$!")
done
run "Linux + $cpu_hogs CPU hogs, RT (chrt -f 80)" sudo chrt -f 80
run "Linux + $cpu_hogs CPU hogs, default"
stop_load

scratch_dir=$(mktemp -d "${TMPDIR:-/tmp}/bg-linux-load.XXXXXX")
(
    while dd if=/dev/zero of="$scratch_dir/io.bin" bs=64k count=256 oflag=direct 2>/dev/null; do
        :
    done
) &
pids+=("$!")
for i in 1 2; do
    yes > /dev/null &
    pids+=("$!")
done
run 'Linux + 2 CPU hogs + disk I/O, RT (chrt -f 80)' sudo chrt -f 80
