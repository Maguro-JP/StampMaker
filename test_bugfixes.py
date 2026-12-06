"""報告書 StampMaker 節 A・B・C・D・G と #6・#7 の再現試験。

A: 単独サロゲート / U+FFFE / U+FFFF が検証を通り応答が死ぬ
B: 静的配信がリポジトリ丸ごと＋ディレクトリ一覧
C: 有効な size（例 300）が JSON 読込で保持されない
D: AtelIer 拡張の保存失敗が伝わらない
G: 5 文字以上の text で保存が無言で失敗する
#6: サロゲートペア文字が入力欄で 2 文字までしか入らない（maxlength が UTF-16 単位）
#7: 座標の丸めが Python（銀行丸め）と JS（0.5 切り上げ）で違い 0.01 ずれる
"""
import http.client
import json
import math
import os
import re
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "atelier_extension"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from stamp_core import StampError, _num, build_svg, validate_spec  # noqa: E402


class TestInvalidCharacters(unittest.TestCase):
    """A: コア検証が単独サロゲートと U+FFFE/U+FFFF を拒否すること"""

    def test_lone_surrogate_rejected(self):
        for bad in ["\ud800", "佐\ud800藤", "\udfff"]:
            with self.subTest(bad=repr(bad)), self.assertRaises(StampError):
                validate_spec({"text": bad})

    def test_noncharacters_rejected(self):
        for bad in ["\ufffe", "\uffff", "佐\ufffe"]:
            with self.subTest(bad=repr(bad)), self.assertRaises(StampError):
                validate_spec({"text": bad})

    def test_build_svg_rejects_them_too(self):
        with self.assertRaises(StampError):
            build_svg({"text": "\ud800"})
        with self.assertRaises(StampError):
            build_svg({"text": "\uffff"})

    def test_normal_text_still_ok_and_encodable(self):
        svg = build_svg({"text": "佐藤"})
        svg.encode("utf-8")  # 例外なく encode できること


class ServerFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server as server_mod
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_mod.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            res = conn.getresponse()
            return res.status, res.read()
        finally:
            conn.close()

    def post_stamp(self, payload_obj):
        body = json.dumps(payload_obj).encode("utf-8")
        return self.request("POST", "/api/stamp?format=svg", body=body,
                            headers={"Content-Type": "application/json"})


class TestServerBadInput(ServerFixture):
    """A: 不正入力でも応答が返り、400 になること（接続断にならない）"""

    def test_surrogate_text_returns_400(self):
        status, body = self.post_stamp({"text": "\ud800"})
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(body.decode("utf-8")))

    def test_noncharacter_text_returns_400(self):
        for bad in ["\ufffe", "\uffff"]:
            with self.subTest(bad=repr(bad)):
                status, _ = self.post_stamp({"text": bad})
                self.assertEqual(status, 400)

    def test_valid_post_still_200(self):
        status, body = self.post_stamp({"text": "佐藤", "size": 300})
        self.assertEqual(status, 200)
        self.assertIn(b"<svg", body)


class TestStaticServing(ServerFixture):
    """B: 静的配信は画面用ファイルだけ。一覧・ソース・.git は出さない"""

    def test_index_served(self):
        for path in ["/", "/index.html"]:
            with self.subTest(path=path):
                status, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(b"StampMaker", body)

    def test_repo_files_not_served(self):
        for path in ["/stamp_core.py", "/server.py", "/test_stamp_core.py",
                     "/.git/config", "/.gitignore", "/README.md",
                     "/atelier_extension/stamp_maker/extension.py",
                     "/docs/stamp-core.md"]:
            with self.subTest(path=path):
                status, _ = self.request("GET", path)
                self.assertEqual(status, 404)

    def test_no_directory_listing(self):
        for path in ["/docs/", "/atelier_extension/", "/.git/"]:
            with self.subTest(path=path):
                status, body = self.request("GET", path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"Directory listing", body)


