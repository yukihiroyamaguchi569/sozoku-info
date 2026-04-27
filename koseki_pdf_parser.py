"""Parse Japanese koseki (family register) PDFs into structured inheritance data."""

from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass

import pdfplumber

from text_normalize import normalize_name, normalize_date_ja, normalize_address

_TEXT_LAYER_THRESHOLD = 50  # min meaningful (non-space) chars to skip OCR
_OCR_PAGE_LIMIT = 20        # reject PDFs with more pages when OCR is needed
_OCR_TIMEOUT_SEC = 30       # per-page tesseract timeout


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

@dataclass
class KosekiParseResult:
    document_type: str   # full_cert | removed_cert | attached_ledger | old_format | unknown
    partial: dict        # {decedent: {...}, heirs: [...]}
    warnings: list
    source: dict         # {used_ocr, page_count, filename, detected_title}


def parse_koseki_pdf(
    file_or_path,
    *,
    enable_ocr: bool = True,
    ocr_lang: str = "jpn",
    filename: str = "",
) -> KosekiParseResult:
    """Parse a single koseki-related PDF and return a partial inheritance dict."""
    raw = _load_bytes(file_or_path)
    text, used_ocr, page_count = _extract_text(raw, enable_ocr=enable_ocr, ocr_lang=ocr_lang)

    doc_type = _detect_document_type(text)
    detected_title = _detect_title(text)

    empty_partial: dict = {
        "decedent": {"name": "", "last_domicile": "", "last_address": "", "birth_date": "", "death_date": ""},
        "heirs": [],
    }
    source = {"used_ocr": used_ocr, "page_count": page_count, "filename": filename, "detected_title": detected_title}

    unsupported = {
        "old_format": "旧様式（改製原戸籍など）は未対応です。",
        "unknown": "書類種別を判定できませんでした。",
    }
    if doc_type in unsupported:
        return KosekiParseResult(document_type=doc_type, partial=empty_partial, warnings=[unsupported[doc_type]], source=source)

    extractors = {"full_cert": _extract_full_cert, "removed_cert": _extract_removed_cert, "attached_ledger": _extract_attached_ledger}
    partial = extractors[doc_type](text)

    warnings: list[str] = []
    all_vals = (
        [v for v in partial["decedent"].values() if isinstance(v, str) and v]
        + [v for h in partial["heirs"] for v in h.values() if isinstance(v, str) and v]
    )
    if not all_vals:
        warnings.append("情報を抽出できませんでした。書類の内容をご確認ください。")

    return KosekiParseResult(document_type=doc_type, partial=partial, warnings=warnings, source=source)


# ---------------------------------------------------------------------------
# File / text extraction
# ---------------------------------------------------------------------------

def _load_bytes(src) -> bytes:
    if isinstance(src, (str, os.PathLike)):
        with open(src, "rb") as f:
            return f.read()
    data = src.read()
    return data if isinstance(data, bytes) else data.encode()


def _repair_split_tags(text: str) -> str:
    """Repair tag names broken across a line boundary by PDF line-wrapping.

    e.g. 「【配偶者区\\n分】妻」→「【配偶者区分】妻」
    """
    return re.sub(r"(【[^】\n]+)\n([^\n【]{1,10}】)", r"\1\2", text)


def _extract_text(data: bytes, *, enable_ocr: bool, ocr_lang: str) -> tuple[str, bool, int]:
    parts: list[str] = []
    page_count = 0
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page_count = len(pdf.pages)
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    full_text = _repair_split_tags("\n".join(parts))

    if _has_text_layer(full_text):
        return full_text, False, page_count
    if not enable_ocr:
        return full_text, False, page_count

    ocr_text = _repair_split_tags(_ocr_pdf(data, ocr_lang))
    return ocr_text, True, page_count


def _has_text_layer(text: str) -> bool:
    return len(re.sub(r"\s", "", text)) >= _TEXT_LAYER_THRESHOLD


def _ocr_pdf(data: bytes, lang: str) -> str:
    try:
        from pdf2image import convert_from_bytes
        import pytesseract
    except ImportError as exc:
        raise ImportError(
            "OCRに必要なライブラリ(pdf2image / pytesseract)が不足しています。"
            "README を参照してインストールしてください。"
        ) from exc

    images = convert_from_bytes(data, dpi=300)
    if len(images) > _OCR_PAGE_LIMIT:
        raise TimeoutError(
            f"OCR対象ページ数が上限({_OCR_PAGE_LIMIT})を超えています。"
            "テキスト埋め込みPDFをご利用ください。"
        )
    try:
        return "\n".join(
            pytesseract.image_to_string(img, lang=lang, timeout=_OCR_TIMEOUT_SEC)
            for img in images
        )
    except RuntimeError as exc:
        # pytesseract raises RuntimeError when the per-page timeout is exceeded
        raise TimeoutError(f"OCR処理がタイムアウトしました: {exc}") from exc


