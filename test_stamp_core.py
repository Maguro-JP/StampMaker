"""stamp_core.py のテスト。"""

import re
import unittest

from stamp_core import StampError, build_svg, validate_spec


def base(**overrides):
    spec = {"text": "佐藤"}
    spec.update(overrides)
    return spec


class TestValidateSpec(unittest.TestCase):
    def test_valid_spec_normalisation_and_defaults(self):
        spec = validate_spec({"text": "  佐藤  "})
        self.assertEqual(spec["format"], "stampmaker.stamp.v1")
        self.assertEqual(spec["text"], "佐藤")
        self.assertEqual(spec["shape"], "circle")
        self.assertEqual(spec["border"], "double")
        self.assertEqual(spec["color"], "#c73e2c")
        self.assertEqual(spec["background"], "transparent")
        self.assertEqual(spec["size"], 512)

    def test_hex_is_lowercased(self):
        spec = validate_spec(base(color="#ABCDEF"))
        self.assertEqual(spec["color"], "#abcdef")

    def test_transparent_background(self):
        spec = validate_spec(base(background="Transparent"))
        self.assertEqual(spec["background"], "transparent")
        spec = validate_spec(base(background="#FFFFFF"))
        self.assertEqual(spec["background"], "#ffffff")

    def test_hex_validation(self):
        for bad in ["red", "#12345", "#1234567", "#GGGGGG", "c73e2c", 123, None]:
            with self.subTest(bad=bad), self.assertRaises(StampError):
                validate_spec(base(color=bad))

    def test_unknown_shape_and_border(self):
        with self.assertRaises(StampError):
            validate_spec(base(shape="hexagon"))
        with self.assertRaises(StampError):
            validate_spec(base(border="triple"))

    def test_text_length_bounds(self):
        for good in ["印", "佐藤", "佐藤健", "佐藤健太"]:
            with self.subTest(good=good):
                self.assertEqual(validate_spec(base(text=good))["text"], good)
        for bad in ["", "   ", "あいうえお", None, 123]:
            with self.subTest(bad=bad), self.assertRaises(StampError):
                validate_spec(base(text=bad))
        with self.assertRaises(StampError):
            validate_spec({})

    def test_size_bounds(self):
        for bad in [127, 2049, 0, -1, 512.0, 512.5, "512", True, float("nan"), float("inf")]:
            with self.subTest(bad=bad), self.assertRaises(StampError):
                validate_spec(base(size=bad))
        self.assertEqual(validate_spec(base(size=128))["size"], 128)
        self.assertEqual(validate_spec(base(size=2048))["size"], 2048)

    def test_control_characters_rejected(self):
        with self.assertRaises(StampError):
            validate_spec(base(text="佐\x01藤"))
        with self.assertRaises(StampError):
            validate_spec(base(text="佐\n藤"))

    def test_bad_format_and_non_dict(self):
        with self.assertRaises(StampError):
            validate_spec(base(format="other.v1"))
        with self.assertRaises(StampError):
            validate_spec("not a dict")
        with self.assertRaises(StampError):
            validate_spec(None)


class TestBuildSvg(unittest.TestCase):
    def test_svg_contains_border_and_text(self):
        svg = build_svg(base())
        self.assertIn("<svg", svg)
        self.assertIn('xmlns="http://www.w3.org/2000/svg"', svg)
        self.assertIn('width="512"', svg)
        self.assertIn("<circle", svg)
        self.assertIn("佐", svg)
        self.assertIn("藤", svg)
        self.assertIn("#c73e2c", svg)
        self.assertNotIn("<script", svg)
        self.assertNotIn("onload", svg)

    def test_text_is_escaped(self):
        svg = build_svg(base(text="A<"))
        self.assertIn("A", svg)
        # "<" は文字としてそのまま出ず、&lt; にエスケープされる
        self.assertIn(">&lt;</text>", svg)
        self.assertNotIn("><</text>", svg)

    def test_double_and_single_border(self):
        double = build_svg(base(shape="circle", border="double"))
        single = build_svg(base(shape="circle", border="single"))
        self.assertEqual(double.count("<circle"), 2)
        self.assertEqual(single.count("<circle"), 1)
        double_sq = build_svg(base(shape="square", border="double"))
        single_sq = build_svg(base(shape="square", border="single"))
        self.assertEqual(double_sq.count("<rect"), 2)
        self.assertEqual(single_sq.count("<rect"), 1)

    def test_square_uses_rect_not_circle(self):
        svg = build_svg(base(shape="square"))
        self.assertIn("<rect", svg)
        self.assertNotIn("<circle", svg)

    def test_transparent_background_has_no_background_rect(self):
        svg = build_svg(base(shape="circle", background="transparent"))
        self.assertNotIn(f'<rect width="512" height="512"', svg)
        svg2 = build_svg(base(shape="circle", background="#ffffff"))
        self.assertIn(f'<rect width="512" height="512" fill="#ffffff"/>', svg2)

    def test_two_characters_stack_vertically(self):
        svg = build_svg(base(text="佐藤", size=512))
        ys = [float(v) for v in re.findall(r'<text x="[\d.]+" y="([\d.]+)"', svg)]
        self.assertEqual(len(ys), 2)
        self.assertLess(ys[0], 256)
        self.assertGreater(ys[1], 256)

    def test_four_characters_form_two_columns_right_first(self):
        svg = build_svg(base(text="佐藤健太", size=512))
        xs = [float(v) for v in re.findall(r'<text x="([\d.]+)"', svg)]
        self.assertEqual(len(xs), 4)
        # 1・2 文字目は右列、3・4 文字目は左列
        self.assertGreater(xs[0], 256)
        self.assertGreater(xs[1], 256)
        self.assertLess(xs[2], 256)
        self.assertLess(xs[3], 256)

    def test_each_character_appears_once(self):
        svg = build_svg(base(text="佐藤健"))
        for ch in "佐藤健":
            self.assertEqual(svg.count(f">{ch}</text>"), 1)

    def test_invalid_spec_raises_in_build_svg(self):
        with self.assertRaises(StampError):
            build_svg(base(text=""))
        with self.assertRaises(StampError):
            build_svg(base(text="あいうえお"))


if __name__ == "__main__":
    unittest.main()
