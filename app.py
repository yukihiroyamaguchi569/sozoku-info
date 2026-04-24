#!/usr/bin/env python3
"""Flask app for generating inheritance-information PDFs with ReportLab."""

from __future__ import annotations

import io
import json
import os
import secrets
from datetime import date

from flask import Flask, jsonify, render_template, request, send_file

from pdf_generator import generate_pdf
from sozoku_parser import parse_info_docx
from koseki_pdf_parser import parse_koseki_pdf


app = Flask(__name__)
app.secret_key = secrets.token_hex(32)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.post("/parse")
def parse():
    uploaded = request.files.get("file")
    if not uploaded:
        return jsonify({"error": "docxファイルを選択してください。"}), 400
    if not uploaded.filename.lower().endswith(".docx"):
        return jsonify({"error": ".docxファイルのみ対応しています。"}), 400

    try:
        data = parse_info_docx(io.BytesIO(uploaded.read()))
        data["creator"] = {
            "date": _today_japanese_era(),
            "name": "",
            "address": "",
        }
        return jsonify(data)
    except Exception:
        app.logger.exception("docx parse failed: %s", uploaded.filename)
        return jsonify({"error": "docxの読み取りに失敗しました。"}), 400


@app.post("/parse-pdf")
def parse_pdf():
    uploaded = request.files.get("file")
    if not uploaded:
        return jsonify({"error": "PDFファイルを選択してください。"}), 400
    if not uploaded.filename.lower().endswith(".pdf"):
        return jsonify({"error": ".pdfファイルのみ対応しています。"}), 400

    enable_ocr = request.form.get("enable_ocr", "1") != "0"
    try:
        raw = uploaded.read()
        result = parse_koseki_pdf(
            io.BytesIO(raw),
            enable_ocr=enable_ocr,
            filename=uploaded.filename,
        )
    except ImportError:
        app.logger.warning("OCR dependency missing for %s", uploaded.filename)
        return jsonify({
            "error": "OCR用ライブラリ(pdf2image / pytesseract)が未インストールです。READMEを参照してください。"
        }), 500
    except TimeoutError:
        app.logger.warning("OCR timeout or page-limit exceeded on %s", uploaded.filename)
        return jsonify({
            "error": "OCR処理がタイムアウトしました。ページ数を減らすか、テキスト埋め込みPDFをご利用ください。"
        }), 504
    except Exception:
        app.logger.exception("PDF parse failed: %s", uploaded.filename)
        return jsonify({"error": "PDFの読み取りに失敗しました。"}), 400

    if result.document_type == "old_format":
        return jsonify({
            "error": result.warnings[0] if result.warnings else "旧様式は未対応です。",
            "document_type": result.document_type,
            "warnings": result.warnings,
            "source": result.source,
        }), 415

    if result.document_type == "unknown":
        return jsonify({
            "error": result.warnings[0] if result.warnings else "書類種別を判定できませんでした。",
            "document_type": result.document_type,
            "warnings": result.warnings,
            "source": result.source,
        }), 422

    no_data = not any(
        v for v in result.partial.get("decedent", {}).values() if isinstance(v, str) and v
    ) and not result.partial.get("heirs")
    if no_data:
        return jsonify({
            "error": "情報を抽出できませんでした。",
            "document_type": result.document_type,
            "warnings": result.warnings,
            "source": result.source,
        }), 422

    return jsonify({
        "document_type": result.document_type,
        "partial": result.partial,
        "warnings": result.warnings,
        "source": result.source,
    })


@app.post("/generate")
def generate():
    try:
        payload = json.loads(request.form.get("payload", "{}"))
        pdf_bytes = generate_pdf(payload)
        decedent_name = payload.get("decedent", {}).get("name") or "被相続人"
        filename = f"法定相続情報一覧図_{decedent_name}.pdf"
        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=filename,
        )
    except ValueError as exc:
        # ValueError messages from generate_pdf are curated for end users
        return jsonify({"error": str(exc)}), 400
    except Exception:
        app.logger.exception("PDF generation failed")
        return jsonify({"error": "PDF生成中にエラーが発生しました。"}), 500


def _today_japanese_era() -> str:
    today = date.today()
    if today >= date(2019, 5, 1):
        year = today.year - 2018
        era_year = "元" if year == 1 else str(year)
        return f"令和{era_year}年{today.month}月{today.day}日"
    if today >= date(1989, 1, 8):
        year = today.year - 1988
        era_year = "元" if year == 1 else str(year)
        return f"平成{era_year}年{today.month}月{today.day}日"
    return f"{today.year}年{today.month}月{today.day}日"


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8081"))
    app.run(host="0.0.0.0", port=port, debug=True)
