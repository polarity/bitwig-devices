"""Regression tests for the normal preflight's embedded Nitro source matcher."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

from devices.common.nitro_storage import source_fields

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from nitro_storage_preflight import match_embedded_sources


class NitroStorageTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "core.nitro"
        self.path.write_bytes("module fixture\r\n// ä\r\n".encode())
        self.paths = {self.path.name: self.path}
        self.atom = {"class_id": 1721, "fields": source_fields(self.path)}
        self.children = [{"Object": self.atom}]
        self.document = {"body": {"fields": {"children": {"type": "ObjectList", "value": self.children}}}}

    def test_stable_utf8_repeated_instances_and_stock_paths(self):
        self.assertEqual(bytes(self.atom["fields"]["code_storage#10421"]["value"]),
                         "\0module fixture\n// ä\n".encode())
        second = deepcopy(self.atom)
        self.children.extend([{"Object": second}, {"Object": {"class_id": 1721, "fields": {
            "#11360": {"type": "Bool", "value": True},
            "#11357": {"type": "String", "value": "stock.nitro"},
        }}}])
        matches, errors = match_embedded_sources(self.document, self.paths)
        self.assertEqual(matches, {id(self.atom): self.path.name, id(second): self.path.name})
        self.assertEqual(errors, [])

    def test_wrong_storage_flag_prefix_or_source_fails(self):
        for field, value in (("is_code_storage_binary_ast#14616", True),
                             ("use_code_path#11360", True),
                             ("code_storage#10421", [0, *b"other source"]),
                             ("code_storage#10421", [*b"module fixture\n// \xc3\xa4\n"])):
            with self.subTest(field=field, value=value):
                atom = deepcopy(self.atom)
                atom["fields"][field]["value"] = value
                self.children[:] = [{"Object": atom}]
                matches, errors = match_embedded_sources(self.document, self.paths)
                self.assertEqual(matches, {})
                self.assertEqual(len(errors), 2)

    def test_declared_source_missing_from_document_fails(self):
        unused = self.path.with_name("unused.nitro")
        unused.write_bytes(b"module unused\n")
        _, errors = match_embedded_sources(self.document, self.paths | {unused.name: unused})
        self.assertEqual(errors, ["unused.nitro is declared but absent from embedded Nitro storage."])
