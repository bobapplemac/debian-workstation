#!/bin/bash
# SPDX-License-Identifier: 0BSD
graphics_prepare_kernel() {
    local root
    root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
    apt_install dkms mokutil openssl zstd linux-image-amd64 linux-headers-amd64
    python3 "$root/scripts/graphics/secure-boot.py" state
}

graphics_verify_kernel() {
    local flavor=$1 version=$2 kernel license built upstream root
    root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
    kernel=$(basename "$(readlink -f /vmlinuz)")
    [[ $kernel == vmlinuz-*-amd64 ]] || die 'Cannot identify the Debian amd64 next-boot kernel from /vmlinuz; inspect DKMS status before reboot.'
    kernel=${kernel#vmlinuz-}
    [[ -d /lib/modules/$kernel/build ]] || die "Kernel headers missing for $kernel"
    license=$(modinfo -k "$kernel" -F license nvidia)
    if [[ $flavor == open ]]; then
        [[ $license == *MIT*GPL* || $license == *GPL*MIT* ]] || die "Expected NVIDIA open module, got license: $license"
    else
        [[ $license == NVIDIA ]] || die "Expected the Debian proprietary NVIDIA module, got license: $license"
    fi
    built=$(modinfo -k "$kernel" -F version nvidia)
    upstream=${version#*:}
    upstream=${upstream%%-*}
    [[ $built == "$upstream" ]] || die "DKMS module version $built differs from user-space $version"
    dkms status
    # Validate the actual DKMS signatures after installation, before clearing markers.
    atomic_install "$root/assets/nvidia-verify.service" /etc/systemd/system/debian-workstation-nvidia-verify.service
    systemctl daemon-reload
    systemctl enable debian-workstation-nvidia-verify.service
    python3 "$root/scripts/graphics/secure-boot.py" provision --kernel "$kernel" --flavor "$flavor"
    printf '%s\n' "$version" > "/var/lib/debian-workstation/nvidia-$flavor.version"
    printf '%s\n' "$kernel" > "/var/lib/debian-workstation/nvidia-$flavor.kernel"
    rm -f "/var/lib/debian-workstation/nvidia-$flavor.pending"
    log "Verified NVIDIA $flavor module for kernel $kernel. Reboot after provisioning; then check nvidia-smi and glxinfo -B."
}
