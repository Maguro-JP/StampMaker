# StampMaker

名前と形を選ぶだけの、シンプルな印影（はんこ）作成ツールです。
ブラウザで印影をプレビューし、SVG / PNG / JSON として保存できます。

## できること

- 1〜4 文字の文字から印影を作る（2〜3 文字は縦一列、4 文字は右列→左列の 2 列）
- 形を 2 種類から選ぶ：円形 / 角形
- 枠を 2 種類から選ぶ：二重 / 一重
- 印影の色・背景色を自由に選ぶ（色の既定は朱色 `#c73e2c`、背景は透明にもできる）
- プリセット（認印 / 丸印 / 角印）をワンクリックで適用する
- プレビューを見ながら SVG・PNG・JSON を保存する。設定はブラウザの localStorage に保存される

## AtelIer の拡張として使う

AtelIer の拡張としても使えます。**この拡張は AtelIer 本体に同梱されています**（`atelier/bundled/` に核まで入った自己完結パッケージとして入り、AtelIer を起動するだけでメニューが出ます）。ただし 2026-12-06 の確認では、同梱版はこのリポジトリの拡張より古く、保存失敗の通知や不正文字の検証・丸めの一致が同梱版に伝わっていません。同梱版の更新は AtelIer 側の作業待ちです。単体で入れ直す場合は、PowerShell で次を実行すると、拡張の置き場（`C:\ProgramData\AtelIer\extensions\StampMaker\`）へ入ります。

```powershell
.\atelier_extension\install.ps1
```

AtelIer を起動すると「スタンプデザイン」のメニューが出て、印影を作るダイアログでプレビューを見ながら SVG / PNG で保存できます。

## 起動方法

Python 3.10 以上が必要です。追加のパッケージは不要です（標準ライブラリのみ）。

```bash
cd StampMaker
python3 server.py
```

ブラウザで http://127.0.0.1:8769/ を開きます。

サーバーを使わず `index.html` を直接開いても、プレビューとブラウザ内での保存は使えます。
その場合は SVG 保存がサーバー経由ではなくブラウザ内で作った SVG になります。

## API

### POST /api/stamp?format=svg

仕様 JSON を送ると、正規化された SVG を `stamp.svg` として返します。

```bash
curl -X POST "http://127.0.0.1:8769/api/stamp?format=svg" \
  -H "Content-Type: application/json" \
  -d '{"text": "佐藤", "shape": "circle", "border": "double", "size": 512}' \
  -o stamp.svg
```

入力が不正な場合は 400 と `{"error": "..."}` を返します。
リクエスト本文の上限は 256KB です。

仕様の詳細は [docs/stamp-core.md](docs/stamp-core.md) を参照してください。

## 現在の限界

- AI による画像生成はできません。形・枠・色・文字の組み合わせで印影を作ります。
- フォントは埋め込みません。SVG は環境の明朝系フォントで表示されます。篆書体などの書体指定には対応しません。
- 押し跡のような質感（かすれ・滲み）の再現はしません。輪郭のはっきりした印影だけです。
- サーバー側の PNG 出力はありません。PNG はブラウザで SVG を描画して作ります。
- 対応する形・枠は画面と `docs/stamp-core.md` にあるものだけです。
- サーバーは localhost（127.0.0.1:8769）専用で、外部からはアクセスできません。

## 検証

```bash
python3 -m unittest -v test_stamp_core.py test_extension.py test_bugfixes.py
```

（`test_extension.py` は PySide6 と、置き場読み込みの確認のために近くの AtelIer のソースを使います。無い場合はその分だけスキップします。`test_bugfixes.py` には報告書対応の回帰試験に加え、node がある環境では index.html の JS 実物と Python 版の出力を照合する試験があります。）

## ファイル構成

- `stamp_core.py` — 仕様の検証・正規化・SVG 生成（純粋なロジック）
- `server.py` — localhost 専用サーバー（`POST /api/stamp?format=svg`）
- `index.html` — 日本語のシングルページ UI（外部依存なし）
- `test_stamp_core.py` — `stamp_core.py` のテスト
- `atelier_extension/` — AtelIer 拡張（メニューとダイアログ）とインストーラー
- `test_extension.py` — AtelIer 拡張のテスト
- `test_bugfixes.py` — 報告書対応の回帰試験（サーバー境界条件・JS 実物の照合を含む）
- `VERSION` — 現在の版番号（CHANGELOG・タグ・Release と一致させる）
- `docs/stamp-core.md` — 仕様 `stampmaker.stamp.v1` の詳細
