import os
import tempfile
import unittest
from pathlib import Path

from chiron.career_memory import CareerMemory


class TokenFiles(unittest.TestCase):
    def test_secrets_stay_in_new_file_and_existing_files_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            memory = CareerMemory(folder / "data")
            token_file = folder / "개인 파일"
            account = memory.create_account(token_file)
            token = token_file.read_text(encoding="ascii").strip()
            self.assertNotIn(token, str(account))
            self.assertEqual(memory.read(token)["profile"]["version"], 0)
            self.assertTrue(account["account_id"])
            if os.name != "nt":
                self.assertEqual(token_file.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                memory.create_account(token_file)
            self.assertEqual(token_file.read_text(encoding="ascii").strip(), token)
            with memory.db.transaction() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 1)
