# Graphics detection and driver installation

The graphics module runs immediately after desktop/hypervisor provisioning and
before the planned reboot. It reads PCI display adapters from sysfs. Virtual GPUs
retain Debian kernel/Mesa drivers and guest integration; the host GPU is not assumed
to be exposed inside a VM. A real passed-through GPU is detected normally.

The preferred NVIDIA path remains the newer open module. If it does not support
a detected card, the temporary vendor-repository probe is restored and Debian's
native proprietary driver is checked separately. It is offered only when its own
authenticated GPU manifest supports **every** NVIDIA adapter. The observed Debian
550 driver supports a GTX 1080 fixture but not the RTX 5060 Ti, so it is never
offered as an incompatible substitute for Blackwell. If neither stack supports all
cards, installation stops for review.

Fallback consent is separate: `NVIDIA_LEGACY=ask|yes|no`, default ask. Even
GRAPHICS_DRIVERS=yes does not silently authorize a closed kernel module; unattended
fallback requires NVIDIA_LEGACY=yes too. The selected Debian stack is retained on
reruns and after an enrollment pause. Switching installed driver families requires
a reviewed migration. The initial fallback uses the available native
nvidia-driver/nvidia-kernel-dkms family, not abandoned branches or packages imported
from another Debian release. Not every old GPU has a usable driver in Trixie.

`GRAPHICS_DRIVERS=ask` is the default. For physical NVIDIA or Intel/AMD adapters the
installer explains the package/source choice and asks through the terminal. The
default answer is no. Without a terminal it warns and skips, rather than treating
silence as permission. Use `yes` for an explicitly authorized unattended install,
or `no` to skip. A completed selection is recorded to avoid repeatedly asking for
the same driver family on rerun. Skipping later does not uninstall drivers.

Intel/AMD use native Debian firmware and Mesa: firmware-amd-graphics or
firmware-intel-graphics, libgl1-mesa-dri and mesa-vulkan-drivers. No AMDGPU-Pro,
Intel out-of-tree kernel replacements or custom Xorg layouts are installed.

## NVIDIA open kernel modules

This is NVIDIA's modern **open GPU kernel module**, not Nouveau or the older
proprietary kernel module. Matching NVIDIA firmware and desktop libraries remain
proprietary. The offer explicitly states this.

Debian Trixie/backports package pages inspected on 2026-11-25 listed a 550-series
driver predating the RTX 5060 Ti. NVIDIA's official Debian 13 repository provides
newer packages. Its authenticated GPU manifest explicitly marks PCI 10de:2d04,
GeForce RTX 5060 Ti, with kernelopen support. Current candidates observed during
validation were 620.70.10-1; that version is **not** hardcoded or held.

On consent, the installer configures the official signed amd64 source:

```
https://developer.download.nvidia.com/compute/cuda/repos/debian13/x86_64/
```

Although NVIDIA hosts it in the CUDA repository, only the exact driver/runtime
names in assets/nvidia.pref have priority 600. All other packages from that host
have priority -1. The nvidia-open meta-package includes driver runtime/diagnostic
and compute runtime libraries, but not the CUDA development toolkit. No Ubuntu,
testing/unstable, .run installer, or general replacement source is introduced.
Existing NVIDIA/CUDA sources or unmanaged drivers stop for migration review.

The official repository's 8793F200.pub must match fingerprint
`02182E60104FCDC26EAE1B8597A5D4CB8793F200`. This was observed from NVIDIA's current
Debian 13 publication and verified against its signed InRelease during development.
HTTPS and trust in NVIDIA's repository remain necessary; this is not independent
certification of key identity. Unexpected key rotation fails for review. The older
commonly documented 3BF863CC key was absent from this Debian 13 repository and is
not guessed or substituted.

Coherent authenticated nvidia-open, nvidia-driver and nvidia-kernel-open-dkms
candidates are required. The installer reads supported-gpus.json.gz from a fixed
member of the exact APT-authenticated nvidia-driver package. Every detected NVIDIA
display adapter must match its kernelopen flag and any subsystem IDs. Unsupported,
legacy-only or mixed incompatible GPUs trigger the separately validated Debian
fallback, or stop if that is incompatible too. No PCI range
or model-name guess selects support. Versioned metadata is cached to avoid
repeated downloads for an unchanged candidate.

