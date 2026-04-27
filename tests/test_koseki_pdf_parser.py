"""Unit tests for koseki_pdf_parser."""

from pathlib import Path

import pytest

from koseki_pdf_parser import (
    parse_koseki_pdf,
    _detect_document_type,
    _tag,
    _repair_split_tags,
    _relationship_from_block,
)
from text_normalize import kanji_digits_to_arabic, normalize_date_ja, normalize_name

TEST_DIR = Path(__file__).parent.parent / "docs" / "test-cases"


# ---------------------------------------------------------------------------
# text_normalize
# ---------------------------------------------------------------------------

def test_kanji_digits_basic():
    assert kanji_digits_to_arabic("三") == "3"
    assert kanji_digits_to_arabic("十") == "10"
    assert kanji_digits_to_arabic("十五") == "15"
    assert kanji_digits_to_arabic("二十三") == "23"
    assert kanji_digits_to_arabic("三十") == "30"


def test_normalize_date_arabic():
    assert normalize_date_ja("昭和45年4月1日") == "昭和45年4月1日"


def test_normalize_date_kanji():
    result = normalize_date_ja("令和四年三月十日")
    assert result == "令和4年3月10日"


def test_normalize_name_spaces():
    assert normalize_name("山田 太郎") == "山田　太郎"
    assert normalize_name("　山田　太郎　") == "山田　太郎"


# ---------------------------------------------------------------------------
# _repair_split_tags
# ---------------------------------------------------------------------------

def test_repair_split_tags():
    broken = "【配偶者区\n分】妻"
    fixed = _repair_split_tags(broken)
    assert "【配偶者区分】妻" in fixed


# ---------------------------------------------------------------------------
# _tag
# ---------------------------------------------------------------------------

def test_tag_basic():
    block = "【生年月日】昭和45年4月1日\n【父】山田一郎"
    assert _tag(block, "生年月日") == "昭和45年4月1日"


def test_tag_same_line_multiple():
    block = "【父】山田 一郎 【母】山田 花子 【続柄】長男"
    assert _tag(block, "続柄") == "長男"


def test_tag_does_not_bleed_to_next_section():
    block = "【続柄】長女\n出生 【出生日】昭和45年4月1日"
    result = _tag(block, "続柄")
    assert result == "長女"
    assert "出生" not in result


def test_tag_plain_format():
    header = "本籍 神奈川県横浜市西区みなとみらい一丁目1番地\n"
    assert _tag(header, "本籍") == "神奈川県横浜市西区みなとみらい一丁目1番地"


# ---------------------------------------------------------------------------
# _detect_document_type
# ---------------------------------------------------------------------------

def test_detect_removed_cert():
    assert _detect_document_type("除籍全部事項証明\n戸籍に記録されている者") == "removed_cert"


def test_detect_full_cert():
    assert _detect_document_type("全部事項証明\n戸籍に記録されている者") == "full_cert"


def test_detect_attached_ledger():
    assert _detect_document_type("附票の写し（全部証明）\n附票に記録されている者") == "attached_ledger"


def test_detect_old_format():
    assert _detect_document_type("改製原戸籍謄本\n本籍 千葉県") == "old_format"


# ---------------------------------------------------------------------------
# _relationship_from_block
# ---------------------------------------------------------------------------

def test_relationship_from_block_spouse_marker():
    block = "【配偶者区分】妻\n【続柄】長女"
    assert _relationship_from_block(block) == "妻"


def test_relationship_from_block_death_heuristic():
    block = "【生年月日】昭和48年7月7日\n配偶者の死亡 【配偶者の死亡日】令和5年10月15日"
    assert _relationship_from_block(block) == "配偶者"


def test_relationship_from_block_fallback_zokugara():
    block = "【続柄】長女\n出生 【出生日】平成16年3月3日"
    assert _relationship_from_block(block) == "長女"


# ---------------------------------------------------------------------------
# End-to-end with actual PDFs
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("filename,expected_type", [
    ("test1.pdf", "old_format"),
    ("test2.pdf", "old_format"),
    ("test3.pdf", "removed_cert"),
    ("test4.pdf", "full_cert"),
    ("test5.pdf", "attached_ledger"),
])
def test_document_type_detection(filename, expected_type):
    path = TEST_DIR / filename
    if not path.exists():
        pytest.skip(f"{filename} not found")
    result = parse_koseki_pdf(path, enable_ocr=False, filename=filename)
    assert result.document_type == expected_type


def test_full_cert_extracts_decedent():
    path = TEST_DIR / "test4.pdf"
    if not path.exists():
        pytest.skip("test4.pdf not found")
    result = parse_koseki_pdf(path, enable_ocr=False)
    d = result.partial["decedent"]
    assert "山田" in d["name"]
    assert "太郎" in d["name"]
    assert "昭和" in d["birth_date"]
    assert "令和" in d["death_date"]
    assert "横浜" in d["last_domicile"]


