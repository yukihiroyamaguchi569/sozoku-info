"""Generate a legal-inheritance information PDF with ReportLab."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas


SPOUSE_RELATIONSHIPS = {"妻", "夫", "配偶者"}
MINCHO = "HeiseiMin-W3"
GOTHIC = "HeiseiKakuGo-W5"


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def left(self) -> float:
        return self.x

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def top(self) -> float:
        return self.y

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def mid_x(self) -> float:
        return self.x + self.w / 2

    @property
    def mid_y(self) -> float:
        return self.y + self.h / 2


def _register_fonts() -> None:
    for font_name in (MINCHO, GOTHIC):
        try:
            pdfmetrics.getFont(font_name)
        except KeyError:
            pdfmetrics.registerFont(UnicodeCIDFont(font_name))


def _pt(value_mm: float) -> float:
    return value_mm * mm


def _y(page_height: float, top_mm: float) -> float:
    return page_height - _pt(top_mm)


def _split_line(text: str, max_chars: int) -> list[str]:
    text = (text or "").strip()
    if not text:
        return [""]
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


def _draw_text(
    c: canvas.Canvas,
    page_height: float,
    x_mm: float,
    y_mm: float,
    text: str,
    size: float = 9,
    font: str = MINCHO,
) -> None:
    c.setFont(font, size)
    c.drawString(_pt(x_mm), _y(page_height, y_mm), text or "")


def _draw_wrapped(
    c: canvas.Canvas,
    page_height: float,
    x_mm: float,
    y_mm: float,
    text: str,
    max_chars: int,
    size: float = 8.5,
    leading_mm: float = 4.2,
    font: str = MINCHO,
    max_lines: int = 2,
) -> float:
    lines = _split_line(text, max_chars)[:max_lines]
    c.setFont(font, size)
    for idx, line in enumerate(lines):
        c.drawString(_pt(x_mm), _y(page_height, y_mm + leading_mm * idx), line)
    return y_mm + leading_mm * len(lines)


def _line(c: canvas.Canvas, page_height: float, x1: float, y1: float, x2: float, y2: float, width: float = 1.0) -> None:
    c.setStrokeColor(colors.black)
    c.setLineWidth(width)
    c.line(_pt(x1), _y(page_height, y1), _pt(x2), _y(page_height, y2))


def _format_name(name: str) -> str:
    chars = [ch for ch in (name or "") if ch not in {" ", "\u3000"}]
    if len(chars) <= 8:
        return "\u3000".join(chars)
    return name or ""


def _draw_person(
    c: canvas.Canvas,
    page_height: float,
    box: Box,
    *,
    address: str = "",
    birth_date: str = "",
    death_date: str = "",
    relationship: str = "",
    name: str = "",
    last_domicile: str = "",
    applicant: bool = False,
    decedent: bool = False,
) -> None:
    y = box.y
    if decedent:
        _draw_text(c, page_height, box.x, y, "最後の住所", 8.5)
        y = _draw_wrapped(c, page_height, box.x, y + 4.2, address, 23, max_lines=2)
        _draw_text(c, page_height, box.x, y + 0.8, "最後の本籍", 8.5)
        y = _draw_wrapped(c, page_height, box.x, y + 5.0, last_domicile, 23, max_lines=2)
        _draw_text(c, page_height, box.x, y + 1.0, f"出生　{birth_date}", 8.7)
        _draw_text(c, page_height, box.x, y + 5.7, f"死亡　{death_date}", 8.7)
        _draw_text(c, page_height, box.x, y + 10.8, "（被相続人）", 9)
        _draw_text(c, page_height, box.x, y + 17.0, _format_name(name), 12, GOTHIC)
        return

    y = _draw_wrapped(c, page_height, box.x, y, f"住所　{address}", 24, max_lines=2)
    _draw_text(c, page_height, box.x, y + 0.5, f"出生　{birth_date}", 8.7)
    _draw_text(c, page_height, box.x, y + 5.4, f"（{relationship}）", 9)
    suffix = "（申出人）" if applicant else ""
    _draw_text(c, page_height, box.x, y + 11.8, f"{_format_name(name)}{suffix}", 11, GOTHIC)


def _children_y_positions(count: int, couple_mid_y: float | None = None) -> list[float]:
    if count <= 1:
        if couple_mid_y is None:
            return [101]
        return [couple_mid_y - 15.5]
    if count == 2:
        return [82, 128]
    if count == 3:
        return [70, 113, 156]
    return [58, 98, 138, 178, 218, 246][:count]


def _draw_relationship_lines(
    c: canvas.Canvas,
    page_height: float,
    decedent_box: Box,
    spouse_box: Box | None,
    child_boxes: Iterable[Box],
) -> None:
    child_boxes = list(child_boxes)
    if not child_boxes:
        return

    couple_x = 45.0
    branch_x = 105.0
    child_line_end_x = child_boxes[0].left - 2.5

    if spouse_box:
        top = decedent_box.bottom + 1.5
        bottom = spouse_box.top - 4.0
        _line(c, page_height, couple_x - 1.2, top, couple_x - 1.2, bottom, 1.4)
        _line(c, page_height, couple_x + 1.2, top, couple_x + 1.2, bottom, 1.4)
        couple_mid_y = (top + bottom) / 2
    else:
        _line(c, page_height, decedent_box.mid_x, decedent_box.bottom - 1, decedent_box.mid_x, decedent_box.bottom + 10, 1.2)
        couple_mid_y = decedent_box.bottom + 10
        couple_x = decedent_box.mid_x

    if len(child_boxes) == 1:
        _line(c, page_height, couple_x + 1.2, couple_mid_y, child_line_end_x, couple_mid_y, 1.0)
        return

    trunk_top = min(box.mid_y for box in child_boxes)
    trunk_bottom = max(box.mid_y for box in child_boxes)
    trunk_join_y = min(max(couple_mid_y, trunk_top), trunk_bottom)

    _line(c, page_height, couple_x + 1.2, trunk_join_y, branch_x, trunk_join_y, 1.0)
    _line(c, page_height, branch_x, trunk_top, branch_x, trunk_bottom, 1.0)
    for box in child_boxes:
        _line(c, page_height, branch_x, box.mid_y, child_line_end_x, box.mid_y, 1.0)


def _draw_creator(c: canvas.Canvas, page_width: float, page_height: float, creator: dict) -> None:
    x, y, w, h = 75, 242, 112, 28
    c.setLineWidth(0.8)
    c.rect(_pt(x), _y(page_height, y + h), _pt(w), _pt(h), stroke=1, fill=0)
    _draw_text(c, page_height, x + 3, y + 7, f"作成日：　{creator.get('date', '')}", 8.8)
    _draw_text(c, page_height, x + 3, y + 14, f"作成者：　住所　{creator.get('address', '')}", 8.0)
    _draw_text(c, page_height, x + 3, y + 21, f"　　　　　氏名　{creator.get('name', '')}", 8.8)


def generate_pdf(data: dict) -> bytes:
    _register_fonts()

    decedent = data.get("decedent", {})
    heirs = data.get("heirs", [])
    creator = data.get("creator", {})
    spouse = next((h for h in heirs if h.get("relationship") in SPOUSE_RELATIONSHIPS), None)
    children = [h for h in heirs if h.get("relationship") not in SPOUSE_RELATIONSHIPS]

    if not decedent.get("name"):
        raise ValueError("被相続人の氏名がありません。")
    if not children:
        raise ValueError("子にあたる相続人が見つかりません。")
    if len(children) > 6:
        raise ValueError("初期版では子は6人まで対応しています。")

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    page_width, page_height = A4

    _draw_text(c, page_height, 33, 25, f"被相続人　{decedent.get('name', '')}", 12, GOTHIC)
    _draw_text(c, page_height, 136, 25, "法定相続情報", 12, GOTHIC)

    decedent_box = Box(18, 48, 74, 44)
    spouse_box = Box(18, 127, 74, 33) if spouse else None
    if spouse_box:
        child_anchor_y = ((decedent_box.bottom + 1.5) + (spouse_box.top - 4.0)) / 2
    else:
        child_anchor_y = decedent_box.bottom + 10
    child_boxes = [Box(118, y, 72, 31) for y in _children_y_positions(len(children), child_anchor_y)]

    _draw_person(
        c,
        page_height,
        decedent_box,
        address=decedent.get("last_address", ""),
        last_domicile=decedent.get("last_domicile", ""),
        birth_date=decedent.get("birth_date", ""),
        death_date=decedent.get("death_date", ""),
        relationship="被相続人",
        name=decedent.get("name", ""),
        decedent=True,
    )

    if spouse and spouse_box:
        _draw_person(
            c,
            page_height,
            spouse_box,
            address=spouse.get("address", ""),
            birth_date=spouse.get("birth_date", ""),
            relationship=spouse.get("relationship", "配偶者"),
            name=spouse.get("name", ""),
            applicant=bool(spouse.get("is_applicant")),
        )

    for child, box in zip(children, child_boxes):
        _draw_person(
            c,
            page_height,
            box,
            address=child.get("address", ""),
            birth_date=child.get("birth_date", ""),
            relationship=child.get("relationship", "子"),
            name=child.get("name", ""),
            applicant=bool(child.get("is_applicant")),
        )

    _draw_relationship_lines(c, page_height, decedent_box, spouse_box, child_boxes)
    _draw_text(c, page_height, 118, max(box.bottom for box in child_boxes) + 12, "以下余白", 9)
    _draw_creator(c, page_width, page_height, creator)

    c.showPage()
    c.save()
    return buf.getvalue()