The transaction is simulated and removals rejected. Pre-install validation failure
restores previous key/source/preferences. Once driver installation begins the source
is retained for partial-run recovery.
An in-progress installation marker distinguishes this project's interrupted package
transaction from a pre-existing unmanaged stack, so it can be retried safely.
Debian kernel/header meta-packages supply
headers for the default next-boot kernel. modinfo must confirm matching version and
MIT/GPL open-module license for the kernel selected by Debian's /vmlinuz symlink.
No automatic reboot, explicit driver unload, display-manager restart or generated
xorg.conf is performed. Existing custom Xorg settings may need administrator review.

Normal signed-repository upgrades keep the matching packages updatable; no branch
hold/pinning package is installed. NVIDIA supplies security updates for these
packages. Debian advisory versions for its older driver do not certify NVIDIA's
newer builds. The exact allowlist may need review when vendor package names change.

## Secure Boot

Secure Boot is never disabled or relaxed. Before installing drivers, the installer
checks `mokutil --sb-state` on UEFI; unreadable or unknown status stops provisioning.
Legacy BIOS and disabled Secure Boot do not require MOK enrollment.

After the existing driver transaction and DKMS build, the installer identifies
the signing certificate from `/etc/dkms/framework.conf` and its ordered
`framework.conf.d/*.conf` overrides, with the standard DKMS/shim public certificate
locations as candidates. It cryptographically verifies the signatures on the
next-boot kernel's NVIDIA core, modeset, DRM and UVM modules, plus peermem when
present. Compressed modules are supported. A certificate with the same subject
name but a different key is rejected; unsigned modules or mismatched certificates
stop setup. Custom signing tools whose certificate cannot be discovered require
administrator review, not guessed enrollment.

The verified public certificate is saved as
`/var/lib/debian-workstation/nvidia-signing.der`; its original path and SHA256
fingerprint are reported and recorded in `nvidia-boot.json` in the same directory.
Private keys and enrollment passwords are never copied or stored by this project.
The installer checks actual MOK state on every run: an enrolled certificate needs
no import, an exact pending-enrollment fingerprint needs no second request, and a
pending deletion stops for review. An unrelated pending certificate does not count.
The check interprets mokutil 0.7.2's diagnostic together with its exit code:
`--test-key` returns 0 for an unenrolled certificate and 1 for an enrolled,
pending or blocked certificate. Blocked keys and query errors stop with their
diagnostic; firmware-db or built-in kernel trust also avoids an unnecessary import.

When enrollment is needed, the installer offers to run `mokutil --import` through
the controlling terminal. Accept and choose a temporary password at mokutil's own
prompt. At reboot, use the Debian shim boot entry and the blue MOK manager screen:
**Enroll MOK -> Continue -> Yes**, enter that password, then reboot again. SSH
installations still need physical or remote-console access for this firmware step.
If the prompt is missed or enrollment is canceled, the driver remains untrusted;
rerun graphics provisioning from a console to request enrollment again.

Declining the prompt, having no terminal, or setting
`DEBIAN_FRONTEND=noninteractive` defers enrollment and prints a warning/manual
command. Provisioning continues so the other workstation modules can finish;
this does **not** mean NVIDIA is ready to boot. For an unattended run, arrange
trust beforehand or run the printed command interactively before reboot:

```bash
sudo mokutil --import /var/lib/debian-workstation/nvidia-signing.der
```

Until enrollment completes, NVIDIA services and LightDM may fail. No automatic
reboot, password generation, existing MOK request cancellation or Secure Boot
disablement is performed. Pending enrollment is distinct from a verified DKMS
build; the boot verifier fails clearly if trust is still missing.

For a custom certificate, after reviewing the public key and signing arrangement,
the root-only helper supports an explicit certificate (substitute the actual
kernel from `/vmlinuz` and the selected `open` or `debian` flavor):

```bash
sudo python3 /usr/local/lib/debian-workstation/scripts/graphics/secure-boot.py \
  provision --kernel KERNEL_VERSION --flavor open --certificate /path/to/public.der
```

