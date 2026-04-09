#!/usr/bin/env python3
"""Small parser smoke test for the bundled sample document."""

from pprint import pprint

from sozoku_parser import parse_info_docx


if __name__ == "__main__":
    pprint(parse_info_docx("docs/sozoku-info.docx"))
