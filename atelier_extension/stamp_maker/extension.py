"""StampMaker を AtelIer の拡張として付ける（atelier/extensions.py の口）。

本体はこのパッケージを読まない。拡張の置き場（ProgramData\\AtelIer\\extensions\\StampMaker\\）に
extension.json と一緒に置かれ、本体の窓に「スタンプデザイン」のメニューと、印影を作るダイアログを足す。
印影の生成は StampMaker 本体の stamp_core（検証と SVG 生成、標準ライブラリのみ）を使う。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, Qt
from PySide6.QtGui import QAction, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSizePolicy,
                               QSpinBox, QVBoxLayout)

MENU = "スタンプデザイン"

SHAPE_LABELS = (("circle", "円形"), ("square", "角形"))
BORDER_LABELS = (("double", "二重"), ("single", "一重"))


def load_core():
    """stamp_core を探して読む。パッケージの中に一緒に入れた物（同梱時）を先に、
    次に置き場に一緒に入れた物（インストール時）、無ければこのリポジトリの根の物（開発時）を使う"""
    here = Path(__file__).resolve()
    candidates = [here.parent / "stamp_core.py",              # パッケージの中（同梱）
                  here.parents[1] / "stamp_core.py",          # 拡張の置き場 / atelier_extension の直下
                  here.parents[2] / "stamp_core.py"]          # リポジトリの根
    last_error = None
    for path in candidates:
        if path.is_file():
            try:
                spec = importlib.util.spec_from_file_location("stamp_maker_core", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
            except Exception as e:  # noqa: BLE001  壊れた候補は飛ばして次の候補を試す
                last_error = e
    if last_error is not None:
        raise ImportError(f"stamp_core.py を読み込めませんでした: {last_error}") from last_error
    raise ImportError("stamp_core.py が見つかりません")


def _write_file(path: str, write) -> None:
    """write(置き場) で書く。途中で書けなくなったら（空きが無いなど）、前からあるファイルを残して OSError を上げる。
    直に書くと、前のファイルが欠けた物に替わり、PNG では書けたことになって知らせも出なかった"""
    out = QSaveFile(path)
    out.setDirectWriteFallback(True)   # フォルダーに新しいファイルを作れない所でも、今あるファイルには書けるようにする
    if not out.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(f"{path}\n{out.errorString()}")
    if not write(out):
        reason = out.errorString()
        out.cancelWriting()
        out.commit()
        raise OSError(f"{path}\n{reason}")
    if not out.commit():
        raise OSError(f"{path}\n{out.errorString()}")


def _centered_for_canvas(svg: str) -> str:
    """AtelIer のキャンバスは Qt の SVG で描く。Qt は dominant-baseline を無視し、字が上へずれて枠に寄るので、
    描いた字の高さの真ん中が元の位置に来るように y を直した SVG を渡す（保存する SVG は変えない）"""
    import xml.etree.ElementTree as ET
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg)
    texts = root.findall("{http://www.w3.org/2000/svg}text")
    for i, text in enumerate(texts):
        text.set("id", f"stamp-char-{i}")
        text.attrib.pop("dominant-baseline", None)
    drawn = QSvgRenderer(ET.tostring(root))
    for text in texts:
        box, y = drawn.boundsOnElement(text.get("id")), float(text.get("y"))
        if not box.isEmpty():
            text.set("y", f"{2 * y - box.center().y():.4f}")
    return ET.tostring(root, encoding="unicode")


class StampDialog(QDialog):
    """印影の仕様を選び、プレビューを見て、SVG / PNG で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.core = load_core()
        self.setWindowTitle("印影を作る")
        self.text = QLineEdit("佐藤")
        self.shape = self._combo(SHAPE_LABELS)
        self.border = self._combo(BORDER_LABELS)
        self.color = QLineEdit("#c73e2c")
        self.background = QLineEdit("transparent")
        self.size = QSpinBox()
        self.size.setRange(128, 2048)
        self.size.setValue(512)
        form = QFormLayout()
        form.addRow("文字（1〜4文字）", self.text)
        form.addRow("形", self.shape)
        form.addRow("枠", self.border)
        form.addRow("印影の色 (#RRGGBB)", self.color)
        form.addRow("背景色（transparent で透明）", self.background)
        form.addRow("大きさ", self.size)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(320, 320)
        self.status = QLabel("")
        # 長い値を入れたときの理由の文で、窓が画面より広がらないようにする
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        save_svg = QPushButton("SVGで保存…")
        save_png = QPushButton("PNGで保存…")
        close = QPushButton("閉じる")
        save_svg.clicked.connect(self._save_svg)
        save_png.clicked.connect(self._save_png)
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        if hasattr(parent, "place_svg"):   # AtelIer 0.1.513 から
            place = QPushButton("キャンバスに置く")
            place.clicked.connect(self._place_on_canvas)
            row.addWidget(place)
        row.addWidget(save_svg)
        row.addWidget(save_png)
        row.addStretch(1)
        row.addWidget(close)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.preview)
        lay.addWidget(self.status)
        lay.addLayout(row)
        # 欄で Enter を押しただけで、置いて閉じたり保存の窓が開いたりしないようにする
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        for w in (self.text, self.color, self.background):
            w.textChanged.connect(self._refresh)
        for w in (self.shape, self.border):
            w.currentIndexChanged.connect(self._refresh)
        self.size.valueChanged.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _combo(labels):
        box = QComboBox()
        for key, label in labels:
            box.addItem(label, key)
        return box

    def spec(self) -> dict:
        """今の入力を仕様 dict にする（検証は core が行う）"""
        return {"text": self.text.text(), "shape": self.shape.currentData(),
                "border": self.border.currentData(), "color": self.color.text(),
                "background": self.background.text(), "size": self.size.value()}

    def current_svg(self) -> str:
        """今の入力で印影の SVG を作る。入力が不正なら core のエラーをそのまま上げる"""
        return self.core.build_svg(self.core.validate_spec(self.spec()))

    def _refresh(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001  入力の誤りはプレビューの代わりに理由を出す
            self.status.setText(str(e))
            self.preview.setPixmap(QPixmap())
            return
        self.status.setText("")
        renderer = QSvgRenderer(svg.encode("utf-8"))
        pix = QPixmap(320, 320)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        renderer.render(p)
        p.end()
        self.preview.setPixmap(pix)

    def _place_on_canvas(self):
        """作った絵を、AtelIer のキャンバスの新しいレイヤーに置いて閉じる"""
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, "印影を作れません", str(e))
            return
        if self.parent().place_svg(_centered_for_canvas(svg), "印影"):
            self.accept()

    def _save_svg(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, "印影を作れません", str(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "SVGで保存", "stamp.svg", "SVG (*.svg)")
        if not path:
            return
        try:
            data = svg.encode("utf-8")
            _write_file(path, lambda out: out.write(data) == len(data))
        except OSError as e:   # noqa: BLE001  保存失敗は無言にせず利用者に伝える
            QMessageBox.warning(self, "保存できませんでした", str(e))
            return
        self.status.setText("SVG を保存しました")

    def _save_png(self):
        try:
            svg = self.current_svg()
            size = self.core.validate_spec(self.spec())["size"]
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, "印影を作れません", str(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "PNGで保存", "stamp.png", "PNG (*.png)")
        if not path:
            return
        try:
            renderer = QSvgRenderer(svg.encode("utf-8"))
            img = QImage(size, size, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            renderer.render(p)
            p.end()
            _write_file(path, lambda out: img.save(out, "PNG"))
        except Exception as e:   # noqa: BLE001  保存失敗は無言にせず利用者に伝える
            QMessageBox.warning(self, "保存できませんでした", str(e))
            return
        self.status.setText("PNG を保存しました")


class StampExtension:
    name = "stamp-maker"

    @staticmethod
    def _open_dialog(window) -> None:
        try:
            StampDialog(window).exec()
        except Exception as e:  # noqa: BLE001  core が無い・壊れている場合も無言にしない
            QMessageBox.warning(window, "印影を作れません", str(e))

    def attach(self, window) -> None:
        menu = QMenu(MENU, window)
        act = QAction("印影を作る…", window)
        act.setToolTip("名前と形・色から印影（はんこ）を作り、SVG / PNG で保存します")
        act.triggered.connect(lambda _=False: StampExtension._open_dialog(window))
        menu.addAction(act)
        window.menuBar().addMenu(menu)
        window.stamp_maker_menu = menu   # 窓に参照を持たせる（メニューが消えないように）


EXTENSION = StampExtension()
