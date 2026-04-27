"""Unit tests for koseki_llm_parser (no real Gemini API calls)."""

from __future__ import annotations

import json

import pytest

import koseki_llm_parser
from koseki_llm_parser import (
    LLMParseError,
    LLMUnavailableError,
    _post_process,
    _response_schema,
    parse_old_format_with_llm,
)


# ---------------------------------------------------------------------------
# _post_process
# ---------------------------------------------------------------------------

def test_post_process_normalizes_dates():
    out = _post_process({
        "decedent": {
            "name": "山田 太郎",
            "last_domicile": "千葉県千葉市中央区中央一丁目2番地",
            "last_address": "",
            "birth_date": "昭和四十二年三月十日",
            "death_date": "令和五年十月十五日",
        },
        "heirs": [{
            "name": "山田 花子",
            "address": "",
            "relationship": "妻",
            "birth_date": "昭和四十五年四月一日",
        }],
    })
    assert out["decedent"]["birth_date"] == "昭和42年3月10日"
    assert out["decedent"]["death_date"] == "令和5年10月15日"
    assert out["heirs"][0]["birth_date"] == "昭和45年4月1日"


def test_post_process_fills_empty_heir_template():
    out = _post_process({
        "decedent": {
            "name": "山田 太郎",
            "last_domicile": "千葉県",
            "last_address": "",
            "birth_date": "昭和20年1月1日",
            "death_date": "令和5年1月1日",
        },
        "heirs": [{"name": "山田 花子", "address": "", "relationship": "妻", "birth_date": ""}],
    })
    heir = out["heirs"][0]
    assert heir["note"] == ""
    assert heir["is_applicant"] is False
    assert set(heir.keys()) == {"name", "address", "relationship", "birth_date", "note", "is_applicant"}


def test_post_process_keeps_llm_decedent_judgment():
    """LLM が name を返した場合、death_date が空でもそのまま尊重する（旧様式は死亡日記載が乏しいため）。"""
    out = _post_process({
        "decedent": {
            "name": "山田 太郎",
            "last_domicile": "千葉県",
            "last_address": "",
            "birth_date": "昭和20年1月1日",
            "death_date": "",
        },
        "heirs": [{"name": "山田 花子", "address": "", "relationship": "妻", "birth_date": ""}],
    })
    assert "太郎" in out["decedent"]["name"]
    assert out["decedent"]["death_date"] == ""
    assert out["decedent"]["last_domicile"] == "千葉県"
    assert len(out["heirs"]) == 1


def test_post_process_skips_nameless_heirs():
    out = _post_process({
        "decedent": {
            "name": "山田 太郎", "last_domicile": "", "last_address": "",
            "birth_date": "", "death_date": "令和5年1月1日",
        },
        "heirs": [
            {"name": "", "address": "", "relationship": "", "birth_date": ""},
            {"name": "山田 花子", "address": "", "relationship": "妻", "birth_date": ""},
        ],
    })
    assert len(out["heirs"]) == 1
    assert "花子" in out["heirs"][0]["name"]


def test_post_process_returns_empty_for_empty_payload():
    """空応答は _post_process では弾かない。app.py の no_data 判定に委ねる。"""
    out = _post_process({"decedent": {}, "heirs": []})
    assert out["decedent"]["name"] == ""
    assert out["heirs"] == []


def test_post_process_rejects_non_dict_decedent():
    with pytest.raises(LLMParseError):
        _post_process({"decedent": "山田 太郎", "heirs": []})


def test_post_process_rejects_non_list_heirs():
    with pytest.raises(LLMParseError):
        _post_process({"decedent": {"name": "x", "death_date": "令和5年1月1日"}, "heirs": "x"})


# ---------------------------------------------------------------------------
# _response_schema
# ---------------------------------------------------------------------------

def test_response_schema_required_keys():
    schema = _response_schema()
    assert schema["type"] == "object"
    assert set(schema["required"]) == {"decedent", "heirs"}
    decedent_props = schema["properties"]["decedent"]["properties"]
    assert set(decedent_props.keys()) == {
        "name", "last_domicile", "last_address", "birth_date", "death_date",
    }
    heir_props = schema["properties"]["heirs"]["items"]["properties"]
    assert set(heir_props.keys()) == {"name", "address", "relationship", "birth_date"}


# ---------------------------------------------------------------------------
# parse_old_format_with_llm with a fake client
# ---------------------------------------------------------------------------

class _FakeClient:
    def __init__(self, response_text: str = "", *, raises: Exception | None = None):
        self.response_text = response_text
        self.raises = raises
        self.calls: list[dict] = []

    def generate(self, *, pdf_bytes, prompt, response_schema, model, timeout) -> str:
        self.calls.append({
            "pdf_size": len(pdf_bytes), "model": model, "timeout": timeout,
        })
        if self.raises:
            raise self.raises
        return self.response_text


def _stub_page_count(monkeypatch, n: int = 1):
    """Bypass pdfplumber.open by patching the helper."""
    monkeypatch.setattr(koseki_llm_parser, "_enforce_page_limit", lambda _b: None)


def test_parse_uses_injected_client(monkeypatch):
    _stub_page_count(monkeypatch)
    client = _FakeClient(json.dumps({
        "decedent": {
            "name": "山田 太郎", "last_domicile": "千葉県", "last_address": "",
            "birth_date": "昭和20年1月1日", "death_date": "令和5年1月1日",
        },
        "heirs": [{"name": "山田 花子", "address": "", "relationship": "妻", "birth_date": ""}],
    }))
    out = parse_old_format_with_llm(b"%PDF-1.4 fake", client=client)
    assert client.calls[0]["model"] == "gemini-3-flash-preview"
    assert "太郎" in out["decedent"]["name"]
    assert out["heirs"][0]["relationship"] == "妻"


def test_parse_rejects_invalid_json(monkeypatch):
    _stub_page_count(monkeypatch)
    client = _FakeClient("not a json")
    with pytest.raises(LLMParseError):
        parse_old_format_with_llm(b"%PDF-1.4 fake", client=client)


def test_parse_rejects_non_object_json(monkeypatch):
    _stub_page_count(monkeypatch)
    client = _FakeClient(json.dumps([1, 2, 3]))
    with pytest.raises(LLMParseError):
        parse_old_format_with_llm(b"%PDF-1.4 fake", client=client)


def test_parse_rejects_oversize():
    big = b"x" * (21 * 1024 * 1024)
    with pytest.raises(LLMUnavailableError):
        parse_old_format_with_llm(big, client=_FakeClient())


def test_parse_rejects_empty_bytes():
    with pytest.raises(LLMUnavailableError):
        parse_old_format_with_llm(b"", client=_FakeClient())


def test_parse_uses_factory_when_no_client(monkeypatch):
    _stub_page_count(monkeypatch)
    client = _FakeClient(json.dumps({
        "decedent": {
            "name": "山田 太郎", "last_domicile": "", "last_address": "",
            "birth_date": "", "death_date": "令和5年1月1日",
        },
        "heirs": [],
    }))
    monkeypatch.setattr(koseki_llm_parser, "_client_factory", lambda api_key=None: client)
    out = parse_old_format_with_llm(b"%PDF-1.4 fake")
    assert out["decedent"]["name"] == "山田　太郎"
    assert client.calls, "factory client should have been called"
