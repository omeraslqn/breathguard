#!/usr/bin/env bash
# BreathGuard - derlenmis QNX programlarini imaja ekle, imaji yeniden olustur ve calistir
# Kullanim (YENI bir Ubuntu sekmesinde): bash /mnt/c/Users/osman/Documents/Devpost/qnx_add_files.sh
set -eo pipefail
source "$HOME/qnx800/qnxsdp-env.sh" > /dev/null
cd "$HOME/bg-qnx/vm"
mkqnximage --stop 2>/dev/null || true
sleep 2
mkdir -p local/snippets
: > local/snippets/data_files.custom
for f in "$HOME"/bg-qnx/hello "$HOME"/bg-qnx/bin/* /mnt/c/Users/osman/Documents/Devpost/qnx_guest/*; do
  [ -f "$f" ] && echo "[perms=0755] $(basename "$f") = $f" >> local/snippets/data_files.custom
done
echo "Imaja eklenecek dosyalar:"; cat local/snippets/data_files.custom
mkqnximage --build
echo; echo "QNX aciliyor. Acilinca konsola yaz:  /data/hello   (bulunamazsa: find / -name hello)"
mkqnximage --run
