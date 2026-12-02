#!/usr/bin/env bash
# Prepare a libvirt bridge in WSL2 with the QNX VM stopped.
set -euo pipefail

network=${LIBVIRT_NETWORK:-default}
bridge_config=${QEMU_BRIDGE_CONFIG:-/etc/qemu/bridge.conf}
compat_config=${QEMU_BRIDGE_COMPAT_CONFIG:-/usr/local/etc/qemu/bridge.conf}

sudo apt install -y libvirt-daemon-system dnsmasq-base qemu-system-x86
sudo systemctl enable --now libvirtd || sudo service libvirtd start
sudo virsh net-autostart "$network"
if ! sudo virsh net-start "$network"; then
    # net-start also fails if the requested network is already running.
    sudo virsh net-list --name | grep -Fx "$network" > /dev/null
fi
bridge=$(LC_ALL=C sudo virsh net-info "$network" | awk '$1 == "Bridge:" { print $2 }')
if [[ -z "$bridge" ]]; then
    printf 'No bridge found for libvirt network %s.\n' "$network" >&2
    exit 1
fi

for config in "$bridge_config" "$compat_config"; do
    if ! sudo grep -Fxq "allow $bridge" "$config" 2>/dev/null; then
        sudo mkdir -p -- "$(dirname -- "$config")"
        printf '\nallow %s\n' "$bridge" | sudo tee -a "$config" > /dev/null
    fi
done

helper=${QEMU_BRIDGE_HELPER:-}
if [[ -z "$helper" ]]; then
    for candidate in /usr/lib/qemu/qemu-bridge-helper /usr/libexec/qemu-bridge-helper; do
        if [[ -x "$candidate" ]]; then
            helper=$candidate
            break
        fi
    done
fi
if [[ ! -x "$helper" ]]; then
    printf '%s\n' 'Set QEMU_BRIDGE_HELPER to the installed qemu-bridge-helper executable.' >&2
    exit 1
fi
sudo chmod u+s -- "$helper"
sudo usermod -aG libvirt,kvm "$(id -un)"
ip -4 addr show dev "$bridge"
printf '%s\n' 'Boot the QNX VM and check ifconfig vtnet0 for a reachable IPv4 address.'
