"""AtelIer 拡張の試験。拡張の形、ダイアログで印影が作れること、本体の置き場読み込みで登録できること"""
import json
import os
import shutil
import sys
import unittest
from unittest import mock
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


    @staticmethod
    def _ink(image):
        center = image.width() / 2
        return {(x, y) for y in range(image.height()) for x in range(image.width())
                if (x - center) ** 2 + (y - center) ** 2 < (center * .70) ** 2
                and image.pixelColor(x, y).alpha() > 128}

    def test_preview_centers_single_and_multiletter_ink(self):
        from PySide6.QtGui import QFontDatabase

        texts = ["H", "HH", "HHH", "HHHH"]
        if QFontDatabase.families(QFontDatabase.WritingSystem.Japanese):
            texts += ["田", "田田", "田田田", "田田田田"]
        for text in texts:
            with self.subTest(text=text):
                self.dlg.size.setValue(320)
                self.dlg.text.setText(text)
                image = self.dlg.preview.pixmap().toImage()
                ink = self._ink(image)
                self.assertGreater(len(ink), 100)
                cx = sum(x for x, _ in ink) / len(ink)
                cy = sum(y for _, y in ink) / len(ink)
                self.assertLess(abs(cx - 160), 16)
                self.assertLess(abs(cy - 160), 16)

    def test_png_button_matches_preview_and_preserves_svg_contract(self):
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QPushButton
        from stamp_maker.extension import QFileDialog

        self.dlg.size.setValue(320)
        self.dlg.text.setText("H")
        preview = self.dlg.preview.pixmap().toImage()
        svg = self.dlg.current_svg()
        self.assertIn('dominant-baseline="central"', svg)
        self.assertNotIn("stamp-label-", svg)
        with TemporaryDirectory() as directory:
            target = str(Path(directory) / "stamp.png")
            with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(target, "PNG (*.png)")):
                button = next(b for b in self.dlg.findChildren(QPushButton) if b.text().startswith("PNG"))
                button.click()
            saved = QImage(target)
            self.assertFalse(saved.isNull())
            self.assertEqual(saved.size(), preview.size())
            self.assertEqual(saved.convertToFormat(QImage.Format_RGBA8888),
                             preview.convertToFormat(QImage.Format_RGBA8888))
            self.assertEqual(saved.pixelColor(0, 0).alpha(), 0)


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
        self.press(dlg)
        self.assertEqual(win.got, [(dlg.current_svg(), "印影")])
        self.assertEqual(dlg.result(), StampDialog.Accepted)
        old = QMainWindow()
        with self.assertRaises(StopIteration):
            self.press(StampDialog(old))


if __name__ == "__main__":
    unittest.main()
