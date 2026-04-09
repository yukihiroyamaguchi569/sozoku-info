"""Parse a docx information sheet into structured inheritance data."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import BinaryIO

from docx import Document


SPOUSE_RELATIONSHIPS = {"妻", "夫", "配偶者"}


@dataclass
class Decedent:
    name: str = ""
    last_domicile: str = ""
    last_address: str = ""
    birth_date: str = ""
    death_date: str = ""


@dataclass
class Heir:
    name: str = ""
    address: str = ""
    relationship: str = ""
    birth_date: str = ""
    note: str = ""
    is_applicant: bool = False


def _value(text: str) -> str:
    if ":" in text:
        return text.split(":", 1)[1].strip()
    if "：" in text:
        return text.split("：", 1)[1].strip()
    return text.strip()


def _is_heir_heading(text: str) -> bool:
    return text.startswith("相続人") and any(ch.isdigit() for ch in text)


def parse_info_docx(file_or_path: str | BinaryIO) -> dict:
    """Return decedent/heirs data from the supported information-sheet docx."""
    doc = Document(file_or_path)
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    decedent = Decedent()
    heirs: list[Heir] = []
    current_heir: Heir | None = None
    section: str | None = None

    for text in paragraphs:
        if "被相続人情報" in text:
            section = "decedent"
            continue
        if "相続人情報" in text:
            section = "heirs"
            continue
        if text.startswith("3.") or "相関図" in text:
            section = None
            if current_heir and current_heir.name:
                heirs.append(current_heir)
                current_heir = None
            continue
        if text.startswith("4.") or "確認事項" in text or "アラート" in text:
            section = None
            continue

        if section == "decedent":
            if text.startswith("氏名"):
                decedent.name = _value(text)
            elif text.startswith("最後の本籍"):
                decedent.last_domicile = _value(text)
            elif text.startswith("最後の住所"):
                decedent.last_address = _value(text)
            elif text.startswith("生年月日"):
                decedent.birth_date = _value(text)
            elif text.startswith("死亡年月日"):
                decedent.death_date = _value(text)

        elif section == "heirs":
            if _is_heir_heading(text):
                if current_heir and current_heir.name:
                    heirs.append(current_heir)
                current_heir = Heir()
                continue
            if text.startswith("※") or current_heir is None:
                continue

            if text.startswith("氏名"):
                current_heir.name = _value(text)
            elif "住所" in text:
                current_heir.address = _value(text)
            elif "続柄" in text:
                current_heir.relationship = _value(text)
            elif text.startswith("生年月日"):
                current_heir.birth_date = _value(text)
            elif text.startswith("特記事項"):
                current_heir.note = _value(text)

    if current_heir and current_heir.name:
        heirs.append(current_heir)

    for heir in heirs:
        heir.is_applicant = False
    first_child = next(
        (i for i, heir in enumerate(heirs) if heir.relationship not in SPOUSE_RELATIONSHIPS),
        0,
    )
    if heirs:
        heirs[first_child].is_applicant = True

    return {
        "decedent": asdict(decedent),
        "heirs": [asdict(heir) for heir in heirs],
    }
