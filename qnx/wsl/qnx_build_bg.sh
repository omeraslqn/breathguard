#!/usr/bin/env bash
# BreathGuard - repoyu WSL'e al, QNX x86_64 + Linux icin derle, QNX imajina ekle ve calistir
# Kullanim (Ubuntu terminalinde): bash /mnt/c/Users/osman/Documents/Devpost/qnx_build_bg.sh
set -eo pipefail
GCM="/mnt/c/Program Files/Git/mingw64/bin/git-credential-manager.exe"
[ -f "$GCM" ] && git config --global credential.helper "\"$GCM\""
git config --global user.name  >/dev/null || git config --global user.name "Omer Faruk Kizilaslanoglu"
git config --global user.email >/dev/null || git config --global user.email "faruk.kizilaslanoglu@gmail.com"

echo "== 1/4 Repo =="
BUNDLE=/mnt/c/Users/osman/Documents/Devpost/breathguard.bundle
if [ -d "$HOME/breathguard/.git" ]; then
  git -C "$HOME/breathguard" pull --ff-only "$BUNDLE" main || true
else
  git clone -b main "$BUNDLE" "$HOME/breathguard"
  git -C "$HOME/breathguard" remote set-url origin https://github.com/omeraslqn/breathguard.git
fi
cd "$HOME/breathguard"; git log --oneline -1

echo "== 2/4 QNX x86_64 derleme =="
source "$HOME/qnx800/qnxsdp-env.sh" > /dev/null
cmake -S . -B build-qnx -DCMAKE_TOOLCHAIN_FILE=qnx/cmake/qnx-x86_64.cmake -DCMAKE_BUILD_TYPE=Release
cmake --build build-qnx -j"$(nproc)"

echo "== 3/4 Linux (WSL2) derleme - karsilastirma icin =="
( unset QNX_HOST QNX_TARGET; env -u QNX_HOST -u QNX_TARGET cmake -S . -B build-linux -DCMAKE_BUILD_TYPE=Release && cmake --build build-linux -j"$(nproc)" )

echo "== 4/4 QNX programlarini imaja hazirla =="
mkdir -p "$HOME/bg-qnx/bin"; rm -f "$HOME"/bg-qnx/bin/*
for b in ctrl lungd supervisor aid test_lungd_smoke bg_rt_demo test_boundary_parity supervisor_worker bg_nn_bench bg_live_demo; do
  [ -f "build-qnx/$b" ] && cp "build-qnx/$b" "$HOME/bg-qnx/bin/" && echo "  + $b"
done
cp tests/test_supervisor.sh tests/test_aid.sh "$HOME/bg-qnx/bin/" 2>/dev/null || true
file "$HOME"/bg-qnx/bin/ctrl 2>/dev/null || true
echo; echo "Sanal makine CPU ayari:"; (cd "$HOME/bg-qnx/vm" && mkqnximage --options 2>/dev/null | grep -iE "cpu|smp|ram|mem" || true)
echo; echo "Simdi imaja ekleyip QNX'i aciyorum..."
bash /mnt/c/Users/osman/Documents/Devpost/qnx_add_files.sh
