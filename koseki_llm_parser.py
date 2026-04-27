"""LLM-based fallback for old-format koseki PDFs (improvised tape print, vertical layout).

Calls Google Gemini Vision API with the PDF attached inline, and returns a partial
inheritance dict shaped exactly like ``koseki_pdf_parser._extract_*`` outputs.

External submission of personal data is gated by ``app.py`` (consent checkbox +
``GEMINI_API_KEY`` env var); this module assumes the caller has already obtained
consent and a valid key.
"""

from __future__ import annotations

import json
import os
from typing import Callable, Protocol

from koseki_pdf_parser import _empty_decedent, _empty_heir
from text_normalize import normalize_address, normalize_date_ja, normalize_name


_DEFAULT_MODEL = "gemini-3-flash-preview"
_REQUEST_TIMEOUT_SEC = 60
_MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB
_MAX_PAGES = 20  # aligned with koseki_pdf_parser._OCR_PAGE_LIMIT


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class LLMUnavailableError(RuntimeError):
    """LLM cannot be invoked (missing key, oversized input, etc.)."""


class LLMTimeoutError(RuntimeError):
    """LLM call exceeded the configured timeout."""


class LLMQuotaError(RuntimeError):
    """LLM provider returned a rate-limit / quota error."""


class LLMParseError(RuntimeError):
    """LLM response could not be parsed as the expected JSON structure."""


class LLMEmptyResponseError(RuntimeError):
    """LLM returned a structurally valid but empty response."""


# ---------------------------------------------------------------------------
# Client protocol + real implementation
# ---------------------------------------------------------------------------

class GeminiClient(Protocol):
    def generate(
        self,
        *,
        pdf_bytes: bytes,
        prompt: str,
        response_schema: dict,
        model: str,
        timeout: int,
    ) -> str: ...


class _RealGeminiClient:
    """Thin adapter over ``google-genai`` so the rest of the module stays SDK-agnostic."""

    def __init__(self, api_key: str | None = None):
        api_key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise LLMUnavailableError("GEMINI_API_KEY is not set")
        try:
            from google import genai  # type: ignore
        except ImportError as exc:
            raise LLMUnavailableError(
                "google-genai SDK is not installed; run `pip install -r requirements.txt`"
            ) from exc
        self._genai = genai
        self._client = genai.Client(api_key=api_key)

    def generate(
        self,
        *,
        pdf_bytes: bytes,
        prompt: str,
        response_schema: dict,
        model: str,
        timeout: int,
    ) -> str:
        from google.genai import types  # type: ignore

        try:
            response = self._client.models.generate_content(
                model=model,
                contents=[
                    types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
                    prompt,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    http_options=types.HttpOptions(timeout=timeout * 1000),
                ),
            )
        except Exception as exc:  # noqa: BLE001 — translated to typed errors below
            _raise_translated(exc)

        text = (getattr(response, "text", "") or "").strip()
        if not text:
            raise LLMEmptyResponseError("Gemini returned an empty response")
        return text


def _raise_translated(exc: Exception):
    """Translate ``google-genai`` runtime errors to our typed exceptions."""
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    if "timeout" in name or "timeout" in msg or "deadline" in msg:
        raise LLMTimeoutError(str(exc)) from exc
    if "quota" in name or "rate" in msg or "quota" in msg or "429" in msg:
        raise LLMQuotaError(str(exc)) from exc
    raise LLMUnavailableError(str(exc)) from exc


def _default_client_factory(api_key: str | None = None) -> GeminiClient:
    return _RealGeminiClient(api_key=api_key)


