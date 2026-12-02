#!/usr/bin/env bash
# BreathGuard - QNX 8.0 QEMU sanal makinesini olustur + calistir + hello world
# Kullanim (Ubuntu terminalinde): bash /mnt/c/Users/osman/Documents/Devpost/qnx_vm.sh
set -eo pipefail
source "$HOME/qnx800/qnxsdp-env.sh"
echo "QNX_HOST=$QNX_HOST"

# 1) hello world'u QNX x86_64 icin derle
mkdir -p "$HOME/bg-qnx" && cd "$HOME/bg-qnx"
cat > hello.c <<'C'
#include <stdio.h>
#include <sys/utsname.h>
int main(void){struct utsname u; uname(&u);
  printf("BreathGuard hello from %s %s (%s)\n", u.sysname, u.release, u.machine); return 0;}
C
qcc -Vgcc_ntox86_64 -o hello hello.c
file hello || true

# 2) QEMU imaji (ilk calistirmada olusturur; ag icin sudo sifresi isteyebilir)
mkdir -p "$HOME/bg-qnx/vm" && cd "$HOME/bg-qnx/vm"
mkqnximage --type=qemu --arch=x86_64 --hostname=breathguard --build
echo
echo "Imaj hazir. Calistirmak icin:  cd ~/bg-qnx/vm && mkqnximage --run"
echo "Durdurmak icin:               cd ~/bg-qnx/vm && mkqnximage --stop"
mkqnximage --getip 2>/dev/null || true