# ---------------------------------------------------------------------------
# Document type detection
# ---------------------------------------------------------------------------

def _detect_document_type(text: str) -> str:
    if re.search(r"除籍全部事項証明|除籍\s*全部", text):
        return "removed_cert"
    if re.search(r"全部事項証明", text):
        return "full_cert"
    if re.search(r"附票の写し|戸籍の附票|附票\s*(?:全部|一部)", text):
        return "attached_ledger"
    if re.search(r"改製原戸籍|原戸籍謄本", text):
        return "old_format"
    if "戸籍に記録されている者" not in text and "附票に記録されている者" not in text:
        return "old_format"
    return "unknown"


def _detect_title(text: str) -> str:
    for line in text.split("\n")[:15]:
        s = line.strip()
        if s and any(kw in s for kw in ("証明", "謄本", "抄本", "附票", "改製原")):
            return s[:60]
    return text.split("\n")[0].strip()[:60]


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def _tag(block: str, key: str) -> str | None:
    """Extract the value for a 【key】 tag.

    Uses single-line matching (stops at the next newline or opening bracket).
    Falls back to plain "key　value" format for untagged header fields.
    """
    # Tagged: stop at newline or next 【 — avoids bleeding into adjacent section labels
    m = re.search(
        r"[【\[\(]\s*" + re.escape(key) + r"\s*[】\]\)]\s*([^\n【\[（]*)",
        block,
    )
    if m:
        val = m.group(1).strip()
        if val:
            return val

    # Plain: "key　value" or "key: value" (header fields like 本籍, 筆頭者氏名)
    m = re.search(
        r"(?:^|\n)\s*" + re.escape(key) + r"(?:\s|[：:\t　])+([^\n]+)",
        block, re.MULTILINE,
    )
    return m.group(1).strip() if m else None


def _address_tag(block: str) -> str | None:
    """Extract a 【住所】 value, allowing it to span the next line."""
    m = re.search(
        r"[【\[\(]\s*住所\s*[】\]\)]\s*(.*?)(?=\s*[【\[\(]|\Z)",
        block, re.DOTALL,
    )
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip() or None
    return None


def _all_address_tags(block: str) -> list[str]:
    """Return all 【住所】 values in a block (chronological order)."""
    pat = re.compile(
        r"[【\[\(]\s*住所\s*[】\]\)]\s*(.*?)(?=\s*[【\[\(]|\Z)",
        re.DOTALL,
    )
    return [re.sub(r"\s+", " ", m.group(1)).strip() for m in pat.finditer(block) if m.group(1).strip()]


def _split_person_blocks(text: str) -> tuple[str, list[str]]:
    parts = re.split(r"(?:戸籍|附票)に記録されている者", text)
    return parts[0], parts[1:]


def _extract_family_name(header: str) -> str:
    """Extract the family surname from the header.

    "氏名 山田 太郎" → "山田"  (first space-separated token after 氏名)
    """
    m = re.search(r"(?:^|\n)\s*氏名\s+([^\s　\n]+)", header, re.MULTILINE)
    if m:
        return m.group(1).strip()
    m = re.search(r"(?:^|\n)\s*氏\s+([^\n]+)", header, re.MULTILINE)
    if m:
        return m.group(1).strip()
    return ""


def _extract_head_full_name(header: str) -> str:
    m = re.search(r"(?:^|\n)\s*氏名\s+([^\n]+)", header, re.MULTILINE)
    if m:
        return normalize_name(m.group(1).strip())
    return ""


def _given_name_from_block(block: str) -> str:
    """Extract the given name from a person block.

    Handles:
    - 附票 tagged:  【名】太郎
    - Koseki plain: 名 太郎  (possibly preceded by 除籍)
    """
    tagged = _tag(block, "名")
    if tagged:
        return tagged
    # "名 太郎" where 名 is preceded by whitespace (or "除籍 名 太郎")
    m = re.search(r"(?:^|\s)名\s+([^\n【]+)", block)
    if m:
        return m.group(1).strip()
    return ""


