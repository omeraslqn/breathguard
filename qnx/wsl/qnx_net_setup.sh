#!/usr/bin/env bash
# BreathGuard - QNX QEMU sanal makinesine ag (virbr0 koprusu + DHCP), QNX dokumanindaki yontem
# Kullanim (Ubuntu, QNX KAPALIYKEN): bash /mnt/c/Users/osman/Documents/Devpost/qnx_net_setup.sh
set -e
sudo -v
sudo apt install -y libvirt-daemon-system dnsmasq-base qemu-system-x86 >/dev/null
sudo systemctl enable --now libvirtd 2>/dev/null || sudo service libvirtd start
sudo virsh net-autostart default >/dev/null 2>&1 || true
sudo virsh net-start default 2>/dev/null || true
sudo mkdir -p /etc/qemu /usr/local/etc/qemu
echo "allow virbr0" | sudo tee /etc/qemu/bridge.conf >/dev/null
sudo ln -sf /etc/qemu/bridge.conf /usr/local/etc/qemu/bridge.conf
for h in /usr/lib/qemu/qemu-bridge-helper /usr/libexec/qemu-bridge-helper; do [ -f "$h" ] && sudo chmod u+s "$h" && echo "bridge-helper: $h"; done
sudo usermod -aG libvirt,kvm "$USER" || true
echo; ip -4 addr show virbr0 | grep inet && echo "TAMAM: virbr0 hazir (host = 192.168.122.1)" || echo "HATA: virbr0 yok"
echo "Simdi QNX'i yeniden ac:  bash /mnt/c/Users/osman/Documents/Devpost/qnx_add_files.sh"
echo "QNX konsolunda:          ifconfig vtnet0   (192.168.122.x bekleniyor)"
