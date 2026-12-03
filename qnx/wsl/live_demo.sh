#!/usr/bin/env bash
# Live split-screen dashboard in WSL2: bridge + Vite panel + the Linux comparison loop.
# Usage: bash qnx/wsl/live_demo.sh [QNX_IP]      Press Enter in this window to stop.
# Then start the QNX side in the guest console (command printed below).
set -e
sudo -v  # ask for the password once, up front
REPO=${BG_REPO:-$(cd "$(dirname "$0")/../.." && pwd)}
QNX_BIN=${BG_QNX_BIN:-$HOME/bg-qnx/bin}
# The guest can get a new DHCP lease on every boot: take the newest one.
QNX_IP=${1:-$(virsh net-dhcp-leases "${LIBVIRT_NETWORK:-default}" 2>/dev/null | awk '/ipv4/{ip=$5} END{sub("/.*","",ip); print ip}')}
QNX_IP=${QNX_IP:-192.168.122.121}
HOST_IP=${BG_HOST_IP:-192.168.122.1}
echo "QNX guest: $QNX_IP"
cd "$REPO"
command -v npm >/dev/null || sudo apt install -y nodejs npm
python3 -c "import websockets" 2>/dev/null || sudo apt install -y python3-websockets
[ -d dashboard/web/node_modules ] || npm --prefix dashboard/web ci

pkill -f "dashboard/bridge.py" 2>/dev/null || true
pkill -f "vite" 2>/dev/null || true
sudo pkill -f "bg_live_demo --src linux" 2>/dev/null || true

python3 dashboard/bridge.py --udp-port 5005 --cmd-host "$QNX_IP" --cmd-port 5006 \
  --cmd-also 127.0.0.1:5007 > /tmp/bg_bridge.log 2>&1 &
npm --prefix dashboard/web run dev -- --host 127.0.0.1 --port 5173 --strictPort > /tmp/bg_vite.log 2>&1 &
# Linux runs at real-time priority like the QNX loop (FIFO 80, as in the T-001 table). Needs 47870c1+.
sudo chrt -f 80 ./build-linux/bg_live_demo --src linux --host 127.0.0.1 --port 5005 --fault-bind 127.0.0.1 \
  --fault-port 5007 --seed 17 --duration 0 2>/tmp/bg_linux_live.log &
sleep 4

echo
head -1 /tmp/bg_bridge.log
if strings "$QNX_BIN/bg_live_demo" 2>/dev/null | grep -q ai_paused_sim; then
  echo "QNX build includes the student model (Kill AI works)."
else
  echo "QNX build lacks the student model: Kill AI has no effect on QNX. Rebuild with colab/export/student_v1.h."
fi
echo
echo "Panel: http://127.0.0.1:5173"
echo "In the QNX guest console:"
echo "  cd /data && ./bg_live_demo --src qnx --host $HOST_IP --port 5005 --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 0"
echo "Optional: in another WSL2 tab, run qnx/wsl/pin_cores.sh"
echo
echo "Linux side running. Press Enter to stop."
read -r _
sudo pkill -f "bg_live_demo --src linux" 2>/dev/null || true
pkill -f "dashboard/bridge.py" 2>/dev/null || true
pkill -f "vite" 2>/dev/null || true
tail -2 /tmp/bg_linux_live.log
