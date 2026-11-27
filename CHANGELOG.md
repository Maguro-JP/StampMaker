# CHANGELOG

## v1.0.0 — 2026-11-27

- StampMaker の最初のリリース。
- `stamp_core.py` を追加：仕様 `stampmaker.stamp.v1` の検証・正規化、SVG 生成（円形 / 角形、二重 / 一重の枠、1〜4 文字のはんこ配置）。
- `server.py` を追加：localhost（127.0.0.1:8769）専用サーバー。`POST /api/stamp?format=svg` で SVG を返す。
- `index.html` を追加：日本語のシングルページ UI。ライブプレビュー、プリセット（認印 / 丸印 / 角印）、SVG / PNG / JSON 保存、SVG コピー、localStorage への設定保存。
- AtelIer の拡張を追加（`atelier_extension/`）。AtelIer の拡張の置き場に入れると、「スタンプデザイン」のメニューから印影を作るダイアログが開き、プレビューを見ながら SVG / PNG で保存できる。生成は `stamp_core.py` をそのまま使う。
- `atelier_extension/install.ps1` を追加：拡張一式と `stamp_core.py` を `C:\ProgramData\AtelIer\extensions\StampMaker\` へ入れる。
- `test_stamp_core.py`、`test_extension.py` を追加。
- `docs/stamp-core.md`、`AGENTS.md`、`.gitignore` を追加。
