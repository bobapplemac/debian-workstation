"""Secure Boot regression tests: no firmware, modules, or real keys changed."""
import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
import lzma
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, mock_open

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('secure_boot', ROOT/'scripts/graphics/secure-boot.py')
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)


def result(stdout='', returncode=0, stderr=''):
    return SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)


def listing(der):
    value = hashlib.sha1(der).hexdigest()
    return 'SHA1 Fingerprint: '+':'.join(value[i:i+2] for i in range(0, 40, 2))+'\n'


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.der = b'public certificate'
        self.cert = Path('/public.der')
        self.output = patch('sys.stdout', new_callable=io.StringIO).start()
        self.addCleanup(patch.stopall)

    def test_legacy_disabled_enabled_and_unknown(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch.object(sb, 'run') as run:
                self.assertEqual(sb.secure_boot(path/'absent'), 'legacy')
                run.assert_not_called()
                for value in ('enabled', 'disabled'):
                    run.return_value = result('SecureBoot '+value+'\n')
                    self.assertEqual(sb.secure_boot(path), value)
                run.return_value = result('unexpected')
                with self.assertRaises(ValueError):
                    sb.secure_boot(path)

    def test_enrolled_and_pending_do_not_prompt_or_import_on_rerun(self):
        for state in ('enrolled', 'pending'):
            with self.subTest(state=state), patch.object(sb, 'run') as run, patch('builtins.open') as terminal:
                # mokutil 0.7.2 test_key() returns 1 for an existing enrollment.
                run.side_effect = [result(), result(f'{self.cert} is already enrolled\n', returncode=1)]
                if state == 'pending':
                    run.side_effect = [result(), result(f'{self.cert} is already in the enrollment request\n', returncode=1), result(listing(self.der))]
                self.assertEqual(sb.arrange_enrollment(self.cert, self.der), state)
                terminal.assert_not_called()
                self.assertFalse(any('--import' in call.args for call in run.call_args_list))

    def test_unrelated_pending_key_is_not_treated_as_our_enrollment(self):
        with patch.object(sb, 'run', side_effect=[result(), result(f'{self.cert} is not enrolled\n'), result(listing(b'other'))]):
            self.assertEqual(sb.enrollment(self.cert, self.der), 'missing')

    def test_unenrolled_exit_zero_does_not_count_as_trusted(self):
        with patch.object(sb, 'run', side_effect=[result(), result(f'{self.cert} is not enrolled\n'), result()]):
            self.assertEqual(sb.enrollment(self.cert, self.der), 'missing')

    def test_mokutil_errors_and_blocked_keys_never_offer_import(self):
        cases = (result(returncode=255, stderr='Failed to open certificate'),
                 result(returncode=1, stderr='EFI variables are not supported on this system'),
                 result(f'{self.cert} is blocked in dbx\n', returncode=1),
                 result(f'{self.cert} is blocked in MokListX\n', returncode=1),
                 result('unexpected output', returncode=0))
        for tested in cases:
            with self.subTest(tested=tested), patch.object(sb, 'run', side_effect=[result(), tested]), \
                    patch('builtins.open') as terminal:
                with self.assertRaisesRegex(ValueError, 'Cannot establish'):
                    sb.arrange_enrollment(self.cert, self.der)
                terminal.assert_not_called()

    def test_firmware_db_and_kernel_builtin_trust_are_recognized(self):
        cases = (result(f'{self.cert} is already in db\n', returncode=1),
                 result(returncode=255, stderr=f'{self.cert} is already in the built-in trusted keyring\n'))
        for tested in cases:
            with self.subTest(tested=tested), patch.object(sb, 'run', side_effect=[result(), tested]):
                self.assertEqual(sb.enrollment(self.cert, self.der), 'enrolled')

    def test_inconsistent_pending_result_is_an_error(self):
        with patch.object(sb, 'run', side_effect=[result(), result(f'{self.cert} is already in the enrollment request\n', returncode=1), result()]):
            with self.assertRaisesRegex(ValueError, 'fingerprint is absent'):
                sb.enrollment(self.cert, self.der)

    def test_pending_deletion_is_not_overridden(self):
        with patch.object(sb, 'run', return_value=result(listing(self.der))):
            with self.assertRaisesRegex(ValueError, 'pending MOK deletion'):
                sb.enrollment(self.cert, self.der)

    def test_noninteractive_and_no_tty_defer_without_import(self):
        for mode in ('flag', 'environment', 'no-terminal'):
            with self.subTest(mode=mode), patch.object(sb, 'enrollment', return_value='missing'), \
                    patch('builtins.open', side_effect=OSError('no terminal')) as terminal, \
                    patch.object(sb.subprocess, 'run') as command, \
                    patch.dict(os.environ, {'DEBIAN_FRONTEND': 'noninteractive' if mode == 'environment' else ''}):
                self.assertEqual(sb.arrange_enrollment(self.cert, self.der, mode != 'flag'), 'missing')
                command.assert_not_called()
                if mode != 'no-terminal':
                    terminal.assert_not_called()
        self.assertIn('sudo mokutil --import', self.output.getvalue())

    def test_interactive_import_owns_password_and_rechecks_queue(self):
        with patch.object(sb, 'enrollment', side_effect=['missing', 'pending']), \
                patch('builtins.open', mock_open(read_data='yes\n')), \
                patch.object(sb.subprocess, 'run', return_value=result()) as command, \
                patch.dict(os.environ, {'DEBIAN_FRONTEND': ''}):
            self.assertEqual(sb.arrange_enrollment(self.cert, self.der), 'pending')
            self.assertEqual(command.call_args.args[0], ['mokutil', '--import', str(self.cert)])
            self.assertNotIn('input', command.call_args.kwargs)
            self.assertNotIn('capture_output', command.call_args.kwargs)

    def test_declined_and_failed_import(self):
        for answer in ('no\n', 'yes\n'):
            with self.subTest(answer=answer), patch.object(sb, 'enrollment', return_value='missing'), \
                    patch('builtins.open', mock_open(read_data=answer)), \
                    patch.object(sb.subprocess, 'run', return_value=result(returncode=1)) as command, \
                    patch.dict(os.environ, {'DEBIAN_FRONTEND': ''}):
                if answer == 'yes\n':
                    with self.assertRaisesRegex(ValueError, 'import failed'):
                        sb.arrange_enrollment(self.cert, self.der)
                else:
                    self.assertEqual(sb.arrange_enrollment(self.cert, self.der), 'missing')
                    command.assert_not_called()

    def test_efi_query_failure_is_not_disabled(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(sb, 'run', side_effect=subprocess.CalledProcessError(1, ['mokutil'])):
            with self.assertRaises(subprocess.CalledProcessError):
                sb.secure_boot(Path(temp))

    def test_provision_disabled_never_accesses_certificate_or_enrollment(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(sb, 'STATE', Path(temp)/'state.json'), \
                patch.object(sb, 'secure_boot', return_value='disabled'), \
                patch.object(sb, 'identify_certificate') as identify, patch.object(sb, 'arrange_enrollment') as enroll:
            sb.provision('kernel', 'open')
            identify.assert_not_called()
            enroll.assert_not_called()
            self.assertEqual(json.loads(sb.STATE.read_text())['secure_boot'], 'disabled')

    def test_provision_retains_verified_public_certificate_and_boot_state(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(sb, 'STATE', Path(temp)/'state.json'), \
                patch.object(sb, 'CERT', Path(temp)/'cert.der'), \
                patch.object(sb, 'secure_boot', return_value='enabled'), \
                patch.object(sb, 'identify_certificate', return_value=(self.cert, self.der)), \
                patch.object(sb, 'arrange_enrollment', return_value='pending') as enroll:
            sb.provision('kernel', 'open', interactive=False)
            self.assertEqual(sb.CERT.read_bytes(), self.der)
            self.assertEqual(json.loads(sb.STATE.read_text())['sha256'], hashlib.sha256(self.der).hexdigest())
            enroll.assert_called_once_with(sb.CERT, self.der, False)

    @unittest.skipUnless(shutil.which('bash'), 'Bash required for DKMS configuration')
    def test_effective_framework_certificate_respects_dropins_and_kernel(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory/'framework.conf').write_text('mok_certificate=/old/cert.der\n')
            dropins = directory/'framework.conf.d'
            dropins.mkdir()
            (dropins/'10-custom.conf').write_text('mok_certificate="/custom/$kernelver.der"\n')
            self.assertEqual(sb.configured_certificate('6.12-test', directory), Path('/custom/6.12-test.der'))
            (dropins/'99-last.conf').write_text('mok_certificate=/last/cert.der\n')
            self.assertEqual(sb.configured_certificate('6.12-test', directory), Path('/last/cert.der'))


class CommandPathTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'posix', 'POSIX executable search required')
    def test_regular_user_path_finds_administrative_tools_without_changing_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            administrative = Path(temp)/'sbin'
            administrative.mkdir()
            command = administrative/'fixture-modinfo'
            command.write_text('#!/bin/sh\nprintf "fixture module metadata\\n"\n')
            command.chmod(0o755)
            with patch.dict(os.environ, PATH='/usr/bin:/bin'), \
                    patch.object(sb, 'ADMIN_PATHS', (str(administrative),)):
                before = os.environ['PATH']
                self.assertEqual(sb.run('fixture-modinfo', text=True).stdout, 'fixture module metadata\n')
                self.assertEqual(os.environ['PATH'], before)


@unittest.skipUnless(shutil.which('openssl'), 'OpenSSL required for real signature fixtures')
class SignatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name)
        cls.certificates = []
        for index in (1, 2):
            cert = cls.base/f'cert{index}.pem'
            key = cls.base/f'key{index}.pem'
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                            '-keyout', str(key), '-out', str(cert), '-days', '1',
                            '-subj', '/CN=Identical signer name'], check=True, capture_output=True)
            cls.certificates.append(sb.certificate_der(cert))
        content = cls.base/'content'
        content.write_bytes(b'\x7fELF fixture module payload\n')
        signature = cls.base/'signature'
        subprocess.run(['openssl', 'cms', '-sign', '-binary', '-noattr', '-nocerts',
                        '-in', str(content), '-signer', str(cls.base/'cert1.pem'),
                        '-inkey', str(cls.base/'key1.pem'), '-outform', 'DER', '-out', str(signature)],
                       check=True, capture_output=True)
        sig = signature.read_bytes()
        cls.signed = content.read_bytes()+sig+struct.pack('>BBBBB3sI', 0, 0, 2, 0, 0, b'\0'*3, len(sig))+sb.MAGIC

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_correct_cert_verifies_wrong_same_name_cert_and_tampering_fail(self):
        module = self.base/'module.ko'
        module.write_bytes(self.signed)
        self.assertTrue(sb.verify_signature(module, self.certificates[0]))
        self.assertFalse(sb.verify_signature(module, self.certificates[1]))
        module.write_bytes(b'X'+self.signed[1:])
        self.assertFalse(sb.verify_signature(module, self.certificates[0]))

    def test_compressed_and_unsigned_modules(self):
        for extension, compress in (('.xz', lzma.compress), ('.gz', gzip.compress)):
            module = self.base/('compressed.ko'+extension)
            module.write_bytes(compress(self.signed))
            self.assertTrue(sb.verify_signature(module, self.certificates[0]))
        module = self.base/'unsigned.ko'
        module.write_bytes(b'\x7fELF unsigned')
        with self.assertRaisesRegex(ValueError, 'Unsigned'):
            sb.verify_signature(module, self.certificates[0])

    @unittest.skipUnless(shutil.which('zstd'), 'Zstandard required for compressed fixture')
    def test_zstandard_module_signature(self):
        module = self.base/'module.ko.zst'
        module.write_bytes(subprocess.run(['zstd', '-q', '-c'], input=self.signed,
                                         capture_output=True, check=True).stdout)
        self.assertTrue(sb.verify_signature(module, self.certificates[0]))

    def test_custom_certificate_must_match_every_module(self):
        good, bad = self.base/'good.ko', self.base/'bad.ko'
        good.write_bytes(self.signed)
        bad.write_bytes(b'X'+self.signed[1:])
        cert = self.base/'cert1.pem'
        with patch.object(sb, 'module_paths', return_value=[good]), \
                patch.object(sb, 'configured_certificate', return_value=cert):
            source, der = sb.identify_certificate('kernel')
            self.assertEqual(source, cert)
            self.assertEqual(der, self.certificates[0])
        with patch.object(sb, 'module_paths', return_value=[good, bad]):
            with self.assertRaisesRegex(ValueError, 'Cannot verify'):
                sb.identify_certificate('kernel', cert)

    def test_real_kernel_sign_file_when_available(self):
        signers = list(Path('/usr/lib').glob('linux-kbuild-*/scripts/sign-file'))
        if shutil.which('sign-file'):
            signers.append(Path(shutil.which('sign-file')))
        if not signers:
            self.skipTest('Kernel sign-file not installed')
        module = self.base/'kernel-signed.ko'
        module.write_bytes(b'\x7fELF kernel sign-file fixture')
        subprocess.run([str(signers[-1]), 'sha256', str(self.base/'key1.pem'),
                        str(self.base/'cert1.pem'), str(module)], check=True, capture_output=True)
        self.assertTrue(sb.verify_signature(module, self.certificates[0]))


class BootTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)/'state.json'
        self.state.write_text(json.dumps({'flavor': 'open'}))
        patch.object(sb, 'STATE', self.state).start()
        patch('sys.stdout', new_callable=io.StringIO).start()
        self.addCleanup(patch.stopall)

    def test_pending_enrollment_prevents_module_load(self):
        with patch.object(sb, 'secure_boot', return_value='enabled'), \
                patch.object(sb, 'CERT', self.state), \
                patch.object(sb, 'module_paths', return_value=[Path('/module')]), \
                patch.object(sb, 'verify_signature', return_value=True), \
                patch.object(sb, 'enrollment', return_value='pending'), patch.object(sb, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'until MOK enrollment'):
                sb.verify_boot(load=True)
            run.assert_not_called()

    def test_loaded_driver_version_license_smi_and_read_only_mode(self):
        real_is_file, real_read = Path.is_file, Path.read_text
        loaded = Path('/sys/module/nvidia/version')
        def is_file(path):
            return True if path == loaded else real_is_file(path)
        def read(path, *args, **kwargs):
            return '620.70.10\n' if path == loaded else real_read(path, *args, **kwargs)
        def command(*args, **kwargs):
            if args[0] == 'modinfo':
                return result('Dual MIT/GPL\n' if 'license' in args else '620.70.10\n')
            return result('GPU ready')
        with patch.object(sb, 'secure_boot', return_value='disabled'), \
                patch.object(Path, 'is_file', is_file), patch.object(Path, 'read_text', read), \
                patch.object(sb, 'run', side_effect=command) as run:
            sb.verify_boot(load=True)
            self.assertIn(('modprobe', 'nvidia'), [call.args for call in run.call_args_list])
            run.reset_mock()
            sb.verify_boot(load=False)
            self.assertNotIn(('modprobe', 'nvidia'), [call.args for call in run.call_args_list])

    def test_missing_loaded_module_is_error(self):
        real_is_file = Path.is_file
        def is_file(path):
            return False if path == Path('/sys/module/nvidia/version') else real_is_file(path)
        with patch.object(sb, 'secure_boot', return_value='disabled'), \
                patch.object(sb, 'run', return_value=result('620.70.10')), \
                patch.object(Path, 'is_file', is_file):
            with self.assertRaisesRegex(ValueError, 'not loaded'):
                sb.verify_boot()

    def test_smi_failure_and_loaded_version_mismatch_are_errors(self):
        real_is_file, real_read = Path.is_file, Path.read_text
        loaded = Path('/sys/module/nvidia/version')
        def is_file(path):
            return True if path == loaded else real_is_file(path)
        for version, expected in (('620.70.10', 'nvidia-smi failed'), ('old', 'differs from disk')):
            def read(path, *args, **kwargs):
                return version if path == loaded else real_read(path, *args, **kwargs)
            def command(*args, **kwargs):
                if args[0] == 'modinfo':
                    return result('Dual MIT/GPL' if 'license' in args else '620.70.10')
                return result(returncode=1, stderr='GPU initialization failed')
            with self.subTest(version=version), patch.object(sb, 'secure_boot', return_value='disabled'), \
                    patch.object(Path, 'is_file', is_file), patch.object(Path, 'read_text', read), \
                    patch.object(sb, 'run', side_effect=command):
                with self.assertRaisesRegex(ValueError, expected):
                    sb.verify_boot()
