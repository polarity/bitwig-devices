"""Hybrid candidate gates; host acceptance is deliberately a separate gate."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('normalizer_hybrid_tests', ROOT/'devices/normalizer/build_hybrid.py')
hybrid = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hybrid)


class HybridLayoutTests(unittest.TestCase):
    def test_shared_hit_geometry(self):
        shader = hybrid.shader_source()
        for name, (x, y, w, h, radius) in hybrid.DIALS.items():
            self.assertGreaterEqual(x, 0)
            self.assertLessEqual(x+w, hybrid.WIDTH)
            self.assertLessEqual(y+h, hybrid.HEIGHT)
            self.assertLess(radius, min(w, h)*2)
            self.assertIn(f'{name.upper()}_CENTER = float2({(x+w/2)*4}, {(y+h/2)*4})', shader)

    def test_ui_mapping_and_read_only_source(self):
        source = (hybrid.HERE/'panel_state.nitro').read_text()
        # Lock the implemented mapping, not just a disconnected Python formula.
        for name, minimum, maximum in [('gain_db', -36, 36), ('target_lufs', -36, 0), ('ceiling_dbfs', -24, 0)]:
            expression = f'({name} + {-minimum}.0) / {maximum-minimum}.0'
            self.assertIn(expression, source)
            self.assertNotIn(name + ' =', source)
            normalized = lambda x: max(0, min(1, (x-minimum)/(maximum-minimum)))
            self.assertEqual([normalized(x) for x in (minimum-1, minimum, (minimum+maximum)/2, maximum, maximum+1)], [0, 0, .5, 1, 1])
        self.assertIn('clip_enabled ? 1.0 : 0.0', source)
        self.assertIn('audio_outport f32<4> ui;', source)

    def test_original_document_inputs_need_no_donor(self):
        source = hybrid.original_graph()
        self.assertEqual(source.metadata['data']['device_uuid'], hybrid.legacy.DEVICE_UUID)
        self.assertEqual(len(source.contents['data']['proxy_in_ports(177)']), 2)
        self.assertNotIn('Caviio', json.dumps(source.contents))
        shell = hybrid.current_format.shell()
        self.assertEqual(shell['metadata']['fields']['device_uuid']['value'], hybrid.legacy.DEVICE_UUID)
        self.assertNotIn('Caviio', json.dumps(shell))


class HybridDocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler_inputs = ROOT/'local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json'
        if not compiler_inputs.is_file():
            raise unittest.SkipTest('Requires locally built 6.1.3 compiler inputs')
        cls.temp = tempfile.TemporaryDirectory(prefix='normalizer-hybrid-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.output = Path(cls.temp.name)
        cls.report = hybrid.build_candidate(cls.output, compiler_inputs=compiler_inputs)
        cls.document = json.loads((cls.output/'normalizer-hybrid.json').read_text(encoding='utf8'))

    def test_reproducible_candidate(self):
        self.assertEqual(len(self.report['sha256']), 64)
        self.assertEqual(self.report['release_status'], 'new-gui-default')
        self.assertEqual(self.report['host_verification'], 'not-live-tested')
        self.assertIn('6.1.3', self.report['target'])

    def test_graph_and_compiled_ports(self):
        hybrid.validate(self.document, hybrid.shader_source())
        name, ports = hybrid.compiled_ports((self.output/'panel_state.nitrobin').read_bytes())
        self.assertEqual(name, 'panel_state')
        self.assertEqual(ports[False][0]['channel_count#8559'], 4)
        self.assertEqual([p['kind#8561'] for p in ports[True]], [1, 1, 1, 3, 3])
        self.assertEqual([p['name#8557'] for p in ports[False]], ['ui', 'style'])
        self.assertEqual(ports[False][1]['channel_count#8559'], 4)

    def test_adapter_uses_authoritative_hybrid_builder(self):
        adapter = hybrid.load(ROOT/'scripts/editor_adapter.py', 'normalizer_gui_adapter_test')
        output = self.output/'editor'/'Normalizer.bwdevice'
        report = adapter.run(hybrid.HERE, output, compiler_inputs=ROOT/'local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json')
        self.assertEqual(report['sha256'], self.report['sha256'])
        self.assertEqual(output.read_bytes(), (self.output/'Normalizer.bwdevice').read_bytes())

    def test_numbers_are_transparent_and_compact(self):
        fields = [o['fields'] for o in hybrid.h.iter_owned_objects(self.document['body']) if o['class_id'] == 1713]
        self.assertEqual(len(fields), 6)
        for f in fields:
            self.assertEqual(f['style#6540']['value'], 1)
            self.assertFalse(f['show_value_bar#6581']['value'])
            self.assertEqual(f['layout_settings#6226']['value']['fields']['height#6218']['value'], 4)

    def test_theme_is_persistent_and_only_drives_display(self):
        objects = list(hybrid.h.iter_owned_objects(self.document['body']))
        theme = next(o for o in objects if o['class_id'] == 180)
        theme_id = objects.index(theme) + 1
        self.assertEqual(theme['fields']['preset_identifier#701']['value'], 'THEME')
        consumers = []
        for o in objects:
            if o['class_id'] != 1721:
                continue
            connections = o['fields']['settings#6194']['value']['fields']['inport_connections#614']['value']
            if any(c['Object']['fields']['source_component#248'] == {'type': 'ObjectRef', 'value': theme_id} for c in connections):
                consumers.append(hybrid.compiled_ports(bytes(o['fields']['code_storage#10421']['value'])[1:])[0])
        self.assertEqual(consumers, ['panel_state'])
        self.assertEqual([t['name'] for t in hybrid.themes()], ['Graphite', 'Sage', 'Amber', 'Plum'])

    def test_wrong_port_metadata_is_rejected(self):
        document = copy.deepcopy(self.document)
        atom = next(o for o in hybrid.h.iter_owned_objects(document['body']) if o['class_id'] == 1721)
        atom['fields']['nitro_inputs#15756']['value'][0]['Object']['fields']['kind#8561']['value'] = 1
        with self.assertRaises(AssertionError):
            hybrid.validate(document, hybrid.shader_source())

    def test_broken_layer_order_is_rejected(self):
        document = copy.deepcopy(self.document)
        grid = next(o for o in hybrid.h.iter_owned_objects(document['body']) if o['class_id'] == 1681)
        items = grid['fields']['items#6221']['value']
        items[0], items[3] = items[3], items[0]
        with self.assertRaises(AssertionError):
            hybrid.validate(document, hybrid.shader_source())


if __name__ == '__main__':
    unittest.main()
