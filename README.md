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

### 3. 旧様式戸籍（改製原戸籍など）の LLM 解析（任意）

新様式（全部事項証明・除籍全部事項証明・戸籍の附票）は正規表現ベースのパーサで解析しますが、コンピュータ化前のタイプ印字・縦書きで作成された旧様式は Google Gemini Vision API へのフォールバックで対応できます。**戸籍は強い個人情報のため、UI 上の同意チェックボックスを ON にした PDF のみが Google に送信されます**。新様式は LLM を経由しません。

API キーは [Google AI Studio](https://aistudio.google.com/app/apikey) で発行し、画面の「APIキー設定」ボタンから登録してください。値はお使いのブラウザの localStorage にのみ保存され、サーバーには保管されません（PDF 送信時に同梱されてサーバーに渡されます）。

既定モデルは `gemini-3-flash-preview`。精度を優先したい場合は `gemini-2.5-pro` に切り替え可能ですが、`pro` は **課金プランが有効な API キー**でのみ動作します（無料枠では 429 エラー）。

サーバー側のグローバル設定として環境変数で渡したい場合は次の通り（任意。ブラウザ側の値が優先されます）。

```bash
export GEMINI_API_KEY="<your key>"
# 任意：モデル切替（既定は gemini-3-flash-preview）
export GEMINI_MODEL="gemini-2.5-pro"
```

Gunicorn を使う場合、Gemini 応答が 10〜30 秒程度かかるためワーカータイムアウトを延ばしてください。

```bash
gunicorn --timeout 90 app:app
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
