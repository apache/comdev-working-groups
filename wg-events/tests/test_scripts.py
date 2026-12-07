"""
Unit tests for bin/validate-application.py and bin/update-summary.py.

Run from the wg-events directory:

    uv run --with pyyaml python -m unittest discover -s tests -v
"""

import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    """Import a script whose file name contains a hyphen."""
    path = ROOT / "bin" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


validate = load("validate-application")
summary_mod = load("update-summary")


def form_template(doc):
    """Return the first fenced block in a process document: the blank form."""
    text = (ROOT / doc).read_text()
    return re.search(r"```\n(.*?)```", text, re.DOTALL).group(1)


def fill(template, label, value):
    """Put value after the colon on the first line containing label."""
    out = []
    done = False
    for line in template.splitlines():
        if not done and label in line and line.rstrip().endswith((":", "$")):
            line = line.rstrip() + " " + value if line.endswith(":") else line + value
            done = True
        out.append(line)
    assert done, label
    return "\n".join(out)


FORMS = {
    "application-form.md": "SPEAKER TRAVEL",
    "meetup-request.md": "MEETUP FUNDING",
    "sprint-request.md": "SPRINT FUNDING",
    "summit-request.md": "SUMMIT FUNDING",
    "materials-reimbursement.md": "MATERIALS PRE-APPROVAL",
}


class ValidateTemplates(unittest.TestCase):
    def test_every_blank_form_is_identified_and_fully_flagged(self):
        for doc, form_type in FORMS.items():
            with self.subTest(doc=doc):
                text = form_template(doc)
                self.assertEqual(validate.detect_form_type(text), form_type)
                problems = validate.check_form(text, form_type)
                fields = validate.REQUIRED_FIELDS[form_type]
                self.assertEqual(len(problems), len(fields), problems)
                self.assertFalse(
                    [p for p in problems if p.startswith("MISSING")],
                    "a required label is not in the published form",
                )

    def test_every_required_label_exists_in_its_form(self):
        for doc, form_type in FORMS.items():
            text = form_template(doc)
            for field in validate.REQUIRED_FIELDS[form_type]:
                with self.subTest(doc=doc, field=field):
                    self.assertTrue(validate.field_pattern(field).search(text))


class ValidateBlankDetection(unittest.TestCase):
    """The labels that used to match partway and read the rest as a value."""

    def blank(self, line, field):
        matches = list(validate.field_pattern(field).finditer(line))
        self.assertTrue(matches, f"{field!r} did not match {line!r}")
        return all(validate.is_blank(m.group("value")) for m in matches)

    def test_empty_total_requested_is_blank(self):
        self.assertTrue(self.blank("   TOTAL REQUESTED (max $400): $", "TOTAL REQUESTED"))

    def test_filled_total_requested_is_filled(self):
        self.assertFalse(self.blank("   TOTAL REQUESTED (max $400): $350", "TOTAL REQUESTED"))

    def test_labels_with_hints_after_the_name(self):
        cases = [
            ("   Conference location (city, country):", "Conference location"),
            ("   Traveling from (city, country):", "Traveling from"),
            ("   Amount requested from ComDev (up to $3,000):", "Amount requested"),
            ("   Venue (name + address):", "Venue"),
            ("   Has the talk been accepted? [Yes/Submitted/Invited]:",
             "Has the talk been accepted?"),
        ]
        for line, field in cases:
            with self.subTest(field=field):
                self.assertTrue(self.blank(line, field))
                self.assertFalse(self.blank(line + " value", field))

    def test_template_placeholders_count_as_blank(self):
        for value in ("$", "[Yes/No]", "$[X]", "   "):
            with self.subTest(value=value):
                self.assertTrue(validate.is_blank(value))

    def test_date_label_does_not_match_inside_other_labels(self):
        text = "   Conference dates: 2027-05-01\n"
        self.assertIsNone(validate.field_pattern("Date:").search(text))


