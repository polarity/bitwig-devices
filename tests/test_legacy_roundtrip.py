"""Original synthetic fixtures for byte retention and nested mutation handling."""

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devices"))
from common.legacy_document import parse_legacy_document, serialize_legacy_document


class LegacyRoundtripTests(unittest.TestCase):
    fixture = (
        b'BtWg00010001{class : "meta", data : {label : "Original"}}\r\n'
        b'{class : "float_core.device_contents(151)", data : {values : [1, 2]}}\n'
    )

    def test_unmodified_lazy_json_preserves_exact_bytes(self):
        self.assertEqual(serialize_legacy_document(parse_legacy_document(self.fixture)), self.fixture)

    def test_nested_mutation_is_written_and_remains_stable(self):
        document = parse_legacy_document(self.fixture)
        document.contents["data"]["values"][0] = True
        payload = serialize_legacy_document(document)
        self.assertNotEqual(payload, self.fixture)
        recovered = parse_legacy_document(payload)
        self.assertIs(recovered.contents["data"]["values"][0], True)
        self.assertEqual(serialize_legacy_document(recovered), payload)
