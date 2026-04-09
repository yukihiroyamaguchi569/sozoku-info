# sozoku-info-reportlab

ReportLab で法定相続情報一覧図の PDF を生成するデモアプリです。

`docs/sozoku-info.docx` のような情報整理シートをアップロードし、抽出された被相続人・相続人情報を確認してから、線でつながった一覧図 PDF を生成します。

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python3 app.py
```

Open:

```text
http://127.0.0.1:8081
```

## Scope

初期版では、次の形を主対象にしています。

- 被相続人
- 配偶者 0 または 1 名
- 子 1 名以上
- 申出人表示

PDF 生成には ReportLab を使い、人物ブロックと接続線を A4 座標で描画します。
