import json
import tempfile
import unittest
from pathlib import Path

from scripts.documentation_contract import BEGIN, END, entry_exists, schema_references, sync_block
from scripts.verify_docs import command_contract, guide_versions, historical, install_examples


class DocumentationContractTests(unittest.TestCase):
    def test_current_zip_checked_even_when_historical_versions_are_valid(self):
        text = "v0.3.0rc4는 로컬 검증용 후보입니다. 팀이 제공한 rc3 ZIP. 지난 v0.3.0rc2 기록."
        name = "docs/INSTALLATION.md"
        self.assertEqual(len(guide_versions(name, text, "0.3.0rc4", "0.3.0rc2")), 1)
        self.assertEqual(
            guide_versions(name, text.replace("rc3 ZIP", "rc4 ZIP"), "0.3.0rc4", "0.3.0rc2"),
            [],
        )
        self.assertTrue(historical(Path("docs/RELEASE-0.3.0rc2.md")))
        self.assertFalse(historical(Path(name)))

    def test_install_target_and_last_confirmed_publication_have_separate_evidence(self):
        name = "docs/installation/EN.md"
        source = "# Install PROJECT CHIRON v0.3.3\nThe published GitHub prerelease is v0.3.1."
        versions = ("0.3.3", "0.3.1", "0.3.3")
        self.assertEqual(guide_versions(name, source, *versions), [])
        premature = source.replace("prerelease is v0.3.1", "prerelease is v0.3.3")
        self.assertEqual(len(guide_versions(name, premature, *versions)), 1)
        stale = source.replace("Install PROJECT CHIRON v0.3.3", "Install PROJECT CHIRON v0.3.1")
        self.assertTrue(guide_versions(name, stale, *versions))

    def test_update_preserves_prose_and_rejects_ambiguous_markers(self):
        prev = f"earlier notes\n{BEGIN}\nold\n{END}\nhand-written limitation\n"
        new = f"{BEGIN}\nfrom JSON\n{END}"
        self.assertEqual(sync_block(prev, new), prev.replace("\nold\n", "\nfrom JSON\n"))
        for bad in (prev.replace(BEGIN, ""), prev + END, END + BEGIN):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sync_block(bad, new)

    def test_missing_schema_pointer_and_invalid_array_indexes_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            path = root / "local.schema.json"
            path.write_text(
                json.dumps(
                    {
                        "$defs": {"part/a": [{"type": "number"}]},
                        "allOf": [
                            {"$ref": "#/$defs/part~1a/0"},
                            {"$ref": "#/$defs/missing"},
                            {"$ref": "#/$defs/part~1a/-1"},
                            {"$ref": "../external.schema.json"},
                            {"$ref": "https://example.org/external.schema.json"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            counts, errors = schema_references(root, [path])
            self.assertEqual(counts, {"local": 4, "external_inventory_only": 1})
            self.assertEqual(len(errors), 3)

    def test_module_entry_must_be_the_named_method(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / "engine.py").write_text(
                "class Store:\n    def pool(self): pass\n", encoding="utf-8"
            )
            self.assertTrue(entry_exists(root, "engine.py:Store.pool"))
            self.assertFalse(entry_exists(root, "engine.py:pool"))
            self.assertFalse(entry_exists(root, "engine.py:Store.missing"))

    def test_wrapper_commands_use_actual_installer_subcommands(self):
        script, options, action = install_examples("sh install.sh unknown-action --client codex")
        allowed, actions = command_contract(script)
        self.assertTrue(options <= allowed)
        self.assertIn("refresh-public", actions)
        self.assertNotIn(action, actions)
