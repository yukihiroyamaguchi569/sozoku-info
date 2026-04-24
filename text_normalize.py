"""Text normalization utilities shared by koseki parsers."""

from __future__ import annotations

import re
import unicodedata

_KANJI_DIGIT = {
    "〇": 0, "零": 0,
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
}


def zenkaku_digits_to_hankaku(s: str) -> str:
    """Convert fullwidth digits and letters to halfwidth via NFKC."""
    return unicodedata.normalize("NFKC", s)


def kanji_digits_to_arabic(s: str) -> str:
    """Convert kanji numeral sequences in a string to Arabic digits.

    Handles: 元 (→1), 一〜九, 十, [一〜九]十[一〜九]?.
    Suitable for Japanese era date components (year ≤ ~99, month ≤ 12, day ≤ 31).
    """
    # 元 as a standalone numeral (e.g. 元年) → 1
    s = re.sub(r"元(?=[年月日])", "1", s)

    def _convert(m: re.Match) -> str:
        text = m.group(0)
        val = 0
        i = 0
        # [一〜九]十 or 十 alone
        if i < len(text) and text[i] in _KANJI_DIGIT:
            if i + 1 < len(text) and text[i + 1] == "十":
                val = _KANJI_DIGIT[text[i]] * 10
                i += 2
            else:
                val = _KANJI_DIGIT[text[i]]
                i += 1
        elif i < len(text) and text[i] == "十":
            val = 10
            i += 1
        # 一の位
        if i < len(text) and text[i] in _KANJI_DIGIT:
            val += _KANJI_DIGIT[text[i]]
        return str(val) if val > 0 else "0"

    pattern = re.compile(
        r"[一二三四五六七八九]十[一二三四五六七八九]?"
        r"|十[一二三四五六七八九]?"
        r"|[一二三四五六七八九〇零]"
    )
    return pattern.sub(_convert, s)


def normalize_name(s: str) -> str:
    """Strip and collapse internal whitespace in a Japanese name."""
    s = zenkaku_digits_to_hankaku(s)
    s = s.strip()
    # Collapse multiple spaces/全角 spaces to a single 全角 space
    s = re.sub(r"[\s　]+", "　", s)
    return s.strip("　")


def normalize_date_ja(s: str) -> str:
    """Normalize a Japanese era date string to standard form.

    e.g. 「令和四年三月十日」→「令和4年3月10日」
    """
    s = zenkaku_digits_to_hankaku(s)
    s = kanji_digits_to_arabic(s)
    return s.strip()


def normalize_address(s: str) -> str:
    """Remove line breaks and extra whitespace from an address string."""
    s = zenkaku_digits_to_hankaku(s)
    s = re.sub(r"[\r\n]+", " ", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip()
