# CHANGELOG

## v1.1.1 — 2026-12-24

- AtelIer の拡張に「キャンバスに置く」を足した。作った印影が、一番上の新しいレイヤーに入る。前はファイルに保存して読み込み直すしかなかった（AtelIer 0.1.513 から）。

## v1.1.0 — 2026-12-06

- `VERSION` ファイルを追加し、版番号の置き場を一本化した（この版から、VERSION・CHANGELOG・タグ・Release の版を一致させる）。
- SVG 保存のフォールバックを直した：サーバーが応答した検証エラー（400）ではブラウザ内生成に切り替えず、サーバーの理由を表示して終わる。ブラウザ内生成への切り替えは、サーバーへ接続できなかった場合だけにした。
- `index.html` の JS 版にも `stamp_core.validate_spec` と同じ検証・正規化（`validateSpec`）を入れ、`buildSvg` が必ず検証を通すようにした。範囲外・NaN の size、不正な shape / border / 色、制御文字・U+FFFE / U+FFFF 等はプレビュー・保存・PNG 出力・localStorage 保存の全経路で弾く。
- JSON 読み込みと localStorage 復元の経路でも検証を通すようにした。不正な仕様は取り込まない。
- `update()` で localStorage 保存の失敗とプレビューの成否を切り離した（保存だけ失敗しても「プレビューを作れませんでした」と誤報しない）。PNG 出力でも生成の例外を捕捉して理由を表示するようにした。
- `stamp_core.py` の `DEFAULTS` を検証の既定値として実際に使うようにし、text の既定値を JS 版と一致させた（従来は未使用で、text の既定値 `""` が必須仕様とも食い違っていた）。
- `server.py` のアクセスログを標準の出力に戻した（従来は全て捨てていた）。
- AtelIer 拡張：`load_core()` が壊れた候補を飛ばして次の候補を試すようにし、ダイアログ生成の失敗も警告で伝えるようにした。`install.ps1` はパッケージの中身を入れ替えてから配置し、配置後に必要なファイルの有無を検証するようにした。
- 試験を追加した：サーバーの境界条件（Content-Length 欠落・不正・負値・上限超、format 欠落、対象外パスへの POST）、DEFAULTS の整合、index.html の JS 実物を node で実行して Python 版の SVG と照合する試験（node が無い環境ではスキップ）、拡張の manifest 照合（Qt 無しでも実行）。
- README の検証コマンドとファイル構成に `test_bugfixes.py` を追加した。
- v1.0.0 の後に main へ入っていたが CHANGELOG に載っていなかった修正を、ここにまとめて記録する：単独サロゲート・U+FFFE / U+FFFF の検証（報告書 A）、静的配信を画面用ファイルだけに制限（B）、size 入力欄の数値入力化（C）、AtelIer 拡張の保存失敗の通知（D）、5 文字以上の text の保存前チェック（G）、入力欄の maxlength 廃止（#6）、座標の丸めを JS 版と一致（#7）。

## v1.0.0 — 2026-11-27

- StampMaker の最初のリリース。
- `stamp_core.py` を追加：仕様 `stampmaker.stamp.v1` の検証・正規化、SVG 生成（円形 / 角形、二重 / 一重の枠、1〜4 文字のはんこ配置）。
- `server.py` を追加：localhost（127.0.0.1:8769）専用サーバー。`POST /api/stamp?format=svg` で SVG を返す。
- `index.html` を追加：日本語のシングルページ UI。ライブプレビュー、プリセット（認印 / 丸印 / 角印）、SVG / PNG / JSON 保存、SVG コピー、localStorage への設定保存。
- AtelIer の拡張を追加（`atelier_extension/`）。AtelIer の拡張の置き場に入れると、「スタンプデザイン」のメニューから印影を作るダイアログが開き、プレビューを見ながら SVG / PNG で保存できる。生成は `stamp_core.py` をそのまま使う。
- `atelier_extension/install.ps1` を追加：拡張一式と `stamp_core.py` を `C:\ProgramData\AtelIer\extensions\StampMaker\` へ入れる。
- `test_stamp_core.py`、`test_extension.py` を追加。
- `docs/stamp-core.md`、`AGENTS.md`、`.gitignore` を追加。
