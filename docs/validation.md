# Validation record

## Fresh-install VM acceptance complete — 2026-11-26

The user rebuilt the test VM from a base Debian 13 amd64 installation, ran the
installer through to a fully functional Cinnamon X11 desktop, and explicitly
accepted end-to-end VM validation as complete. The accepted implementation
includes e134a31's native lock-screen fixes; 89378a6 changed only the README,
and 3c39b2c recorded the acceptance status.

Earlier fresh-VM feedback verified system provisioning, the planned reboot,
graphical first-login continuation, Notepadqq discovery/menu repair, desktop
behavior and portal lifecycle. The final rebuilt-VM confirmation accepts the
integrated workflow, rather than only rerunning modules on the development desktop.

## Evidence

| Area | Recorded result |
| --- | --- |
| Base Debian to configured desktop | Completed and accepted by the user on a rebuilt VMware VM |
| First-login continuation | Completed successfully; unchanged subsequent logins do not repeat setup |
| Portal lifecycle | Reboot and two logout/login cycles verified native target/service behavior; no failed user services; real Flatpak file chooser worked |
| Notepadqq | Plain menu name, retained AppImage/update configuration and successful launch confirmed |
| Native lock screen | AM/PM time, centered time/date and account name centered over the field alone visually confirmed; native unlock/settings retained |
| Production lock-screen helper | Pristine Debian 6.4.0-1 sources transformed into byte-identical accepted files; root reapplication left contents unchanged |
| Appearance and assets | Native artwork/glyph checks and verifier passed; earlier supplied-cursor run verified 3,072 native XCursor loads |
| Networking | Fresh-VM migrated Ethernet connection and DNS worked after reboot |
| Package policy | Isolated libapt candidate/security-fallback tests and removal checks passed |
| NVIDIA metadata/dependencies | Signed repository/package manifests support the tested open RTX 5060 Ti and Debian proprietary GTX 1080 fixtures |
| Physical RTX 5060 Ti — 2026-11-30 | User confirmed NVIDIA 620.70.10 open-module installation/DKMS build; manual MOK import and reboot enrollment resolved Secure Boot rejection and restored display operation |
| Physical RTX 5060 Ti — 2026-12-01 | Existing signer recognized without import; boot verifier exited successfully on kernel 6.12.118+deb13-amd64; regular-user verification passed after updating to 48c817d; NVIDIA-SMI and accelerated OpenGL confirmed |

The native Cinnamon lock screen is the accepted implementation. Alternate-locker
experiments were discarded and are not included in the installer.

## Automated checks

The source-persistence cleanup correction passed all 87 tests on 2026-12-01,
with no skips. Its regression executes the runner's persistence invocation with
a local import and confirms no bytecode cache is created in downloaded source.
Shell, systemd and documentation/configuration checks passed as well.

The 2026-12-01 regular-user PATH correction passed all 86 tests, including a real
child-process lookup fixture with administrative tools absent from the caller's
PATH. Shell, systemd and documentation/configuration checks also passed. Physical
feedback confirmed existing-certificate detection, NVIDIA-SMI initialization and
accelerated RTX 5060 Ti OpenGL rendering. The boot verifier was enabled after the
reported boot began in the initial output. Subsequent boot logs confirmed a
successful automatic run, and the user confirmed the normal verifier after
installing the updated helper.

The 2026-12-01 correction passed all 85 tests, including 24 Secure Boot tests,
with no skips. Physical feedback exposed an inverted mokutil 0.7.2 `--test-key`
exit-code assumption in the initial implementation and mocks. Regression fixtures
now follow upstream diagnostics and return codes for enrolled, unenrolled, pending,
blocked, built-in/firmware trust and query errors. The prior 81-test run did not
validate that external contract. Shell, systemd and documentation checks passed
again; subsequent workstation output confirmed the corrected enrolled-key check.

The 2026-11-30 Secure Boot change passed all 81 regression tests under Debian WSL,
including 20 enrollment/signature/boot tests, with no skips. Real Linux sign-file
and OpenSSL fixtures verify actual signature matching, same-name wrong-certificate
rejection, tampering and compressed modules. Firmware operations, terminal prompts
and boot initialization use isolated mocks; no firmware trust or physical GPU was
changed during this automated run. ShellCheck, Bash/Python syntax, systemd unit
validation and documentation/configuration checks passed.

The 2026-11-26 repository audit passed all 61 tests under Debian 13 WSL, with
the opt-in isolated systemd fixture and offline NetworkManager checks enabled;
none were skipped. NetworkManager test dependencies were extracted locally
without installing or starting a networking service. ShellCheck and Bash/Python
syntax checks passed. Relative documentation links and example configuration
defaults were also checked.

Coverage includes lock-screen layout drift rejection, idempotence, source
preservation and warning behavior that lets package upgrades finish. New
continuation tests confirm that library/entry-point changes repeat setup while
generated Python bytecode does not.

## Separate scenario/hardware validation

The reported RTX 5060 Ti results establish the package/build path, manual MOK
recovery, existing-enrollment detection, automatic boot verification and normal
desktop-user verification. A fresh interactive import/firmware enrollment through
the new prompt and deferred/pending/canceled firmware paths still need hardware
acceptance. Other GPU families, Secure Boot configurations,
hypervisors, multi-monitor/HiDPI and additional network profiles are not established
by that result or the VMware acceptance. Wayland and existing desktop
conversion are outside the supported baseline. See [graphics](graphics.md),
[networking](networking.md), and [acceptance](acceptance.md).

Inspected dependency versions are dated observations, not package holds or a
claim that future upstream main/latest inputs have already been tested. No
versioned release tag was created by the validation record.

## Historical observations

Earlier checkpoint notes, including the original failures and intermediate
pending statuses, are preserved in the repository's
[historical validation notes](https://github.com/bobapplemac/debian-workstation/blob/main/docs/history/validation-notes.md)
and [development record](https://github.com/bobapplemac/debian-workstation/blob/main/docs/history/development-record.md).
Historical archives are excluded from the installed offline documentation.
