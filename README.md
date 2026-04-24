# sozoku-info

ReportLab で法定相続情報一覧図の PDF を生成するデモアプリです。

`docs/sozoku-info.docx` のような情報整理シートをアップロードし、抽出された被相続人・相続人情報を確認してから、線でつながった一覧図 PDF を生成します。

## Setup

### 1. Python 依存

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 外部バイナリ（戸籍PDF読み込みのOCRに必要）

OCR機能を使う場合は Tesseract と Poppler をインストールしてください。

**macOS (Homebrew)**

```bash
brew install tesseract tesseract-lang poppler
```

**Windows**

- Tesseract: [UB Mannheim ビルド](https://github.com/UB-Mannheim/tesseract/wiki) をインストール。Japanese 学習データにチェックを入れる。
- Poppler: [poppler-windows](https://github.com/oschwartz10612/poppler-windows/releases) の `bin/` を PATH に追加。
- バイナリが自動検出されない場合は環境変数 `TESSERACT_CMD` にパスを設定。

OCR なしでテキスト層ありのPDFのみを使う場合、外部バイナリは不要です。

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
