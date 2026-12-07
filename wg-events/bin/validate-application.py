#!/usr/bin/env python3
"""
Validate a pasted application form for completeness.

Usage:
    uv run validate-application.py < application.txt
    pbpaste | uv run validate-application.py

Checks that all required fields are filled in (not blank after the colon).
"""
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///

import re
import sys

REQUIRED_FIELDS = {
    "SPEAKER TRAVEL": [
        "Name:", "Email:", "Conference name:", "Conference dates:",
        "Conference location", "Talk title:", "Has the talk been accepted?",
        "Traveling from", "TOTAL ESTIMATED COST", "Amount requested",
    ],
    "MEETUP FUNDING": [
        "Name:", "Email:", "Date:", "Venue (name + address)", "Expected attendance:",
        "TOTAL REQUESTED",
    ],
    "SPRINT FUNDING": [
        "Name:", "Apache ID:", "Date:", "Venue (name + address)", "Apache project:",
        "TOTAL REQUESTED", "Number of experienced reviewers",
    ],
    "SUMMIT FUNDING": [
        "Name:", "Apache ID:", "Date:", "Venue (name + address)", "Apache project:",
        "TOTAL REQUESTED", "PMC approval link",
    ],
    "MATERIALS PRE-APPROVAL": [
        "Event name:", "Event date:", "TOTAL REQUESTED", "Name:", "Email:",
    ],
}


def field_pattern(label):
    """Regex for one form line: optional "N." prefix, the label, any
    parenthetical or bracketed hint, a colon, then the value.

    The label must start the line, so "Date:" cannot match inside
    "Conference dates:". The hint between the label and the colon may
    not contain a colon or a newline, so a match never spans lines.
    """
    stem = re.escape(label.rstrip(":"))
    return re.compile(
        r"^[ \t]*(?:\d+\.[ \t]*)?" + stem + r"[^:\n]*:[ \t]*(?P<value>[^\n]*)$",
        re.IGNORECASE | re.MULTILINE,
    )


def is_blank(value):
    """True if the value is empty or still a template placeholder."""
    value = value.strip()
    if not value or value == "$":
        return True
    # Untouched placeholder such as "[Yes/No]" or "$[amount]".
    return bool(re.fullmatch(r"\$?\[[^\]]*\]", value))


def detect_form_type(text):
    for key in REQUIRED_FIELDS:
        if key in text:
            return key
    return None


def check_form(text, form_type):
    """Return a list of problems; an empty list means the form is complete."""
    problems = []
    for field in REQUIRED_FIELDS[form_type]:
        matches = list(field_pattern(field).finditer(text))
        if not matches:
            problems.append(f"MISSING FIELD: '{field}' not found in form")
        elif all(is_blank(m.group("value")) for m in matches):
            problems.append(f"BLANK: '{field}' has no value")
    return problems


def main():
    text = sys.stdin.read()

    form_type = detect_form_type(text)
    if not form_type:
        print("ERROR: Could not identify form type.")
        print("Expected one of:", list(REQUIRED_FIELDS.keys()))
        sys.exit(1)

    print(f"Form type: {form_type}")
    print()

    missing = check_form(text, form_type)
    if missing:
        print(f"ISSUES ({len(missing)}):")
        for m in missing:
            print(f"  - {m}")
        sys.exit(1)
    print("All required fields present and filled.")
    sys.exit(0)


if __name__ == "__main__":
    main()
