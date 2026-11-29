"""Synthetic failure-path checks for exact-version compiler preparation."""
import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('compiler_profiles',Path(__file__).resolve().parents[1]/'scripts/compiler_profiles.py')
compiler=importlib.util.module_from_spec(spec)
spec.loader.exec_module(compiler)

class CompilerProfilesTests(unittest.TestCase):
    def test_macos_profile_requires_all_exact_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = {name: root / name for name in ('jar', 'libs', 'bridge', 'java', 'parser')}
            for name, path in paths.items():
                path.write_bytes(f'synthetic {name}'.encode())
            profile_id = 'macos-arm64-bitwig-6.1.3'
            profile = compiler.PROFILES[profile_id].copy()
            for name in ('jar', 'libs', 'bridge'):
                profile[f'{name}Sha256'] = hashlib.sha256(paths[name].read_bytes()).hexdigest()
            config = root / 'inputs.json'
            config.write_text(json.dumps({'schemaVersion': 1, 'profileId': profile_id,
                                          **{name: str(path) for name, path in paths.items()},
                                          'parserSha256': hashlib.sha256(paths['parser'].read_bytes()).hexdigest()}))
            with patch.dict(compiler.PROFILES, {profile_id: profile}):
                inputs, selected = compiler.validate_inputs(config)
                self.assertEqual(inputs['profileId'], profile_id)
                self.assertEqual(selected['platform'], 'macos-arm64')
                self.assertEqual(compiler.document_parser(inputs, selected)[0], paths['parser'])
                compiler.require_target(selected, {'bitwigVersion': '6.1.3', 'platform': 'macos-arm64'})
                with self.assertRaisesRegex(ValueError, 'workspace target'):
                    compiler.require_target(selected, {'bitwigVersion': '6.1.3', 'platform': 'windows-x86_64'})
                paths['libs'].write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'libs SHA-256 mismatch'):
                    compiler.validate_inputs(config)
                paths['libs'].unlink()
                with self.assertRaisesRegex(ValueError, 'libs is missing'):
                    compiler.validate_inputs(config)

    def test_macos_parser_pin_is_required_and_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = {'parser': str(root / 'bwmodule-parser')}
            profile = {'platform': 'macos-arm64'}
            with self.assertRaisesRegex(ValueError, 'parserSha256'):
                compiler.document_parser(inputs, profile)
            (root / 'bwmodule-parser').write_bytes(b'synthetic parser')
            inputs['parserSha256'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                compiler.document_parser(inputs, profile)

    def test_unknown_profile_and_mismatched_original_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);config=root/'inputs.json'
            config.write_text(json.dumps({'schemaVersion':1,'profileId':'unknown'}))
            with self.assertRaisesRegex(ValueError,'Unknown'):compiler.validate_inputs(config)
            jar=root/'original.jar';jar.write_bytes(b'synthetic invalid original')
            config.write_text(json.dumps({'schemaVersion':1,'profileId':'windows-x86_64-bitwig-6.1.3','jar':str(jar)}))
            with self.assertRaisesRegex(ValueError,'jar SHA-256'):compiler.validate_inputs(config)

    def test_failed_child_cannot_leave_a_stale_ast(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'own.nitro';source.write_text('original synthetic source')
            output=root/'own.nitrobin';output.write_bytes(b'stale AST')
            inputs={'java':'synthetic-java','bridge':str(root/'NitroBridge.class'),'jar':'synthetic.jar','libs':'synthetic-libs.jar'}
            with patch.object(compiler,'validate_inputs',return_value=(inputs,{'version':'6.1.3'})),patch.object(compiler.subprocess,'run',return_value=subprocess.CompletedProcess([],1,b'',b'failure')):
                with self.assertRaisesRegex(ValueError,'source parser failed'):compiler.compile_source(source,output,root/'inputs.json')
            self.assertFalse(output.exists())