class ValidateFilledForms(unittest.TestCase):
    def test_filled_meetup_passes(self):
        text = form_template("meetup-request.md")
        for label, value in [
            ("Name:", "Ada"), ("Email:", "ada@example.org"), ("Date:", "2027-03-01"),
            ("Venue (name + address)", "Library, 1 Main St"),
            ("Expected attendance:", "30"), ("TOTAL REQUESTED", "$300"),
        ]:
            text = fill(text, label, value)
        self.assertEqual(validate.check_form(text, "MEETUP FUNDING"), [])

    def test_one_empty_total_fails_the_form(self):
        text = form_template("meetup-request.md")
        for label, value in [
            ("Name:", "Ada"), ("Email:", "ada@example.org"), ("Date:", "2027-03-01"),
            ("Venue (name + address)", "Library"), ("Expected attendance:", "30"),
        ]:
            text = fill(text, label, value)
        problems = validate.check_form(text, "MEETUP FUNDING")
        self.assertEqual(len(problems), 1)
        self.assertIn("TOTAL REQUESTED", problems[0])


class SummaryParsing(unittest.TestCase):
    def test_amount_uses_first_number_only(self):
        self.assertEqual(summary_mod.parse_amount("$3,000 (2 people)"), 3000)
        self.assertEqual(summary_mod.parse_amount("$2,400"), 2400)
        self.assertEqual(summary_mod.parse_amount("$[X]"), 0)
        self.assertEqual(summary_mod.parse_amount(""), 0)

    def test_status_normalization(self):
        for raw in ("RECEIPTS FILED", "receipts-filed", "RECEIPTS_FILED"):
            self.assertEqual(summary_mod.normalize_status(raw), "receipts_filed")
        self.assertEqual(summary_mod.normalize_status(""), "applied")


def write_grant(folder, name, status, approved, actual="$0"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.txt").write_text(
        f"SPEAKER TRAVEL GRANT\n====================\nStatus: {status}\n"
        f"Approved amount: {approved}\nActual spend:    {actual}\n"
    )


def blank_summary():
    return {k: {"budget": 1000} for k in summary_mod.CATEGORIES}


class SummaryTotals(unittest.TestCase):
    def test_missing_folders_give_zero_totals_without_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_grant(base / "meetups", "a", "APPROVED", "$300")
            result = summary_mod.update_summary(blank_summary(), base)
        self.assertEqual(result["sprints"]["totals"]["approved_amount"], 0)
        self.assertEqual(result["sprints"]["totals"]["remaining"], 1000)
        self.assertEqual(result["grand_totals"]["budget"], 5000)
        self.assertEqual(result["grand_totals"]["approved_amount"], 300)
        self.assertEqual(result["grand_totals"]["remaining"], 4700)

    def test_applied_denied_withdrawn_are_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            folder = base / "speaker-travel"
            write_grant(folder, "a", "APPLIED", "$500")
            write_grant(folder, "b", "DENIED", "$500")
            write_grant(folder, "c", "WITHDRAWN", "$500")
            write_grant(folder, "d", "APPROVED", "$500")
            write_grant(folder, "e", "RECEIPTS FILED", "$400")
            write_grant(folder, "f", "REIMBURSED", "$300", actual="$250")
            result = summary_mod.update_summary(blank_summary(), base)
        totals = result["speaker_travel"]["totals"]
        self.assertEqual(totals["approved_count"], 3)
        self.assertEqual(totals["approved_amount"], 1200)
        self.assertEqual(totals["disbursed_count"], 1)
        self.assertEqual(totals["disbursed_amount"], 250)
        self.assertEqual(totals["remaining"], -200)
        self.assertEqual(len(result["speaker_travel"]["grants"]), 6)

    def test_note_with_second_number_does_not_inflate_amount(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_grant(base / "summits", "a", "APPROVED", "$3,000 (2 people)")
            result = summary_mod.update_summary(blank_summary(), base)
        self.assertEqual(result["summits"]["totals"]["approved_amount"], 3000)


if __name__ == "__main__":
    unittest.main()
