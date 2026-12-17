import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from build_cache import build, cache_key, render

HERE = Path(__file__).resolve().parent


def cli(*args):
    return subprocess.run([sys.executable, "-B", str(HERE / "build_cache.py"),
                           *map(str, args)], cwd=HERE, text=True, capture_output=True,
                          timeout=15)


class BuildCacheTests(unittest.TestCase):
    def test_cli_measures_three_phases_and_verifies_artifacts(self):
        p = cli("pages.example.txt", "--copies", 8)
        self.assertEqual(p.returncode, 0, p.stderr)
        obj = json.loads(p.stdout)
        for phase, hits, misses in (("fresh", 0, 8), ("warm", 8, 0), ("after_edit", 7, 1)):
            self.assertEqual((obj[phase]["hits"], obj[phase]["misses"]), (hits, misses))
            self.assertEqual(obj[phase]["documents"], 8)
            self.assertGreaterEqual(obj[phase]["elapsed_ms"], 0)
        self.assertEqual(obj["fresh"]["output_sha256"], obj["warm"]["output_sha256"])
        self.assertNotEqual(obj["fresh"]["output_sha256"], obj["after_edit"]["output_sha256"])
        self.assertEqual(obj["changed_outputs"], 1)
        self.assertTrue(obj["after_edit_matches_clean_build"])

    def test_one_page_cli(self):
        p = cli("pages.example.txt", "--copies", 1)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["after_edit"]["misses"], 1)

    def test_multiple_sources_repeat_deterministically(self):
        args = ("pages.example.txt", "pages.example.txt", "--copies", 2)
        first, second = (json.loads(cli(*args).stdout) for _ in range(2))
        self.assertEqual(first["fresh"]["misses"], 4)
        self.assertEqual(first["after_edit"]["output_sha256"],
                         second["after_edit"]["output_sha256"])

    def test_invalid_utf8_and_copy_count_are_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.txt"
            path.write_bytes(b"\xff")
            inv = cli(path)
        self.assertEqual(inv.returncode, 2)
        self.assertEqual(inv.stdout, "")
        invalid_count = cli("pages.example.txt", "--copies", 0)
        self.assertEqual(invalid_count.returncode, 2)
        self.assertIn("1 to 500", invalid_count.stderr)

    def test_oversized_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "big.txt"
            path.write_bytes(b"x" * 250_001)
            inv = cli(path)
        self.assertEqual(inv.returncode, 2)
        self.assertIn("250,000", inv.stderr)

    def test_input_markup_is_escaped_not_executed(self):
        artifact = render(b"# <script>\n<script>alert('x')</script>")
        self.assertNotIn(b"<script>", artifact)
        self.assertIn(b"<h1>&lt;script&gt;</h1>", artifact)

    def test_same_bytes_reuse_the_entry_and_change_gets_a_new_key(self):
        self.assertNotEqual(cache_key(b"old"), cache_key(b"new"))
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            phase, compiled = build([b"one", b"one", b"two"], cache)
            self.assertEqual((phase.hits, phase.misses), (1, 2))
            self.assertEqual(compiled[0], compiled[1])
            self.assertEqual(len(list(cache.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
