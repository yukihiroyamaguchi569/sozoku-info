"""Integration tests for /parse-pdf old-format LLM fallback."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

import koseki_llm_parser
from app import app

TEST_DIR = Path(__file__).parent.parent / "docs" / "test-cases"


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


class _FakeClient:
    def __init__(self, response_text: str = "", *, raises: Exception | None = None):
        self.response_text = response_text
        self.raises = raises
        self.calls: list[dict] = []

    def generate(self, *, pdf_bytes, prompt, response_schema, model, timeout) -> str:
        self.calls.append({"model": model, "timeout": timeout})
        if self.raises:
            raise self.raises
        return self.response_text


def _good_response() -> str:
    return json.dumps({
        "decedent": {
            "name": "山田 太郎",
            "last_domicile": "千葉県千葉市中央区中央一丁目2番地",
            "last_address": "",
            "birth_date": "昭和二十年一月一日",
            "death_date": "令和五年一月一日",
        },
        "heirs": [
            {"name": "山田 花子", "address": "", "relationship": "妻", "birth_date": "昭和二十五年三月三日"},
            {"name": "山田 一郎", "address": "", "relationship": "長男", "birth_date": "昭和五十年五月五日"},
        ],
    })


def _post_pdf(
    client,
    filename: str,
    *,
    enable_llm_fallback: str = "0",
    gemini_api_key: str | None = None,
    file_bytes: bytes | None = None,
):
    path = TEST_DIR / filename
    if file_bytes is None:
        if not path.exists():
            pytest.skip(f"{filename} not found")
        file_bytes = path.read_bytes()
    data = {
        "file": (io.BytesIO(file_bytes), filename),
        "enable_llm_fallback": enable_llm_fallback,
    }
    if gemini_api_key is not None:
        data["gemini_api_key"] = gemini_api_key
    return client.post("/parse-pdf", data=data, content_type="multipart/form-data")


def _patch_factory(monkeypatch, fake: _FakeClient):
    monkeypatch.setattr(koseki_llm_parser, "_client_factory", lambda api_key=None: fake)
    monkeypatch.setattr(koseki_llm_parser, "_enforce_page_limit", lambda _b: None)


def test_old_format_without_consent_returns_415(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    fake = _FakeClient(_good_response())
    _patch_factory(monkeypatch, fake)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="0")
    assert res.status_code == 415
    body = res.get_json()
    assert body["document_type"] == "old_format"
    assert "未対応" in body["error"]
    assert fake.calls == []


def test_old_format_without_api_key_returns_415(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    fake = _FakeClient(_good_response())
    _patch_factory(monkeypatch, fake)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1")
    assert res.status_code == 415
    body = res.get_json()
    assert body["document_type"] == "old_format"
    assert body.get("error_code") == "missing_api_key"
    assert any("APIキー" in w for w in body["warnings"])
    assert fake.calls == []


def test_old_format_with_form_api_key_succeeds(client, monkeypatch):
    """ブラウザ localStorage 由来の API キー（フォーム経由）で LLM 解析が走る。"""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)  # サーバ側未設定
    captured = {}

    def fake_factory(api_key=None):
        captured["api_key"] = api_key
        return _FakeClient(_good_response())

    monkeypatch.setattr(koseki_llm_parser, "_client_factory", fake_factory)
    monkeypatch.setattr(koseki_llm_parser, "_enforce_page_limit", lambda _b: None)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1", gemini_api_key="user-form-key")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert captured["api_key"] == "user-form-key"


def test_old_format_form_key_takes_precedence_over_env(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    captured = {}

    def fake_factory(api_key=None):
        captured["api_key"] = api_key
        return _FakeClient(_good_response())

    monkeypatch.setattr(koseki_llm_parser, "_client_factory", fake_factory)
    monkeypatch.setattr(koseki_llm_parser, "_enforce_page_limit", lambda _b: None)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1", gemini_api_key="form-key")
    assert res.status_code == 200
    assert captured["api_key"] == "form-key"


def test_old_format_empty_form_key_falls_back_to_env(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    captured = {}

    def fake_factory(api_key=None):
        captured["api_key"] = api_key
        return _FakeClient(_good_response())

    monkeypatch.setattr(koseki_llm_parser, "_client_factory", fake_factory)
    monkeypatch.setattr(koseki_llm_parser, "_enforce_page_limit", lambda _b: None)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1", gemini_api_key="")
    assert res.status_code == 200
    assert captured["api_key"] == "env-key"


def test_old_format_with_llm_success(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    fake = _FakeClient(_good_response())
    _patch_factory(monkeypatch, fake)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1")
    assert res.status_code == 200, res.get_data(as_text=True)
    body = res.get_json()
    assert body["document_type"] == "old_format_llm"
    assert body["source"]["llm_used"] is True
    assert body["source"]["llm_model"] == "gemini-3-flash-preview"
    assert "太郎" in body["partial"]["decedent"]["name"]
    assert body["partial"]["decedent"]["death_date"] == "令和5年1月1日"
    names = [h["name"] for h in body["partial"]["heirs"]]
    assert any("花子" in n for n in names)
    assert any("一郎" in n for n in names)
    assert any("Gemini" in w for w in body["warnings"])
    assert len(fake.calls) == 1


def test_old_format_llm_timeout_returns_504(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    fake = _FakeClient(raises=koseki_llm_parser.LLMTimeoutError("deadline"))
    _patch_factory(monkeypatch, fake)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1")
    assert res.status_code == 504
    body = res.get_json()
    assert "タイムアウト" in body["error"]
    # internal exception detail must not leak
    assert "deadline" not in body["error"]


def test_old_format_llm_parse_error_returns_422(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    fake = _FakeClient("not json at all")  # triggers LLMParseError inside parser
    _patch_factory(monkeypatch, fake)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1")
    assert res.status_code == 422
    assert "解釈" in res.get_json()["error"]


def test_old_format_llm_empty_response_returns_422(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    fake = _FakeClient(json.dumps({"decedent": {}, "heirs": []}))
    _patch_factory(monkeypatch, fake)

    res = _post_pdf(client, "test1.pdf", enable_llm_fallback="1")
    assert res.status_code == 422


def test_full_cert_path_unaffected_by_llm_flag(client, monkeypatch):
    """新様式PDFで enable_llm_fallback=1 でもLLMは呼ばれない。"""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    fake = _FakeClient(_good_response())
    _patch_factory(monkeypatch, fake)

    res = _post_pdf(client, "test4.pdf", enable_llm_fallback="1")
    assert res.status_code == 200
    body = res.get_json()
    assert body["document_type"] == "full_cert"
    assert fake.calls == [], "LLM should not be called for new-format PDFs"
    assert body["source"].get("llm_used") is None or body["source"].get("llm_used") is False
