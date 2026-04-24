#!/usr/bin/env python3
"""Smoke test: parse all test-case PDFs and print results."""

from __future__ import annotations

import pprint
import sys
from pathlib import Path

from koseki_pdf_parser import parse_koseki_pdf

TEST_DIR = Path(__file__).parent / "docs" / "test-cases"

EXPECTED_TYPES = {
    "test1.pdf": "old_format",
    "test2.pdf": "old_format",
    "test3.pdf": "removed_cert",
    "test4.pdf": "full_cert",
    "test5.pdf": "attached_ledger",
}


def main() -> None:
    failures = 0
    for name, expected in EXPECTED_TYPES.items():
        path = TEST_DIR / name
        if not path.exists():
            print(f"[SKIP] {name} not found")
            continue

        result = parse_koseki_pdf(path, enable_ocr=False, filename=name)
        ok = result.document_type == expected
        status = "OK  " if ok else "FAIL"
        if not ok:
            failures += 1
        print(f"[{status}] {name}  type={result.document_type!r}  (expected {expected!r})")
        if result.warnings:
            print(f"      warnings: {result.warnings}")
        if result.document_type not in ("old_format", "unknown"):
            print("      partial:")
            pprint.pprint(result.partial, indent=6, width=100)
        print()

    if failures:
        print(f"{failures} file(s) had unexpected types.")
        sys.exit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()
