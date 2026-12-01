#!/usr/bin/env python3
"""Verify NVIDIA signatures, arrange MOK enrollment, and check boot.

Never read/copy a private key, store an enrollment password, or change Secure Boot.
Only provision/boot mutate system state; verify and state are read-only.
"""
import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shlex
import struct
import subprocess
import sys
import tempfile
import time

STATE = Path('/var/lib/debian-workstation/nvidia-boot.json')
CERT = STATE.with_name('nvidia-signing.der')
MAGIC = b'~Module signature appended~\n'
MODULES = ('nvidia', 'nvidia_modeset', 'nvidia_drm', 'nvidia_uvm')
ADMIN_PATHS = ('/usr/sbin', '/sbin')


def run(*args, check=True, **kwargs):
    # Debian regular-user sessions commonly omit sbin; kmod is still installed.
    # Extend only this child process's search path, not the user's shell settings.
    command_path = os.pathsep.join((os.environ.get('PATH', os.defpath), *ADMIN_PATHS))
    return subprocess.run(args, check=check, capture_output=True,
                          env=dict(os.environ, LC_ALL='C', PATH=command_path), **kwargs)


def secure_boot(efi=Path('/sys/firmware/efi')):
    if not efi.is_dir():
        return 'legacy'
    result = run('mokutil', '--sb-state', text=True)
    lines = result.stdout.splitlines()
    if 'SecureBoot enabled' in lines:
        return 'enabled'
    if 'SecureBoot disabled' in lines:
        return 'disabled'
    raise ValueError('Cannot determine Secure Boot state: '+result.stdout.strip())


def configured_certificate(kernel, config_dir=Path('/etc/dkms')):
    # DKMS configuration is administrator-owned shell code. Match framework/
    # drop-in order and kernelver expansion; print only the public cert path.
    script = '''kernelver=$1
mok_certificate=/var/lib/dkms/mok.pub
for conf in "$2/framework.conf" "$2"/framework.conf.d/*.conf; do
    if [[ -f $conf ]]; then source "$conf" >/dev/null; fi
done
printf '%s' "$mok_certificate"
'''
    return Path(run('bash', '-ec', script, 'dkms-certificate', kernel, str(config_dir), text=True).stdout)