def test_full_cert_extracts_heirs():
    path = TEST_DIR / "test4.pdf"
    if not path.exists():
        pytest.skip("test4.pdf not found")
    result = parse_koseki_pdf(path, enable_ocr=False)
    heirs = result.partial["heirs"]
    names = [h["name"] for h in heirs]
    assert any("桜" in n for n in names), "配偶者(桜)が相続人に含まれていない"
    assert any("梅" in n for n in names), "子(梅)が相続人に含まれていない"


def test_full_cert_spouse_relationship():
    path = TEST_DIR / "test4.pdf"
    if not path.exists():
        pytest.skip("test4.pdf not found")
    result = parse_koseki_pdf(path, enable_ocr=False)
    spouse = next((h for h in result.partial["heirs"] if "桜" in h["name"]), None)
    assert spouse is not None
    assert spouse["relationship"] in ("妻", "夫", "配偶者")


def test_attached_ledger_fills_address():
    path = TEST_DIR / "test5.pdf"
    if not path.exists():
        pytest.skip("test5.pdf not found")
    result = parse_koseki_pdf(path, enable_ocr=False)
    assert "横浜" in result.partial["decedent"]["last_address"]
    for heir in result.partial["heirs"]:
        assert heir["address"], f"{heir['name']} の住所が空"


def test_extract_removed_cert_uses_header_when_no_death_date():
    """転籍除籍 (太郎ブロックに死亡日なし) でもヘッダ氏名を被相続人に昇格させる。"""
    from koseki_pdf_parser import _extract_removed_cert

    text = (
        "除籍全部事項証明\n"
        "本籍 千葉県千葉市中央区中央一丁目2番地\n"
        "氏名 山田 太郎\n"
        "転籍 【転籍日】平成20年4月1日\n"
        "戸籍に記録されている者\n"
        "除籍 名 太郎\n"
        "【生年月日】昭和45年4月1日\n"
        "【続柄】長男 【配偶者区分】夫\n"
        "戸籍に記録されている者\n"
        "除籍 名 桜\n"
        "【生年月日】昭和48年7月7日\n"
        "【続柄】長女 【配偶者区分】妻\n"
    )
    result = _extract_removed_cert(text)
    assert "山田" in result["decedent"]["name"]
    assert "太郎" in result["decedent"]["name"]
    assert result["decedent"]["birth_date"] == "昭和45年4月1日"
    assert result["decedent"]["death_date"] == ""
    heir_names = [h["name"] for h in result["heirs"]]
    assert not any("太郎" in n for n in heir_names)
    assert any("桜" in n for n in heir_names)


def test_extract_removed_cert_keeps_existing_decedent_when_death_date_present():
    """死亡による除籍 (太郎ブロックに死亡日あり) では従来の death_date ロジックを維持する。"""
    from koseki_pdf_parser import _extract_removed_cert

    text = (
        "除籍全部事項証明\n"
        "本籍 神奈川県横浜市西区みなとみらい一丁目1番地\n"
        "氏名 山田 太郎\n"
        "戸籍に記録されている者\n"
        "除籍 名 太郎\n"
        "【生年月日】昭和45年4月1日\n"
        "【続柄】長男\n"
        "死亡 【死亡日】令和5年10月15日\n"
        "戸籍に記録されている者\n"
        "名 桜\n"
        "【生年月日】昭和48年7月7日\n"
        "【続柄】妻\n"
    )
    result = _extract_removed_cert(text)
    assert "太郎" in result["decedent"]["name"]
    assert result["decedent"]["death_date"] == "令和5年10月15日"
    assert any("桜" in h["name"] for h in result["heirs"])


def test_decedent_requires_both_name_and_death_date():
    """Regression: 死亡日だけ取れて氏名抽出が失敗した場合、decedentを空のまま確定させない。"""
    from koseki_pdf_parser import _extract_koseki_common

    # Block with 死亡日 but no parseable 名 (no "名 xxx" and no 【氏名】/【名】 tag)
    text = (
        "全部事項証明\n"
        "本籍 千葉県千葉市中央区中央一丁目2番地\n"
        "氏名 山田 太郎\n"
        "戸籍に記録されている者\n"
        "除籍\n"
        "【生年月日】昭和45年4月1日\n"
        "【続柄】長男\n"
        "死亡 【死亡日】令和5年10月15日\n"
        "戸籍に記録されている者\n"
        "名 桜\n"
        "【生年月日】昭和48年7月7日\n"
        "【続柄】妻\n"
    )
    result = _extract_koseki_common(text)
    # decedentが空のまま確定せず、桜が誤ってheirに入っていない(=桜がheirに正しく入る)
    assert result["decedent"]["name"] == ""
    assert result["decedent"]["death_date"] == ""
    # 桜はheirに入る（decedent_foundの誤った副作用で吸収されない）
    names = [h["name"] for h in result["heirs"]]
    assert any("桜" in n for n in names)


def test_old_format_rejected():
    for name in ("test1.pdf", "test2.pdf"):
        path = TEST_DIR / name
        if not path.exists():
            pytest.skip(f"{name} not found")
        result = parse_koseki_pdf(path, enable_ocr=False)
        assert result.document_type == "old_format"
        assert result.warnings
        assert not result.partial["heirs"]
