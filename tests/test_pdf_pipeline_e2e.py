"""End-to-end test: docs/test-cases/test{1..5}.pdf から法定相続情報PDFが生成できることを確認する。

parse_koseki_pdf -> (旧様式なら parse_old_format_with_llm) -> generate_pdf までを通し、
返ったバイナリが `%PDF-` で始まる有効な PDF であることを検証する。

旧様式（test1, test2）は LLM 呼び出しが必要なため、tests/test_app_llm_fallback.py と
同じ _FakeClient パターンで `_client_factory` を差し替え、ネットワーク不要で動かす。
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

import koseki_llm_parser
from koseki_pdf_parser import parse_koseki_pdf
from koseki_llm_parser import parse_old_format_with_llm
from pdf_generator import generate_pdf


TEST_DIR = Path(__file__).parent.parent / "docs" / "test-cases"


CASES = [
    ("test1.pdf", "old_format"),
    ("test2.pdf", "old_format"),
    ("test3.pdf", "removed_cert"),
    ("test4.pdf", "full_cert"),
    ("test5.pdf", "attached_ledger"),
]


class _FakeClient:
    def __init__(self, response_text: str):
        self.response_text = response_text

    def generate(self, *, pdf_bytes, prompt, response_schema, model, timeout) -> str:
        return self.response_text


def _canned_llm_response() -> str:
    return json.dumps({
        "decedent": {
            "name": "山田 太郎",
            "last_domicile": "千葉県千葉市中央区中央一丁目2番地",
            "last_address": "千葉県千葉市中央区中央一丁目2番3号",
            "birth_date": "昭和二十年一月一日",
            "death_date": "令和五年一月一日",
        },
        "heirs": [
            {"name": "山田 花子", "address": "千葉県千葉市中央区中央一丁目2番3号",
             "relationship": "妻", "birth_date": "昭和二十五年三月三日"},
            {"name": "山田 一郎", "address": "東京都新宿区西新宿一丁目1番1号",
             "relationship": "長男", "birth_date": "昭和五十年五月五日"},
        ],
    })


@pytest.mark.parametrize("filename,expected_type", CASES)
def test_pipeline_produces_valid_pdf(filename, expected_type, monkeypatch):
    path = TEST_DIR / filename
    if not path.exists():
        pytest.skip(f"{filename} not found")

    raw = path.read_bytes()
    result = parse_koseki_pdf(io.BytesIO(raw), enable_ocr=False, filename=filename)
    assert result.document_type == expected_type, (
        f"{filename}: 期待 {expected_type} / 実際 {result.document_type}"
    )

    if expected_type == "old_format":
        fake = _FakeClient(_canned_llm_response())
        monkeypatch.setattr(koseki_llm_parser, "_client_factory", lambda api_key=None: fake)
        monkeypatch.setattr(koseki_llm_parser, "_enforce_page_limit", lambda _b: None)
        partial = parse_old_format_with_llm(
            raw, api_key="dummy", model="gemini-2.5-flash", filename=filename,
        )
    else:
        partial = result.partial

    if not partial["decedent"].get("name"):
        pytest.fail(f"{filename}: パーサが被相続人氏名を抽出できなかった")
    if not partial["heirs"]:
        pytest.fail(f"{filename}: パーサが相続人を抽出できなかった")

    payload = {
        "decedent": partial["decedent"],
        "heirs": partial["heirs"],
        "creator": {
            "date": "令和8年4月27日",
            "name": "テスト 太郎",
            "address": "東京都千代田区千代田1番1号",
        },
    }
    pdf_bytes = generate_pdf(payload)

    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF-"), (
        f"{filename}: 生成バイト列が PDF ヘッダで始まっていない"
    )
    assert len(pdf_bytes) > 1000, (
        f"{filename}: 生成 PDF が小さすぎる ({len(pdf_bytes)} bytes)"
    )