class TestIndexHtml(unittest.TestCase):
    """C・G: index.html の静的検証（JS の構造を直接確かめる）"""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_size_is_number_input_covering_core_range(self):
        # C: select だと 128〜2048 の有効値（300 等）を保持できない
        self.assertNotIn('<select id="size">', self.html)
        m = re.search(r'<input[^>]*id="size"[^>]*>', self.html)
        self.assertIsNotNone(m, "size の入力欄が無い")
        tag = m.group(0)
        self.assertIn('type="number"', tag)
        self.assertIn('min="128"', tag)
        self.assertIn('max="2048"', tag)

    def test_char_cells_rejects_over_four(self):
        # G の土台: charCells が 5 文字以上を黙って 4 セルで処理しない
        m = re.search(r"function charCells\(count\) \{.*?\n\}", self.html, re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        self.assertIn("count === 4", body)
        self.assertIn("throw", body)

    def test_save_handlers_check_text_length(self):
        # G: 各保存ハンドラが buildSvg/fetch の前に検証（旧 checkTextLength を
        # 含む validateSpec 一式）を通し、理由表示をする
        for handler in ["saveSvg", "exportPng", "saveJson", "copySvg"]:
            with self.subTest(handler=handler):
                m = re.search(
                    r'\$\("' + handler + r'"\)\.addEventListener\("click",.*?\n\}\);',
                    self.html, re.S)
                self.assertIsNotNone(m, f"{handler} ハンドラが見つからない")
                body = m.group(0)
                self.assertIn("validatedSpec", body,
                              f"{handler} が保存前チェックを呼んでいない")


class TestAstralPlaneText(unittest.TestCase):
    """#6 の土台: コアはサロゲートペア文字も「1 文字」として 4 文字まで受ける"""

    def test_four_astral_chars_accepted(self):
        spec = validate_spec({"text": "𐮷𐮷𐮷𐮷"})
        self.assertEqual(len(spec["text"]), 4)

    def test_astral_text_renders_four_cells(self):
        svg = build_svg({"text": "𐮷𐮷𐮷𐮷"})
        self.assertEqual(svg.count("<text"), 4)

    def test_five_astral_chars_rejected(self):
        with self.assertRaises(StampError):
            validate_spec({"text": "𐮷𐮷𐮷𐮷𐮷"})


class TestIndexHtmlAstralInput(unittest.TestCase):
    """#6: 入力欄が UTF-16 単位の maxlength でサロゲートペア文字を締め出さないこと。

    maxlength は UTF-16 コード単位で数えるため、サロゲートペア文字は
    1 文字で 2 単位を消費し、maxlength="4" では 2 文字までしか入らない。
    文字数の制限は JS がコードポイント数で数えて担う（コアと同じ数え方）。
    """

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_text_input_has_no_utf16_maxlength(self):
        m = re.search(r'<input[^>]*id="text"[^>]*>', self.html)
        self.assertIsNotNone(m, "text の入力欄が無い")
        self.assertNotIn("maxlength", m.group(0),
                         "maxlength は UTF-16 単位で数えるためサロゲートペア文字が入らない")

    def test_js_length_check_counts_code_points(self):
        self.assertIn("[...spec.text].length", self.html)


def _js_num(value):
    """index.html の num() と同じ意味（Math.round は 0.5 を切り上げる）。"""
    r = math.floor(value * 100 + 0.5) / 100
    return str(int(r)) if r == int(r) else repr(r)


class TestRoundingParity(unittest.TestCase):
    """#7: _num の丸めが JS 版と一致し、同じ仕様から同じ SVG になること"""

    def test_tie_values_round_half_up_like_js(self):
        for value, expected in [(0.125, "0.13"), (0.625, "0.63"),
                                (5.805, "5.81"), (0.375, "0.38")]:
            with self.subTest(value=value):
                self.assertEqual(_num(value), expected)

    def test_known_svg_matches_js_output(self):
        # size=129 の外枠の線幅 129*0.045=5.805 が JS では 5.81 になる
        svg = build_svg({"text": "佐", "shape": "circle", "size": 129})
        self.assertIn('stroke-width="5.81"', svg)

    def test_all_geometry_values_match_js(self):
        import stamp_core
        seen = []
        orig = stamp_core._num
        stamp_core._num = lambda v: (seen.append(float(v)), orig(v))[1]
        try:
            for size in range(128, 2049):
                for shape in ("circle", "square"):
                    build_svg({"text": "佐藤鈴木", "shape": shape, "size": size})
        finally:
            stamp_core._num = orig
        self.assertTrue(seen)
        for v in seen:
            self.assertEqual(orig(v), _js_num(v), f"value={v!r}")


try:
    from PySide6.QtWidgets import QApplication
    HAS_QT = True
except ImportError:
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "PySide6 が無い環境では拡張の試験をしない")
class TestExtensionSaveFailure(unittest.TestCase):
    """D: 保存失敗が例外で漏れず、利用者への警告になること"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from stamp_maker.extension import StampDialog
        self.dlg = StampDialog()
        self.warnings = []
        self._orig_warn = None
        self._orig_dialog = None

    def _patch(self, save_path):
        from stamp_maker import extension as ext
        self._orig_warn = ext.QMessageBox.warning
        self._orig_dialog = ext.QFileDialog.getSaveFileName
        ext.QMessageBox.warning = lambda *a, **k: self.warnings.append(a)
        ext.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (save_path, ""))

    def _restore(self):
        from stamp_maker import extension as ext
        if self._orig_warn is not None:
            ext.QMessageBox.warning = self._orig_warn
        if self._orig_dialog is not None:
            ext.QFileDialog.getSaveFileName = self._orig_dialog

    def tearDown(self):
        self._restore()
        self.dlg.close()

    def test_svg_save_failure_warns_not_raises(self):
        bad = str(ROOT / "no_such_dir_xyz" / "stamp.svg")
        self._patch(bad)
        self.dlg._save_svg()  # 例外が漏れたらここで落ちる
        self.assertTrue(self.warnings, "SVG 保存失敗が利用者に伝わっていない")

    def test_png_save_failure_warns_not_raises(self):
        bad = str(ROOT / "no_such_dir_xyz" / "stamp.png")
        self._patch(bad)
        self.dlg._save_png()
        self.assertTrue(self.warnings, "PNG 保存失敗が利用者に伝わっていない")


def _install_qt_stubs():
    """QtWidgets が import できない環境（libEGL 不足等）でも拡張の保存処理を
    実行できるよう、最小の PySide6 スタブを入れる。QImage.save は実物と
    同様に、書けない場所では例外でなく False を返す振る舞いにする。"""
    import types

    class _Dummy:
        def __init__(self, *a, **k):
            pass

        def __getattr__(self, name):
            return _Dummy()

    class _Qt:
        AlignCenter = 0
        transparent = 0

    class _QImage:
        Format_ARGB32 = 0

        def __init__(self, *a):
            pass

        def fill(self, *a):
            pass

        def save(self, path, fmt):
            try:
                Path(path).write_bytes(b"png")
            except OSError:
                return False
            return True

    class _QSvgRenderer:
        def __init__(self, *a):
            pass

        def render(self, *a):
            pass

    pyside = types.ModuleType("PySide6")
    core = types.ModuleType("PySide6.QtCore")
    gui = types.ModuleType("PySide6.QtGui")
    svg = types.ModuleType("PySide6.QtSvg")
    widgets = types.ModuleType("PySide6.QtWidgets")
    core.Qt = _Qt
    gui.QAction = _Dummy
    gui.QImage = _QImage
    gui.QPainter = _Dummy
    gui.QPixmap = _Dummy
    svg.QSvgRenderer = _QSvgRenderer
    for name in ["QComboBox", "QDialog", "QFileDialog", "QFormLayout",
                 "QHBoxLayout", "QLabel", "QLineEdit", "QMenu", "QMessageBox",
                 "QPushButton", "QSpinBox", "QVBoxLayout"]:
        setattr(widgets, name, type(name, (_Dummy,), {}))
    for mod_name, mod in [("PySide6", pyside), ("PySide6.QtCore", core),
                          ("PySide6.QtGui", gui), ("PySide6.QtSvg", svg),
                          ("PySide6.QtWidgets", widgets)]:
        sys.modules[mod_name] = mod
    sys.modules.pop("stamp_maker.extension", None)
    sys.modules.pop("stamp_maker", None)


@unittest.skipIf(HAS_QT, "実 Qt がある環境では TestExtensionSaveFailure が担う")
class TestExtensionSaveFailureStubbed(unittest.TestCase):
    """D: Qt スタブで _save_svg / _save_png の失敗伝達を実行検証する"""

    _MODULE_KEYS = ["PySide6", "PySide6.QtCore", "PySide6.QtGui",
                    "PySide6.QtSvg", "PySide6.QtWidgets",
                    "stamp_maker", "stamp_maker.extension"]

    def setUp(self):
        # スタブはこの試験の中だけに閉じ込める（他の試験へ漏らさない）
        self._saved_modules = {k: sys.modules.get(k) for k in self._MODULE_KEYS}
        _install_qt_stubs()
        import stamp_core
        from stamp_maker import extension as ext
        self.ext = ext
        self.dlg = object.__new__(ext.StampDialog)
        self.dlg.core = stamp_core
        self.dlg.current_svg = lambda: "<svg></svg>"
        self.dlg.spec = lambda: {"text": "佐藤"}
        self.warnings = []
        ext.QMessageBox.warning = lambda *a, **k: self.warnings.append(a)

    def tearDown(self):
        for key, mod in self._saved_modules.items():
            if mod is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = mod

    def test_svg_save_failure_warns_not_raises(self):
        bad = str(ROOT / "no_such_dir_xyz" / "stamp.svg")
        self.ext.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (bad, ""))
        self.dlg._save_svg()
        self.assertTrue(self.warnings, "SVG 保存失敗が利用者に伝わっていない")

    def test_png_save_failure_warns_not_raises(self):
        bad = str(ROOT / "no_such_dir_xyz" / "stamp.png")
        self.ext.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (bad, ""))
        self.dlg._save_png()
        self.assertTrue(self.warnings, "PNG 保存失敗が利用者に伝わっていない")


@unittest.skipIf(HAS_QT, "実 Qt がある環境ではスタブと競合するため分離する")
class TestLoadCoreFallback(unittest.TestCase):
    """L-B2: 最初の候補の core が壊れていても、次の候補で読み込めること"""

    _MODULE_KEYS = TestExtensionSaveFailureStubbed._MODULE_KEYS

    def setUp(self):
        self._saved_modules = {k: sys.modules.get(k) for k in self._MODULE_KEYS}
        _install_qt_stubs()

    def tearDown(self):
        for key, mod in self._saved_modules.items():
            if mod is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = mod

    def test_broken_first_candidate_falls_through(self):
        import importlib.util
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "atelier_extension" / "stamp_maker"
            base.mkdir(parents=True)
            shutil_src = ROOT / "atelier_extension" / "stamp_maker" / "extension.py"
            (base / "extension.py").write_text(
                shutil_src.read_text(encoding="utf-8"), encoding="utf-8")
            (base / "stamp_core.py").write_text(
                "raise RuntimeError('broken core')\n", encoding="utf-8")
            (base.parent / "stamp_core.py").write_text(
                (ROOT / "stamp_core.py").read_text(encoding="utf-8"),
                encoding="utf-8")
            spec = importlib.util.spec_from_file_location(
                "ext_under_test", base / "extension.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            core = mod.load_core()
            self.assertTrue(hasattr(core, "build_svg"))


class TestServerBoundaries(ServerFixture):
    """D2: サーバーの境界条件（Content-Length 群・format 欠落・対象外パス）"""

    def raw_post(self, path, headers, body=b""):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest("POST", path)
            for k, v in headers.items():
                conn.putheader(k, v)
            conn.endheaders(body)
            res = conn.getresponse()
            return res.status, res.read()
        finally:
            conn.close()

    def test_missing_content_length_is_400(self):
        status, _ = self.raw_post("/api/stamp?format=svg", {})
        self.assertEqual(status, 400)

    def test_invalid_content_length_is_400(self):
        status, _ = self.raw_post("/api/stamp?format=svg",
                                  {"Content-Length": "abc"})
        self.assertEqual(status, 400)

    def test_negative_content_length_is_400(self):
        status, _ = self.raw_post("/api/stamp?format=svg",
                                  {"Content-Length": "-1"})
        self.assertEqual(status, 400)

    def test_oversize_content_length_is_413(self):
        status, _ = self.raw_post("/api/stamp?format=svg",
                                  {"Content-Length": str(256 * 1024 + 1)})
        self.assertEqual(status, 413)

    def test_missing_format_is_400(self):
        body = json.dumps({"text": "佐藤"}).encode("utf-8")
        status, _ = self.request("POST", "/api/stamp", body=body,
                                 headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)

    def test_post_to_wrong_path_is_404(self):
        body = json.dumps({"text": "佐藤"}).encode("utf-8")
        status, _ = self.request("POST", "/api/other?format=svg", body=body,
                                 headers={"Content-Type": "application/json"})
        self.assertEqual(status, 404)


class TestDefaultsConsistency(unittest.TestCase):
    """D3: DEFAULTS がそのまま検証を通り、検証の既定値と一致すること"""

    def test_defaults_pass_validation_unchanged(self):
        import stamp_core
        spec = validate_spec(dict(stamp_core.DEFAULTS))
        self.assertEqual(spec, stamp_core.DEFAULTS)


class TestIndexHtmlServerErrorFallback(unittest.TestCase):
    """B1〜B5: index.html の検証とフォールバックの静的回帰検証"""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_js_has_validate_spec(self):
        self.assertIn("function validateSpec(spec)", self.html)

    def test_save_svg_does_not_fallback_on_http_error(self):
        m = re.search(r'\$\("saveSvg"\)\.addEventListener\("click",.*?\n\}\);',
                      self.html, re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        # 応答が返ったのに !ok の場合は、その場で理由を表示して終わること
        self.assertIn("サーバーがエラーを返しました", body)
        # フォールバックは fetch 自体の失敗（catch）の中だけにあること
        catch_part = body.split("catch", 1)[1]
        self.assertIn("buildSvg", catch_part)
        before_catch = body.split("catch", 1)[0]
        self.assertNotIn("download(new Blob([buildSvg", before_catch)

    def test_update_separates_storage_failure_from_preview(self):
        m = re.search(r"function update\(\) \{.*?\n\}", self.html, re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        self.assertIn("validateSpec", body)
        # localStorage の失敗はプレビューの成否と切り離すこと
        self.assertIn("try { localStorage.setItem", body)

    def test_export_png_catches_build_errors(self):
        m = re.search(r'\$\("exportPng"\)\.addEventListener\("click",.*?\n\}\);',
                      self.html, re.S)
        self.assertIsNotNone(m)
        self.assertIn("try", m.group(0))
        self.assertIn("catch", m.group(0))

    def test_load_json_and_restore_validate(self):
        self.assertIn("validateSpec(Object.assign({}, DEFAULTS, spec))",
                      self.html)
        restore = self.html.split("保存済みの設定があれば復元する", 1)[1]
        self.assertIn("validateSpec", restore)


def _node():
    import shutil
    return shutil.which("node")


@unittest.skipUnless(_node(), "node が無い環境では JS 実物の試験をしない")
class TestJsActualExecution(unittest.TestCase):
    """D5/B2: index.html の JS 実物を node で実行し、Python 版と照合する"""

    @classmethod
    def setUpClass(cls):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        script = html.split("<script>", 1)[1].split("const $ =", 1)[0]
        cls.script = script

    def run_js(self, extra):
        import subprocess
        code = self.script + "\n" + extra
        proc = subprocess.run([_node(), "-e", code], capture_output=True,
                              text=True, timeout=30)
        return proc

    def test_js_build_svg_matches_python(self):
        cases = [
            {"text": "佐藤"},
            {"text": "佐", "shape": "square", "border": "single", "size": 300},
            {"text": "佐藤健太", "size": 129, "background": "#FFFFFF",
             "color": "#ABCDEF"},
            {"text": "A<", "size": 2048},
        ]
        for case in cases:
            with self.subTest(case=case):
                js_arg = json.dumps(case, ensure_ascii=False)
                proc = self.run_js(
                    f"process.stdout.write(buildSvg(JSON.parse({js_arg!r})))")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout, build_svg(case))

    def test_js_validate_rejects_bad_specs(self):
        bad = [
            {"text": "佐藤", "size": 10},
            {"text": "佐藤", "size": 99999},
            {"text": "佐藤", "size": None},
            {"text": "佐藤", "shape": "hexagon"},
            {"text": "佐藤", "border": "triple"},
            {"text": "佐藤", "color": "red"},
            {"text": "佐藤", "background": "blue"},
            {"text": ""},
            {"text": "あいうえお"},
            {"text": "佐\ufffe"},
            {"text": "佐藤", "format": "other.v1"},
        ]
        for case in bad:
            with self.subTest(case=case):
                js_arg = json.dumps(case, ensure_ascii=False)
                proc = self.run_js(
                    "try { validateSpec(JSON.parse(" + repr(js_arg) + "));"
                    " process.stdout.write('OK'); }"
                    " catch (e) { process.stdout.write('NG'); }")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout, "NG")


if __name__ == "__main__":
    unittest.main()
