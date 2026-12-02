"""報告書 StampMaker 節 A・B・C・D・G の再現試験。

A: 単独サロゲート / U+FFFE / U+FFFF が検証を通り応答が死ぬ
B: 静的配信がリポジトリ丸ごと＋ディレクトリ一覧
C: 有効な size（例 300）が JSON 読込で保持されない
D: AtelIer 拡張の保存失敗が伝わらない
G: 5 文字以上の text で保存が無言で失敗する
"""
import http.client
import json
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

from stamp_core import StampError, build_svg, validate_spec  # noqa: E402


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
        # G: 各保存ハンドラが buildSvg/fetch の前に文字数チェックと理由表示をする
        for handler in ["saveSvg", "exportPng", "saveJson", "copySvg"]:
            with self.subTest(handler=handler):
                m = re.search(
                    r'\$\("' + handler + r'"\)\.addEventListener\("click",.*?\n\}\);',
                    self.html, re.S)
                self.assertIsNotNone(m, f"{handler} ハンドラが見つからない")
                body = m.group(0)
                self.assertIn("checkTextLength", body,
                              f"{handler} が保存前チェックを呼んでいない")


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


if __name__ == "__main__":
    unittest.main()