This verifies all module signatures before considering an import. It does not
replace a failed or incomplete package/DKMS installation; complete that first.

## Rerun and verification

Accept the offer during system provisioning. If X cannot start on the RTX 5060 Ti,
the installer can run from the initial console or SSH; no graphical session is
needed. To run only graphics from an updated complete checkout:

```bash
bash install.sh --module graphics --config config.local.conf
```

After reboot, `debian-workstation-nvidia-verify.service` checks trust and current
module signatures before LightDM and nvidia-persistenced are started, loads NVIDIA, checks the loaded
version/family and retries `nvidia-smi` within a bounded startup window. It runs
on each boot, without blocking boot with a password prompt or disabling security.
Its failure is recorded in the system journal even when the desktop cannot start;
it does not suppress LightDM's independent attempt to start.

The read-only workstation verifier checks live trust/initialization and the boot
service, alongside modinfo, nvidia-smi and glxinfo. From a console, inspect:

```bash
nvidia-smi
systemctl status debian-workstation-nvidia-verify.service --no-pager
journalctl -b -u debian-workstation-nvidia-verify.service --no-pager
python3 /usr/local/lib/debian-workstation/scripts/graphics/secure-boot.py verify
modinfo -F license nvidia
dkms status
glxinfo -B
journalctl -b -k --no-pager | grep -Ei 'nvidia|nouveau|verification|key was rejected'
```

The Python and workstation verifiers add `/usr/sbin` and `/sbin` to their own
command search path, so regular desktop accounts can find kmod tools without
changing shell configuration or running the read-only verifier as root. The boot
service is enabled during provisioning and first runs at the next boot. Before
that reboot, an enabled but inactive service is expected; inspect its current-boot
journal with `sudo journalctl -b -u debian-workstation-nvidia-verify.service` to
distinguish a service that has not run from a failed or skipped invocation.

Confirm the GPU, open module and accelerated renderer, then test resolution changes
and logout/login. Hybrid/multi-GPU routing remains native; the installer does not
force an NVIDIA-only Xorg configuration.

Physical RTX 5060 Ti testing reported on 2026-11-30 validated detection, the official
repository, NVIDIA 620.70.10 open-module installation and DKMS compilation. Secure
Boot initially rejected the unenrolled signer; manual import of
`/var/lib/dkms/mok.pub` and MOK enrollment restored driver/display operation.
On 2026-12-01, the corrected enrolled-certificate detection skipped duplicate
imports; the automatic boot verifier and normal desktop-user verification both
passed on kernel 6.12.118+deb13-amd64. NVIDIA-SMI and accelerated OpenGL were
confirmed. A fresh import through the interactive prompt and deferred/pending/
canceled firmware enrollment still require hardware acceptance. Fixture tests and
signed-repository simulations remain separate from that hardware acceptance.

Optional read-only live dependency test (APT, python3-apt, network and a verified
keyring required):

```bash
python3 tests/graphics-repository-simulation.py \
  --keyring /etc/apt/keyrings/debian-workstation-nvidia.gpg
```

It uses isolated sources/lists/cache and empty dpkg status; it never installs drivers.

The native Debian fallback simulation needs no NVIDIA keyring:

```bash
python3 tests/graphics-repository-simulation.py --flavor debian
```

Both tests inspect actual authenticated driver-package manifests. They establish
dependency resolution and metadata support, not a working DKMS build or display.

Primary sources: [NVIDIA Debian installation](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/latest/debian.html),
[open module compatibility](https://github.com/NVIDIA/open-gpu-kernel-modules),
[Debian Trixie open module](https://packages.debian.org/trixie/nvidia-open-kernel-dkms),
[Debian backports driver](https://packages.debian.org/trixie-backports/nvidia-driver),
[NVIDIA Debian 13 repository](https://developer.download.nvidia.com/compute/cuda/repos/debian13/x86_64/).

Secure Boot references: [Debian Secure Boot and DKMS](https://wiki.debian.org/SecureBoot),
[mokutil options](https://manpages.debian.org/trixie/mokutil/mokutil.1.en.html),
[DKMS signing configuration](https://github.com/dkms-project/dkms/blob/v3.2.2/dkms.in).
