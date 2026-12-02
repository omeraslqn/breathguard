#!/usr/bin/env bash
# Build a QNX x86-64 hello program and initialize its QEMU image.
set -eo pipefail

sdp_root=${QNX_SDP_ROOT:-"$HOME/qnx800"}
work_dir=${QNX_WORK_DIR:-"$HOME/bg-qnx"}
source "$sdp_root/qnxsdp-env.sh"

mkdir -p -- "$work_dir/vm"
cd -- "$work_dir"
cat > hello.c <<'C'
#include <stdio.h>
#include <sys/utsname.h>

int main(void)
{
    struct utsname info;
    if (uname(&info) == -1)
        return 1;
    printf("BreathGuard hello from %s %s (%s)\n", info.sysname, info.release, info.machine);
    return 0;
}
C
qcc -Vgcc_ntox86_64 -std=c11 -Wall -Wextra -o hello hello.c
file hello

cd vm
mkqnximage --type=qemu --arch=x86_64 --hostname=breathguard --build "$@"
printf 'Image built in %s. Run qnx_build_bg.sh to stage the binaries and boot.\n' "$PWD"
