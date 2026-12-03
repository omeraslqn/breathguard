#!/usr/bin/env bash
# Give the QEMU process (the QNX guest: 2 vCPUs plus QEMU's timer and I/O threads) the last four WSL2 CPUs,
# raise its priority, and move the live-demo processes off those CPUs.
# Run while qnx/wsl/live_demo.sh is up. The guest itself keeps its 2 vCPUs; this only places the host threads.
set -e
N=$(nproc)
if [ "$N" -lt 6 ]; then echo "Only $N WSL2 CPUs: not enough to reserve four."; exit 1; fi
QPID=$(pgrep -f qemu-system | head -1)
[ -z "$QPID" ] && { echo "QEMU is not running."; exit 1; }
[ "$(pgrep -fc qemu-system)" -gt 1 ] && echo "Warning: more than one QEMU instance is running. Stop the stale one."
QC="$((N-4))-$((N-1))"  # last four CPUs: CPU 0 carries most WSL2 interrupts
REST="1-$((N-5))"
echo "WSL2 CPUs: $N | QEMU -> $QC | live-demo processes -> $REST"
sudo taskset -apc "$QC" "$QPID" >/dev/null
for t in /proc/"$QPID"/task/*; do sudo renice -n -15 -p "${t##*/}" >/dev/null; done
for p in $(pgrep -f "bg_live_demo --src linux") $(pgrep -f dashboard/bridge.py) $(pgrep -f vite); do
  sudo taskset -apc "$REST" "$p" >/dev/null 2>&1 || true
done
echo "Done. Restart the QNX bg_live_demo to reset its miss counter."
