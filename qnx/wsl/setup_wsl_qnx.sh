#!/usr/bin/env bash
# Install the Linux QNX SDP and QEMU prerequisites in WSL2 Ubuntu.
set -eo pipefail

sdp_root=${QNX_SDP_ROOT:-"$HOME/qnx800"}
software_center=${QNX_QSC_ROOT:-"$HOME/qnx/qnxsoftwarecenter"}
downloads_dir=${DOWNLOADS_DIR:-"${WIN_HOME:-$HOME}/Downloads"}

sudo apt update
sudo apt install -y qemu-system-x86 qemu-utils bridge-utils net-tools \
    libvirt-clients libvirt-daemon-system default-jre libswt-gtk-4-java \
    git build-essential cmake python3-pip rt-tests
sudo usermod -aG kvm "$(id -un)"

if [[ ! -e /dev/kvm ]]; then
    printf '%s\n' 'KVM is unavailable. QEMU may fall back to software emulation.'
elif [[ ! -w /dev/kvm ]]; then
    printf '%s\n' 'Open a new WSL session to pick up membership in the kvm group.'
fi

if [[ ! -f "$sdp_root/qnxsdp-env.sh" ]]; then
    temp_dir=$(mktemp -d)
    trap 'rm -f -- "$temp_dir/installer.run" "$temp_dir/qsc-options"; rmdir -- "$temp_dir"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    qsc="$software_center/qnxsoftwarecenter_clt"
    if [[ ! -x "$qsc" ]]; then
        installer=${QNX_INSTALLER:-}
        if [[ -z "$installer" ]]; then
            for candidate in "$downloads_dir"/qnx-setup-*-linux.run; do
                if [[ -f "$candidate" ]]; then
                    installer=$candidate
                fi
            done
        fi
        if [[ ! -f "$installer" ]]; then
            printf 'Set QNX_INSTALLER or put the Linux QSC installer in %s.\n' "$downloads_dir" >&2
            exit 1
        fi
        install -m 0755 -- "$installer" "$temp_dir/installer.run"
        printf 'Select %s as the QNX Software Center install directory.\n' "$software_center"
        "$temp_dir/installer.run"
    fi
    if [[ ! -x "$qsc" ]]; then
        printf 'QNX Software Center CLI is missing at %s. Set QNX_QSC_ROOT to its install directory.\n' "$qsc" >&2
        exit 1
    fi

    read -rp 'myQNX email: ' qnx_user
    read -rsp 'myQNX password: ' qnx_password
    printf '\n'
    # The @optionsfile keeps the password out of the process list.
    (umask 077; printf '%s\n' -myqnx.user "$qnx_user" -myqnx.password "$qnx_password" > "$temp_dir/qsc-options")
    unset qnx_password

    if [[ -e "$sdp_root" || -L "$sdp_root" ]]; then
        if [[ ! -d "$sdp_root" || -L "$sdp_root" ]] ||
            ! sdp_entries=$(LC_ALL=C ls -Ab -- "$sdp_root") || [[ -n "$sdp_entries" ]]; then
            printf 'Set QNX_SDP_ROOT to a new or empty directory for a clean install. Current path: %s\n' "$sdp_root" >&2
            exit 1
        fi
    fi
    "$qsc" "@$temp_dir/qsc-options" -cleanInstall -mirrorBaseline qnx800 \
        -destination "$sdp_root" -installBaseline com.qnx.qnx800
fi

source "$sdp_root/qnxsdp-env.sh"
command -v qcc mkqnximage
