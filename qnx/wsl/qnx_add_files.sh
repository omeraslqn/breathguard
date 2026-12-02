#!/usr/bin/env bash
# Inject staged files into /data and boot the QNX guest.
set -eo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
sdp_root=${QNX_SDP_ROOT:-"$HOME/qnx800"}
work_dir=$(cd -- "${QNX_WORK_DIR:-"$HOME/bg-qnx"}" && pwd)
guest_files=${GUEST_FILES:-"$script_dir/guest"}
if [[ "$guest_files" != /* ]]; then
    guest_files="$PWD/$guest_files"
fi
if [[ ! -d "$guest_files" ]]; then
    printf 'Guest files directory does not exist at %s.\n' "$guest_files" >&2
    exit 1
fi

source "$sdp_root/qnxsdp-env.sh"
cd -- "$work_dir/vm"
if mkqnximage --stop 2>/dev/null; then
    sleep 2
fi

quote_path() {
    local path=${1//\\/\\\\}
    printf '"%s"' "${path//\"/\\\"}"
}

mkdir -p local/snippets
snippet=local/snippets/data_files.custom
{
    for guest_file in "$work_dir/hello" "$work_dir"/bin/* "$guest_files"/*; do
        if [[ -f "$guest_file" ]]; then
            printf '[perms=0755] %s = %s\n' "$(quote_path "${guest_file##*/}")" "$(quote_path "$guest_file")"
        fi
    done
} > "$snippet"

cat "$snippet"
mkqnximage --build
printf '%s\n' 'QNX is booting. Run /data/hello in the guest console.'
mkqnximage --run
