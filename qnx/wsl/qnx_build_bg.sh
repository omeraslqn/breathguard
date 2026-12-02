#!/usr/bin/env bash
# Build BreathGuard for QNX and WSL2, then stage the QNX files and boot.
set -eo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo_dir=${REPO_DIR:-"$(cd -- "$script_dir/../.." && pwd)"}
sdp_root=${QNX_SDP_ROOT:-"$HOME/qnx800"}
work_dir=${QNX_WORK_DIR:-"$HOME/bg-qnx"}
qnx_build_dir=${QNX_BUILD_DIR:-"$repo_dir/build-qnx"}
linux_build_dir=${LINUX_BUILD_DIR:-"$repo_dir/build-linux"}

if [[ -n "${BUNDLE:-}" ]]; then
    bundle=$BUNDLE
    if [[ "$bundle" != /* ]]; then
        bundle="$PWD/$bundle"
    fi
    if [[ -e "$repo_dir/.git" ]]; then
        git -C "$repo_dir" pull --ff-only "$bundle" "${BUNDLE_REF:-main}"
    else
        git clone -b "${BUNDLE_REF:-main}" -- "$bundle" "$repo_dir"
    fi
fi
git -C "$repo_dir" log -1 --oneline

(
    source "$sdp_root/qnxsdp-env.sh"
    cmake -S "$repo_dir" -B "$qnx_build_dir" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_TOOLCHAIN_FILE="$repo_dir/qnx/cmake/qnx-x86_64.cmake"
    cmake --build "$qnx_build_dir" --parallel
)
(
    unset QNX_HOST QNX_TARGET
    cmake -S "$repo_dir" -B "$linux_build_dir" -DCMAKE_BUILD_TYPE=Release
    cmake --build "$linux_build_dir" --parallel
)

mkdir -p -- "$work_dir/bin"
find "$work_dir/bin/" -mindepth 1 -maxdepth 1 \( -type f -o -type l \) -exec rm -f -- {} +
for binary in ctrl lungd supervisor test_lungd_smoke bg_rt_demo test_boundary_parity \
    supervisor_worker bg_nn_bench bg_live_demo; do
    install -m 0755 -- "$qnx_build_dir/$binary" "$work_dir/bin/"
done
if [[ -f "$repo_dir/colab/export/student_v1.h" ]]; then
    for binary in aid test_nn_student; do
        install -m 0755 -- "$qnx_build_dir/$binary" "$work_dir/bin/"
    done
fi
install -m 0755 -- "$repo_dir/tests/test_supervisor.sh" "$repo_dir/tests/test_aid.sh" "$work_dir/bin/"

bash "$script_dir/qnx_add_files.sh"