def write_public(path, data):
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f'Refusing symlink in NVIDIA state path: {path}')
    descriptor, temporary = tempfile.mkstemp(prefix='.nvidia-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), 0o644)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def certificate_der(path):
    for form in ('DER', 'PEM'):
        result = run('openssl', 'x509', '-inform', form, '-in', str(path),
                     '-outform', 'DER', check=False)
        if result.returncode == 0:
            return result.stdout
    raise ValueError(f'Not a readable X.509 signing certificate: {path}')


def module_payload(path):
    if path.suffix == '.xz':
        data = lzma.decompress(path.read_bytes())
    elif path.suffix == '.gz':
        data = gzip.decompress(path.read_bytes())
    elif path.suffix == '.zst':
        data = run('zstd', '-q', '-d', '-c', str(path)).stdout
    else:
        data = path.read_bytes()
    if not data.endswith(MAGIC) or len(data) < len(MAGIC)+12:
        raise ValueError(f'Unsigned or malformed NVIDIA module: {path}')
    end = len(data)-len(MAGIC)-12
    algorithm, digest, kind, signer, key, padding, length = struct.unpack('>BBBBB3sI', data[end:end+12])
    if kind != 2 or signer or key or padding != b'\0'*3 or not 0 < length <= end:
        raise ValueError(f'Unsupported NVIDIA module signature: {path}')
    return data[:end-length], data[end-length:end]


def verify_signature(path, der):
    content, signature = module_payload(path)
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        (directory/'certificate.der').write_bytes(der)
        (directory/'content').write_bytes(content)
        (directory/'signature').write_bytes(signature)
        run('openssl', 'x509', '-inform', 'DER', '-in', str(directory/'certificate.der'),
            '-out', str(directory/'certificate.pem'))
        # Kernel sign-file omits the signer certificate. Supply only this public
        # certificate: a matching display name/key ID alone is insufficient.
        result = run('openssl', 'cms', '-verify', '-binary', '-inform', 'DER',
                     '-in', str(directory/'signature'), '-content', str(directory/'content'),
                     '-certfile', str(directory/'certificate.pem'), '-nointern', '-noverify',
                     '-out', os.devnull, check=False)
        return result.returncode == 0


def module_paths(kernel):
    paths = [Path(run('modinfo', '-k', kernel, '-F', 'filename', name, text=True).stdout.strip())
             for name in MODULES]
    extra = run('modinfo', '-k', kernel, '-F', 'filename', 'nvidia_peermem', text=True, check=False)
    if extra.returncode == 0:
        paths.append(Path(extra.stdout.strip()))
    return paths


def identify_certificate(kernel, explicit=None):
    paths = module_paths(kernel)
    candidates = [explicit] if explicit else [configured_certificate(kernel),
                    Path('/var/lib/dkms/mok.pub'), Path('/var/lib/shim-signed/mok/MOK.der')]
    for candidate in dict.fromkeys(candidates):
        if not candidate.is_file():
            continue
        der = certificate_der(candidate)
        if all(verify_signature(path, der) for path in paths):
            return candidate, der
    raise ValueError('Cannot verify the actual NVIDIA module signing certificate. '
                     'Check DKMS framework.conf/drop-ins or rerun provision with '
                     '--certificate /absolute/path/to/public-certificate. No key was enrolled.')


def listed_fingerprints(output):
    # mokutil prints SHA1 certificate fingerprints for --list-new/--list-delete.
    return {match.replace(':', '').lower() for match in re.findall(
        r'^\s*SHA1 Fingerprint:\s*([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){19})\s*$', output, re.M)}


def enrollment(cert, der):
    fingerprint = hashlib.sha1(der).hexdigest()
    deleting = run('mokutil', '--list-delete', text=True).stdout
    if fingerprint in listed_fingerprints(deleting):
        raise ValueError('The NVIDIA signing certificate is pending MOK deletion. '
                         'Resolve that request before provisioning; it was not changed automatically.')
    # mokutil 0.7.2 test_key(): 0 means enrollable/not enrolled; 1 means
    # enrolled, queued OR blocked. Errors can also mean already trusted in the
    # built-in keyring. Check the diagnostic as well; never invert a shell-style
    # success code or turn an EFI/read error into permission to import.
    tested = run('mokutil', '--test-key', str(cert), check=False, text=True)
    message = tested.stdout.strip()
    if tested.returncode == 1 and message in (
            f'{cert} is already enrolled', f'{cert} is already in db'):
        return 'enrolled'
    if tested.returncode == 255 and tested.stderr.strip() == f'{cert} is already in the built-in trusted keyring':
        return 'enrolled'
    if not ((tested.returncode == 0 and message == f'{cert} is not enrolled') or
            (tested.returncode == 1 and message == f'{cert} is already in the enrollment request')):
        raise ValueError(f'Cannot establish NVIDIA certificate trust (mokutil exit {tested.returncode}): '
                         +(tested.stdout+tested.stderr).strip())
    pending = run('mokutil', '--list-new', text=True).stdout
    if fingerprint in listed_fingerprints(pending):
        return 'pending'
    if tested.returncode == 1:
        raise ValueError('mokutil reports pending enrollment but its fingerprint is absent from --list-new; rerun after resolving the inconsistent EFI state.')
    return 'missing'


def instructions(cert, status):
    print('NVIDIA Secure Boot enrollment: '+status, flush=True)
    if status == 'missing':
        print('Before reboot, request enrollment from an interactive root terminal:\n  sudo mokutil --import '+shlex.quote(str(cert)))
    print('Reboot using the Debian shim boot entry. At the blue MOK manager screen, '
          'choose Enroll MOK -> Continue -> Yes, enter the temporary password, '
          'then reboot. This requires local/remote-console access, including for SSH installs.\n'
          'Until enrollment completes, NVIDIA and LightDM may fail to start. '
          'If the prompt is missed or canceled, use a console to rerun graphics provisioning.\n'
          'Secure Boot is never disabled. No enrollment password is stored by this installer.', flush=True)


def arrange_enrollment(cert, der, interactive=True):
    status = enrollment(cert, der)
    if status == 'enrolled':
        print('Actual NVIDIA signing certificate is already enrolled; no import needed.')
        return status
    instructions(cert, status)
    if status == 'pending' or not interactive or os.environ.get('DEBIAN_FRONTEND') == 'noninteractive':
        return status
    try:
        terminal = open('/dev/tty', 'r')
    except OSError:
        print('No interactive terminal: provisioning continues; MOK enrollment is still required.')
        return status
    with terminal, open('/dev/tty', 'w') as output:
        output.write('Request MOK enrollment now? [y/N] ')
        output.flush()
        if terminal.readline().strip().lower() not in ('y', 'yes'):
            print('Enrollment deferred. Complete the printed command before reboot.')
            return status
        # mokutil owns the password prompt. Never capture its input/output.
        result = subprocess.run(['mokutil', '--import', str(cert)], stdin=terminal,
                                stdout=output, stderr=output)
    status = enrollment(cert, der)
    if result.returncode or status == 'missing':
        raise ValueError('MOK import failed or was not queued. Rerun graphics provisioning; no enrollment password was saved.')
    instructions(cert, status)
    return status


def provision(kernel, flavor, explicit=None, interactive=True):
    boot = secure_boot()
    state = dict(kernel=kernel, flavor=flavor, secure_boot=boot)
    if boot == 'enabled':
        source, der = identify_certificate(kernel, explicit)
        write_public(CERT, der)
        print(f'Verified NVIDIA signing certificate: {source}\nSHA256: {hashlib.sha256(der).hexdigest()}')
        state.update(certificate=str(source), sha256=hashlib.sha256(der).hexdigest())
        # Persist before prompting so boot diagnostics survive interruption.
        write_public(STATE, (json.dumps(state, indent=2)+'\n').encode())
        state['enrollment'] = arrange_enrollment(CERT, der, interactive)
    else:
        print('Secure Boot is '+boot+'; MOK enrollment is not required.')
    write_public(STATE, (json.dumps(state, indent=2)+'\n').encode())


def verify_boot(load=False):
    if not STATE.is_file():
        raise ValueError('NVIDIA boot verification state missing; rerun the graphics module.')
    state = json.loads(STATE.read_text())
    kernel = os.uname().release
    if secure_boot() == 'enabled':
        if not CERT.is_file():
            raise ValueError('Secure Boot needs a verified NVIDIA signing certificate; rerun graphics provisioning.')
        der = CERT.read_bytes()
        if not all(verify_signature(path, der) for path in module_paths(kernel)):
            raise ValueError('Current NVIDIA signatures differ from the verified certificate; rerun graphics provisioning.')
        status = enrollment(CERT, der)
        if status != 'enrolled':
            instructions(CERT, status)
            raise ValueError('NVIDIA cannot initialize until MOK enrollment completes.')
    if load:
        run('modprobe', 'nvidia')
    loaded = Path('/sys/module/nvidia/version')
    disk_version = run('modinfo', '-k', kernel, '-F', 'version', 'nvidia', text=True).stdout.strip()
    if not loaded.is_file() or loaded.read_text().strip() != disk_version:
        raise ValueError('NVIDIA is not loaded or its loaded version differs from disk; reboot and inspect the kernel journal.')
    license_value = run('modinfo', '-k', kernel, '-F', 'license', 'nvidia', text=True).stdout.strip()
    if (state['flavor'] == 'open' and not ('MIT' in license_value and 'GPL' in license_value)
            or state['flavor'] == 'debian' and license_value != 'NVIDIA'):
        raise ValueError('NVIDIA module license differs from the selected driver family.')
    for attempt in range(10 if load else 1):
        try:
            result = run('nvidia-smi', text=True, check=False, timeout=5)
        except subprocess.TimeoutExpired:
            result = subprocess.CompletedProcess(['nvidia-smi'], 1, '', 'nvidia-smi timed out')
        if result.returncode == 0:
            print(result.stdout)
            print('NVIDIA initialized successfully on kernel '+kernel)
            return
        if load and attempt < 9:
            time.sleep(2)
    raise ValueError('nvidia-smi failed: '+result.stderr.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('state', 'provision', 'boot', 'verify'))
    parser.add_argument('--kernel')
    parser.add_argument('--flavor', choices=('open', 'debian'))
    parser.add_argument('--certificate', type=Path)
    parser.add_argument('--noninteractive', action='store_true')
    args = parser.parse_args()
    if args.action in ('provision', 'boot') and os.geteuid() != 0:
        parser.error('provision/boot require root')
    if args.action == 'state':
        print('Secure Boot: '+secure_boot())
    elif args.action == 'provision':
        if not args.kernel or not args.flavor:
            parser.error('provision requires --kernel and --flavor')
        provision(args.kernel, args.flavor, args.certificate, not args.noninteractive)
    else:
        verify_boot(load=args.action == 'boot')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit('NVIDIA verification failed: '+str(error)+'\nInspect: journalctl -b -u '
                 'debian-workstation-nvidia-verify.service; journalctl -b -k')
