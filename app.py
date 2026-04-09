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
    except Exception as exc:
        return jsonify({"error": f"docxの読み取りに失敗しました: {exc}"}), 400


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
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"PDF生成中にエラーが発生しました: {exc}"}), 500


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
