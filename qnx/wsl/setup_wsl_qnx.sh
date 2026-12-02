#!/usr/bin/env bash
# BreathGuard — WSL2 Ubuntu icinde QNX SDP 8.0 + QEMU kurulumu
# Kullanim (Ubuntu terminalinde):  bash /mnt/c/Users/osman/Documents/Devpost/setup_wsl_qnx.sh
set -euo pipefail

echo "== 1/5 Paketler (sudo sifresi istenecek) =="
sudo apt update
sudo apt install -y qemu-system-x86 qemu-utils bridge-utils net-tools \
  libvirt-clients libvirt-daemon-system default-jre libswt-gtk-4-java \
  git build-essential cmake python3-pip rt-tests
sudo usermod -aG kvm "$USER" || true

echo "== 2/5 KVM kontrolu =="
if [ -e /dev/kvm ]; then echo "KVM VAR (hizli QEMU)"; else echo "UYARI: /dev/kvm yok, QEMU yavas calisir"; fi

echo "== 3/5 QNX Software Center (Linux) =="
INST=$(ls /mnt/c/Users/osman/Downloads/qnx-setup-*-linux.run 2>/dev/null | tail -n1 || true)
if [ -z "$INST" ]; then
  echo "HATA: Indirilenler klasorunde qnx-setup-*-linux.run bulunamadi. Once Linux Hosts surumunu indir."; exit 1
fi
if [ ! -x "$HOME/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt" ]; then
  cp "$INST" "$HOME/" && chmod +x "$HOME/$(basename "$INST")"
  echo "Lisans sorusu gelirse kabul et (varsayilan klasor: ~/qnx/qnxsoftwarecenter)."
  "$HOME/$(basename "$INST")"
fi

echo "== 4/5 QNX SDP 8.0 kurulumu (myQNX bilgileri sadece bu terminalde kullanilir, kaydedilmez) =="
if [ ! -f "$HOME/qnx800/qnxsdp-env.sh" ]; then
  read -rp "myQNX e-posta [Enter = faruk.kizilaslanoglu@gmail.com]: " QNX_USER
  QNX_USER=$(printf '%s' "$QNX_USER" | LC_ALL=C tr -cd '[:print:]' | tr -d ' ')
  case "$QNX_USER" in *@gmail.com|*@*.*) ;; *) QNX_USER="faruk.kizilaslanoglu@gmail.com";; esac
  echo "Kullanilan e-posta: $QNX_USER"
  read -rsp "myQNX sifre: " QNX_PASS; echo
  "$HOME/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt" -myqnx.user "$QNX_USER" -myqnx.password "$QNX_PASS" \
    -cleanInstall -mirrorBaseline qnx800 -installBaseline com.qnx.qnx800 -destination "$HOME/qnx800"
  unset QNX_PASS
fi

echo "== 5/5 Dogrulama =="
source "$HOME/qnx800/qnxsdp-env.sh"
qcc 2>&1 | head -n1 || true
which mkqnximage && echo "TAMAM: SDP + mkqnximage hazir."
