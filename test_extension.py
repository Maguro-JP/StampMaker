"""AtelIer 拡張の試験。拡張の形、ダイアログで印影が作れること、本体の置き場読み込みで登録できること"""
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "atelier_extension"))

try:
    from PySide6.QtWidgets import QApplication, QMainWindow
    HAS_QT = True
except ImportError:
    HAS_QT = False


def _app():
    return QApplication.instance() or QApplication([])


def _ink(svg, color, box=None, side=400):
    """SVG を Qt で描き、color に近い画素の範囲（左, 上, 右, 下。割合）を返す"""
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    img = QImage(side, side, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    QSvgRenderer(svg.encode("utf-8")).render(p)
    p.end()
    want = QColor(color)
    x0, y0, x1, y1 = [round(v * side) for v in (box or (0, 0, 1, 1))]
    hit = [(x, y) for y in range(y0, y1) for x in range(x0, x1)
           for c in (img.pixelColor(x, y),) if c.alpha() > 200 and
           max(abs(c.red() - want.red()), abs(c.green() - want.green()), abs(c.blue() - want.blue())) < 40]
    xs, ys = [x / side for x, _ in hit], [y / side for _, y in hit]
    return min(xs), min(ys), max(xs), max(ys)


class ManifestTest(unittest.TestCase):
    """extension.json の照合は Qt が無くてもできる（CI で常に働くこと）"""

    def test_manifest(self):
        spec = json.loads((ROOT / "atelier_extension" / "extension.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["module"], "stamp_maker.extension")
        self.assertEqual(spec["attr"], "EXTENSION")


@unittest.skipUnless(HAS_QT, "PySide6 が無い環境では拡張の試験をしない")
class ExtensionShapeTest(unittest.TestCase):
    def test_manifest_and_object(self):
        spec = json.loads((ROOT / "atelier_extension" / "extension.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["module"], "stamp_maker.extension")
        self.assertEqual(spec["attr"], "EXTENSION")
        from stamp_maker.extension import EXTENSION
        self.assertEqual(EXTENSION.name, "stamp-maker")
        self.assertTrue(callable(EXTENSION.attach))

    def test_attach_adds_menu(self):
        _app()
        from stamp_maker.extension import EXTENSION
        win = QMainWindow()
        EXTENSION.attach(win)
        titles = [a.text() for a in win.menuBar().actions()]
        self.assertIn("スタンプデザイン", titles)


@unittest.skipUnless(HAS_QT, "PySide6 が無い環境では拡張の試験をしない")
class DialogTest(unittest.TestCase):
    def setUp(self):
        _app()
        from stamp_maker.extension import StampDialog
        self.dlg = StampDialog()

    def test_default_svg_builds(self):
        svg = self.dlg.current_svg()
        self.assertIn("<svg", svg)
        self.assertIn("佐", svg)
        self.assertIn("藤", svg)

    def test_empty_text_is_an_error(self):
        self.dlg.text.setText("")
        # core は拡張がファイルの場所から読むため、例外のクラスは import した物と別物になる。ValueError として見る
        with self.assertRaises(ValueError):
            self.dlg.current_svg()
        self.assertNotEqual(self.dlg.status.text(), "")

    def test_enter_in_a_field_presses_no_button(self):
        """欄で Enter を押しただけで、置いて閉じたり保存の窓が開いたりしない"""
        app = _app()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QFileDialog
        from unittest import mock
        self.dlg.show()
        self.dlg.text.setFocus()
        app.processEvents()
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as asked:
            QTest.keyClick(self.dlg.text, Qt.Key_Return)
        asked.assert_not_called()

    def test_long_reason_does_not_widen_the_window(self):
        app = _app()
        self.dlg.show()
        app.processEvents()
        width = self.dlg.sizeHint().width()
        self.dlg.color.setText("長い値" * 60)
        self.assertLessEqual(self.dlg.sizeHint().width(), width)

    @unittest.skipUnless(sys.platform.startswith("linux"), "書ける大きさの上限で空きの無いディスクの代わりにする")
    def test_failed_save_keeps_the_old_file_and_warns(self):
        import resource
        from unittest import mock
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        limit = resource.getrlimit(resource.RLIMIT_FSIZE)
        for kind in ("svg", "png"):
            with self.subTest(kind=kind), TemporaryDirectory() as d:
                target = Path(d) / f"前の絵.{kind}"
                target.write_bytes(b"previous")
                with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")), \
                        mock.patch.object(QMessageBox, "warning") as warned:
                    resource.setrlimit(resource.RLIMIT_FSIZE, (64, limit[1]))
                    try:
                        getattr(self.dlg, f"_save_{kind}")()
                    finally:
                        resource.setrlimit(resource.RLIMIT_FSIZE, limit)
                    warned.assert_called_once()
                    self.assertEqual(target.read_bytes(), b"previous")
                    getattr(self.dlg, f"_save_{kind}")()   # 書けるときは替わり、保存できたことが出る
                    warned.assert_called_once()
                self.assertNotEqual(target.read_bytes(), b"previous")
                self.assertIn("保存しました", self.dlg.status.text())


class DropInLoadTest(unittest.TestCase):
    """本体（AtelIer）の load_dropins で、インストールした形のフォルダが登録できること"""

    def test_loads_through_atelier(self):
        atelier_home = os.environ.get("ATELIER_HOME", str(ROOT.parent / "AtelIer-work"))
        if not (Path(atelier_home) / "atelier" / "extensions.py").is_file():
            self.skipTest("AtelIer のソースが近くに無い")
        sys.path.insert(0, atelier_home)
        from atelier import extensions
        with TemporaryDirectory() as d:
            dst = Path(d) / "StampMaker"
            shutil.copytree(ROOT / "atelier_extension", dst)
            shutil.copy2(ROOT / "stamp_core.py", dst / "stamp_core.py")
            names = extensions.load_dropins(Path(d))
            self.assertIn("stamp-maker", names)
            self.assertIn("stamp-maker", [e.name for e in extensions.registered()])


@unittest.skipUnless(HAS_QT, "PySide6 が無い環境では拡張の試験をしない")
class PlaceOnCanvasTest(unittest.TestCase):
    def press(self, widget):
        from PySide6.QtWidgets import QPushButton
        next(b for b in widget.findChildren(QPushButton) if b.text() == "キャンバスに置く").click()

    def test_the_picture_goes_to_the_canvas(self):
        """置く口（place_svg）のある AtelIer では、作った絵がそのまま届いて窓が閉じる。口の無い前の版では、押せない物を出さない"""
        _app()
        from stamp_maker.extension import StampDialog

        class Window(QMainWindow):
            got = []

            def place_svg(self, svg, name):
                self.got.append((svg, name))
                return True
        win = Window()
        dlg = StampDialog(win)
        dlg.text.setText("H")
        self.press(dlg)
        (svg, name), = win.got
        self.assertEqual(name, "印影")
        self.assertIn(">H</text>", svg)
        # Qt は dominant-baseline を無視するので、字の y を直して渡さないと、キャンバスで字が枠の上に寄る
        _, top, _, bottom = _ink(svg, "#c73e2c", (0.35, 0.2, 0.65, 0.8))
        self.assertAlmostEqual((top + bottom) / 2, 0.5, delta=0.02)
        self.assertEqual(dlg.result(), StampDialog.Accepted)
        old = QMainWindow()
        with self.assertRaises(StopIteration):
            self.press(StampDialog(old))


if __name__ == "__main__":
    unittest.main()