_client_factory: Callable[..., GeminiClient] = _default_client_factory


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_old_format_with_llm(
    pdf_bytes: bytes,
    *,
    api_key: str | None = None,
    client: GeminiClient | None = None,
    model: str | None = None,
    filename: str = "",
) -> dict:
    """Parse an old-format koseki PDF via Gemini and return a partial inheritance dict.

    Returns ``{"decedent": {...5 fields}, "heirs": [...]}`` with the same shape as
    the regex-based extractors. Raises an ``LLM*Error`` subclass on failure.

    ``api_key`` takes precedence over the ``GEMINI_API_KEY`` env var when no
    explicit ``client`` is provided. Tests should patch ``_client_factory`` to
    inject a fake — the factory receives ``api_key`` so behavior can vary by key.
    """
    if not pdf_bytes:
        raise LLMUnavailableError("空のPDFです。")
    if len(pdf_bytes) > _MAX_PDF_BYTES:
        raise LLMUnavailableError("PDFのサイズが大きすぎます（20MB以下にしてください）。")
    _enforce_page_limit(pdf_bytes)

    model = model or os.environ.get("GEMINI_MODEL", "").strip() or _DEFAULT_MODEL
    client = client or _client_factory(api_key)

    raw = client.generate(
        pdf_bytes=pdf_bytes,
        prompt=_build_prompt(),
        response_schema=_response_schema(),
        model=model,
        timeout=_REQUEST_TIMEOUT_SEC,
    )

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMParseError(f"LLM response is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise LLMParseError("LLM response is not a JSON object")

    return _post_process(payload)


def _enforce_page_limit(pdf_bytes: bytes) -> None:
    """Reject PDFs with more than ``_MAX_PAGES`` pages before sending to the LLM."""
    try:
        import pdfplumber
    except ImportError:
        return  # pdfplumber should always be present; skip if absent in odd environments
    import io as _io

    try:
        with pdfplumber.open(_io.BytesIO(pdf_bytes)) as pdf:
            n = len(pdf.pages)
    except Exception:
        return  # let Gemini surface the real PDF error if pdfplumber can't open it
    if n > _MAX_PAGES:
        raise LLMUnavailableError(
            f"PDFのページ数が上限({_MAX_PAGES})を超えています。分割してアップロードしてください。"
        )


# ---------------------------------------------------------------------------
# Prompt + schema
# ---------------------------------------------------------------------------

def _build_prompt() -> str:
    return (
        "あなたは日本の旧様式（改製原戸籍・原戸籍）戸籍謄本の読解を専門とするアシスタントです。"
        "以下のPDFは、コンピュータ化以前のタイプ印字・縦書きで作成された戸籍です。"
        "旧字体・濁点欠落・かすれに注意して、相続人調査に必要な情報を抽出してください。\n\n"
        "## 重要な前提（旧戸籍の構造）\n"
        "旧様式の改製原戸籍・原戸籍は、戸主（筆頭者）が死亡したことにより家督相続で改製・除籍されたケースが大半です。"
        "戸主以外の事由（戸主の妻や子の単独死亡など）で改製・除籍されたと明確に判別できる根拠（戸主が現役のまま、特定の家族のみに死亡記載がある等）が無い限り、"
        "戸主（戸籍冒頭に「戸主」「筆頭者」として記載される人物）を被相続人として扱ってください。\n\n"
        "## 抽出対象\n"
        "- 本籍（decedent.last_domicile）: 戸籍冒頭の本籍地。読み取れた範囲で必ず埋めてください。\n"
        "- 被相続人（decedent.name / death_date / birth_date / last_address）: 上記前提に従い、原則として戸主の氏名・生年月日を入れてください。"
        "死亡日（除籍日）は記載があれば入れ、なければ空文字のままで構いません。"
        "戸主の身分事項欄や届出地欄、除籍事由欄などに住所表記（『○○県○○市○○番地』のような番地まで）があれば last_address に転記してください。\n"
        "- 相続人（heirs）: 戸籍に記録されている配偶者・子（養子を含む）を、被相続人の存否に関わらず列挙してください。"
        "婚姻・改製などで既に除籍されていても、同籍時点の身分が残っていれば対象です。\n"
        "- 相続人の住所（heirs[].address）: 各人の身分事項欄・届出欄・婚姻による除籍事由欄・転籍先欄など、戸籍内のどこかに住所表記があれば必ず拾ってください。"
        "「○○へ婚姻届出」「○○ニ於テ届出」のように住所と動作が一文になっている場合も、住所部分だけ抽出してください。"
        "戸籍冒頭の本籍をそのまま heirs[].address に入れる必要はありません（本籍と住所が同一であると明記されている場合は除く）。\n"
        "- 各人の続柄（relationship）: 妻・夫・長男・長女・次男・次女・養子 など、原文の表記をそのまま。\n"
        "- 生年月日・死亡日: 原文ママで構いません（例: 昭和四十二年三月十日）。\n\n"
        "## 厳守事項\n"
        "- 不確実な情報は推測せず、空文字 \"\" を返してください。\n"
        "- 戸主以外の人物を被相続人として選ぶのは、本人の死亡記載があり、かつ戸主は除籍されていないことが文書上明らかな場合に限ります。\n"
        "- 住所は番地まで読み取れた範囲で記載し、読み取れない部分を推測で補わないでください。\n"
        "- 出力は与えられたJSONスキーマに厳密に従ってください。"
    )


def _response_schema() -> dict:
    """JSON Schema (subset accepted by Gemini structured output)."""
    string = {"type": "string"}
    return {
        "type": "object",
        "properties": {
            "decedent": {
                "type": "object",
                "properties": {
                    "name": string,
                    "last_domicile": string,
                    "last_address": string,
                    "birth_date": string,
                    "death_date": string,
                },
                "required": ["name", "last_domicile", "last_address", "birth_date", "death_date"],
            },
            "heirs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": string,
                        "address": string,
                        "relationship": string,
                        "birth_date": string,
                    },
                    "required": ["name", "address", "relationship", "birth_date"],
                },
            },
            "notes": string,
        },
        "required": ["decedent", "heirs"],
    }


# ---------------------------------------------------------------------------
# Post-processing
# ---------------------------------------------------------------------------

def _post_process(payload: dict) -> dict:
    """Normalize LLM output and conform to ``_empty_decedent`` / ``_empty_heir`` shape."""
    decedent_in = payload.get("decedent") or {}
    if not isinstance(decedent_in, dict):
        raise LLMParseError("decedent must be an object")

    decedent = _empty_decedent()
    decedent["name"] = normalize_name(_str(decedent_in.get("name")))
    decedent["last_domicile"] = normalize_address(_str(decedent_in.get("last_domicile")))
    decedent["last_address"] = normalize_address(_str(decedent_in.get("last_address")))
    decedent["birth_date"] = normalize_date_ja(_str(decedent_in.get("birth_date")))
    decedent["death_date"] = normalize_date_ja(_str(decedent_in.get("death_date")))

    heirs_in = payload.get("heirs") or []
    if not isinstance(heirs_in, list):
        raise LLMParseError("heirs must be an array")

    heirs: list[dict] = []
    for item in heirs_in:
        if not isinstance(item, dict):
            continue
        name = normalize_name(_str(item.get("name")))
        if not name:
            continue
        heir = _empty_heir()
        heir["name"] = name
        heir["address"] = normalize_address(_str(item.get("address")))
        heir["relationship"] = _str(item.get("relationship")).strip()
        heir["birth_date"] = normalize_date_ja(_str(item.get("birth_date")))
        heirs.append(heir)

    return {"decedent": decedent, "heirs": heirs}


def _str(v) -> str:
    return v if isinstance(v, str) else ""
