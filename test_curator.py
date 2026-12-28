import hashlib
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from curator import DEMO, build, fetch


class CuratorTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "test.sqlite"

    def load(self, data=DEMO):
        return build(data, "test", self.out)

    def test_study_counts(self):
        self.assertEqual(self.load(), [("P1", 2, 2, 3, 1), ("P2", 1, 1, 1, 0)])

    def test_traceability(self):
        self.load()
        with closing(sqlite3.connect(self.out)) as db:
            self.assertEqual(db.execute("SELECT DISTINCT snapshot FROM run_metadata").fetchall(),
                             [(hashlib.sha256(DEMO).hexdigest(),)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_reject_duplicate_run(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.load(DEMO.replace(b"R2", b"R1"))
        self.assertFalse(self.out.exists())

    def test_conflicting_experiment(self):
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.load(DEMO.replace(b"E2", b"E1"))
        self.assertFalse(self.out.exists())

    def test_incomplete_input(self):
        for raw in (b"", DEMO.splitlines()[0], DEMO.replace(b"S1", b""), DEMO + b"short\n"):
            with self.assertRaises(ValueError):
                self.load(raw)
            self.assertFalse(self.out.exists())

    def test_no_overwrite(self):
        self.out.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            self.load()
        self.assertEqual(self.out.read_bytes(), b"original")

    @patch("curator.urlopen")
    def test_ena_query(self, request):
        request.return_value.__enter__.return_value.read.return_value = DEMO
        self.assertEqual(fetch("ERP000001"), DEMO)
        self.assertIn("result=read_run", request.call_args.args[0])

    def test_bad_accession(self):
        with self.assertRaises(ValueError):
            fetch("invalid")
