#!/bin/sh
# BreathGuard QNX yuk testi (QNX konsolunda: cd /data && sh loadtest.sh)
cd /data
run() { echo "== $1"; ./bg_rt_demo | tr '\n' ' '; echo; }
run "QNX idle"
pids=""
for i in 1 2 3 4; do ( while :; do :; done ) & pids="$pids $!"; done
run "QNX + 4x CPU hog (normal priority)"
kill $pids 2>/dev/null; wait 2>/dev/null
pids=""
( while :; do dd if=/dev/zero of=/tmp/bg_io.bin bs=64k count=256 2>/dev/null; rm -f /tmp/bg_io.bin; done ) & pids="$pids $!"
for i in 1 2; do ( while :; do :; done ) & pids="$pids $!"; done
run "QNX + 2x CPU hog + disk I/O loop"
kill $pids 2>/dev/null; wait 2>/dev/null; rm -f /tmp/bg_io.bin
echo "== bitti"
