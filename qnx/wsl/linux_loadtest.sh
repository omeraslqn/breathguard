#!/usr/bin/env bash
# BreathGuard Linux (WSL2) yuk testi - QNX sanal makinesi KAPALIYKEN calistir
# Kullanim (Ubuntu): bash /mnt/c/Users/osman/Documents/Devpost/linux_loadtest.sh
B="$HOME/breathguard/build-linux/bg_rt_demo"
sudo -v
run() { echo "== $1"; shift; "$@" "$B" | tr '\n' ' '; echo; }
N=$(nproc)
run "Linux idle, RT (chrt -f 80)" sudo chrt -f 80
run "Linux idle, default" env
pids=(); for i in $(seq 1 "$N"); do yes > /dev/null & pids+=($!); done
run "Linux + ${N}x CPU hog, RT (chrt -f 80)" sudo chrt -f 80
run "Linux + ${N}x CPU hog, default" env
kill "${pids[@]}" 2>/dev/null; wait 2>/dev/null
pids=(); ( while :; do dd if=/dev/zero of=/tmp/bg_io.bin bs=64k count=256 oflag=direct 2>/dev/null; rm -f /tmp/bg_io.bin; done ) & pids+=($!)
for i in 1 2; do yes > /dev/null & pids+=($!); done
run "Linux + 2x CPU hog + disk I/O, RT (chrt -f 80)" sudo chrt -f 80
kill "${pids[@]}" 2>/dev/null; wait 2>/dev/null; rm -f /tmp/bg_io.bin
echo "== bitti"