def _name_from_block(block: str, family_name: str = "") -> str:
    given = _given_name_from_block(block)
    if not given:
        return ""
    if family_name:
        return normalize_name(f"{family_name}　{given}")
    return normalize_name(given)


def _relationship_from_block(block: str) -> str:
    """Determine the heir's relationship to the decedent.

    Priority:
    1. 配偶者区分 (妻/夫) — explicitly marks marital role
    2. 配偶者の死亡日 present → surviving spouse → "配偶者"
    3. 続柄 — original household role (長女/長男/etc.)
    """
    rel = (_tag(block, "配偶者区分") or "").strip()
    if rel:
        return rel
    if _tag(block, "配偶者の死亡日"):
        return "配偶者"
    return (_tag(block, "続柄") or "").strip()


# ---------------------------------------------------------------------------
# Per-document extractors
# ---------------------------------------------------------------------------

def _empty_decedent() -> dict:
    return {"name": "", "last_domicile": "", "last_address": "", "birth_date": "", "death_date": ""}


def _empty_heir() -> dict:
    return {"name": "", "address": "", "relationship": "", "birth_date": "", "note": "", "is_applicant": False}


def _extract_koseki_common(text: str) -> dict:
    header, blocks = _split_person_blocks(text)
    domicile = normalize_address(_tag(header, "本籍") or "")
    family_name = _extract_family_name(header)

    decedent = _empty_decedent()
    decedent["last_domicile"] = domicile
    heirs: list[dict] = []
    decedent_found = False

    for block in blocks:
        name = _name_from_block(block, family_name)
        birth_date = normalize_date_ja(_tag(block, "生年月日") or "")
        death_date = normalize_date_ja(_tag(block, "死亡日") or "")
        relationship = _relationship_from_block(block)

        # Require both 死亡日 and 名 before committing to a decedent; otherwise
        # a name-extraction failure would silently produce an empty decedent
        # and push everyone else into heirs.
        if death_date and name and not decedent_found:
            decedent["name"] = name
            decedent["birth_date"] = birth_date
            decedent["death_date"] = death_date
            decedent_found = True
        elif name:
            heir = _empty_heir()
            heir["name"] = name
            heir["relationship"] = relationship
            heir["birth_date"] = birth_date
            heirs.append(heir)

    return {"decedent": decedent, "heirs": heirs}


def _extract_full_cert(text: str) -> dict:
    return _extract_koseki_common(text)


def _extract_removed_cert(text: str) -> dict:
    """除籍謄本: 死亡記載が無い (転籍・改製等による除籍) ケースでも、
    ヘッダの 氏名 を被相続人と推定して heir ブロックから昇格させる。
    """
    partial = _extract_koseki_common(text)
    if partial["decedent"].get("name"):
        return partial

    header, _ = _split_person_blocks(text)
    head_name = _extract_head_full_name(header)
    if not head_name:
        return partial

    promoted_idx = None
    for i, h in enumerate(partial["heirs"]):
        if normalize_name(h.get("name", "")) == head_name:
            promoted_idx = i
            break

    if promoted_idx is not None:
        promoted = partial["heirs"].pop(promoted_idx)
        partial["decedent"]["name"] = promoted["name"]
        partial["decedent"]["birth_date"] = promoted.get("birth_date", "")
    else:
        partial["decedent"]["name"] = head_name

    return partial


def _extract_attached_ledger(text: str) -> dict:
    header, blocks = _split_person_blocks(text)
    domicile = normalize_address(_tag(header, "本籍") or "")
    family_name = _extract_family_name(header)
    head_full_name = normalize_name(
        _tag(header, "筆頭者氏名") or _tag(header, "筆頭者") or ""
    ) or _extract_head_full_name(header)

    decedent_name = ""
    decedent_address = ""
    heirs: list[dict] = []

    for block in blocks:
        given = _tag(block, "名") or _given_name_from_block(block)
        name = normalize_name(f"{family_name}　{given}") if given and family_name else normalize_name(given)
        if not name:
            continue

        all_addrs = _all_address_tags(block)
        address = normalize_address(all_addrs[-1]) if all_addrs else ""

        first_line = block.split("\n")[0]
        is_head = "筆頭者" in first_line or (head_full_name and normalize_name(name) == head_full_name)

        if is_head:
            decedent_name = name
            decedent_address = address
        else:
            heir = _empty_heir()
            heir["name"] = name
            heir["address"] = address
            heirs.append(heir)

    return {
        "decedent": {"name": decedent_name, "last_domicile": domicile, "last_address": decedent_address, "birth_date": "", "death_date": ""},
        "heirs": heirs,
    }
