"""Standalone tests (no pytest needed): python3 tests/test_check_report.py"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_report.py"
sys.path.insert(0, str(SCRIPT.parent))
import check_report  # noqa: E402


def run(text=None, args=None):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "report.md"
        if text is not None:
            p.write_text(text, encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), *(args if args is not None else [str(p)])],
                           capture_output=True, text=True)
        return r.returncode, json.loads(r.stdout)


class CheckReport(unittest.TestCase):
    def test_well_formed_ids_pass_and_dedupe_in_order(self):
        text = ("COUSR02C reads USRSEC (ev:d58a88b4fbb0, ev:f85da1e6f11c).\n"
                "Again `ev:d58a88b4fbb0`; and [ev:a1954d865245].\n")
        code, out = run(text)
        self.assertEqual(code, 0)
        ids = ["ev:d58a88b4fbb0", "ev:f85da1e6f11c", "ev:a1954d865245"]
        self.assertEqual(out, {"cited_ids": ids, "malformed": [], "evidence_call": {"ids": ids}})

    def test_line_numbers_and_bad_shapes_are_malformed(self):
        text = ("cites ev:514 and ev:1846, ev:A1954D865245 (upper), ev:a1954d86524 (11), "
                "ev:a1954d8652450 (13), EV:zz, ev: 624, and a good ev:a1954d865245.")
        code, out = run(text)
        self.assertEqual(code, 1)
        self.assertEqual(out["malformed"], ["ev:514", "ev:1846", "ev:A1954D865245", "ev:a1954d86524",
                                            "ev:a1954d8652450", "EV:zz", "ev:"])
        self.assertEqual(out["evidence_call"], {"ids": ["ev:a1954d865245"]})
        self.assertEqual(len(out["cited_ids"]), 8)

    def test_words_ending_in_ev_are_not_citations(self):
        self.assertEqual(check_report.check("prev:x dev:y ev_x:1")["cited_ids"], [])

    def test_no_citations(self):
        code, out = run("# Report\nNo evidence here.\n")
        self.assertEqual((code, out["cited_ids"], out["malformed"]), (0, [], []))

    def test_unreadable_or_missing_argument_is_exit_2(self):
        code, out = run(args=["/nonexistent/report.md"])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", out["error"])
        code, out = run(args=[])
        self.assertEqual(code, 2)
        self.assertIn("usage", out["error"])


if __name__ == "__main__":
    unittest.main()
