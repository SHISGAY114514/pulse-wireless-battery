# -*- coding: utf-8 -*-
"""Tray icon rendering tests at native notification-area sizes."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import tray_art
from unittest.mock import patch

import win_icon as wi

GREEN = (93, 220, 138)
SIZES = (16, 20, 24, 32)


def pixel(rgba, size, x, y):
    i = (y * size + x) * 4
    return tuple(rgba[i:i + 4])


def has_color(rgba, rgba_color):
    return any(tuple(rgba[i:i + 4]) == rgba_color
               for i in range(0, len(rgba), 4))


class RenderTests(unittest.TestCase):
    def test_all_styles_and_sizes_have_valid_buffer(self):
        for style in wi.STYLES:
            for size in SIZES:
                data = wi.render_rgba("95", size, GREEN, style)
                self.assertEqual(len(data), size * size * 4, (style, size))
                self.assertTrue(any(data[i] for i in range(3, len(data), 4)),
                                (style, size))

    def test_number_style_is_bare_digits(self):
        for size in SIZES:
            data = wi.render_rgba("95", size, GREEN, wi.STYLE_NUMBER)
            # no badge: the corners stay transparent; the digits may carry
            # their own dark outline, so check corners rather than edges.
            self.assertEqual(pixel(data, size, 0, 0)[3], 0, size)
            self.assertEqual(pixel(data, size, size - 1, 0)[3], 0, size)
            self.assertFalse(has_color(data, wi.RIM_COLOR), size)
            self.assertTrue(has_color(data, (*GREEN, 255)), size)

    def test_badge_styles_fill_and_rim(self):
        for style in (wi.STYLE_BADGE, wi.STYLE_KEYBOARD):
            for size in SIZES:
                data = wi.render_rgba("100", size, GREEN, style)
                # left edge is the silver rim; center has the dark plate
                self.assertEqual(pixel(data, size, 0, size // 2),
                                 wi.RIM_COLOR, (style, size))
                alpha = pixel(data, size, size // 2, size // 2)[3]
                self.assertGreater(alpha, 0, (style, size))

    def test_same_charge_has_distinct_silhouettes_without_color(self):
        for size in SIZES:
            gray = (150, 150, 150)
            split = tray_art.header_height(size) * size * 4
            for charging in (False, True):
                mouse, headset = (wi.render_rgba("89", size, gray, kind, charging=charging)
                                  for kind in tray_art.DEVICES)
                self.assertEqual(mouse[split:], headset[split:])
                self.assertNotEqual(mouse[3:split:4], headset[3:split:4])
                self.assertTrue(has_color(mouse[:split], tray_art.MOUSE))
                self.assertTrue(has_color(headset[:split], tray_art.HEADSET))
                for icon in (mouse, headset):
                    self.assertEqual(has_color(icon[:split], tray_art.BOLT), charging)
                    self.assertFalse(has_color(icon[split:], tray_art.BOLT))

    def test_visible_ink_centered_for_percentages_bands_and_unknown(self):
        for size in SIZES:
            for style in (*tray_art.DEVICES, wi.STYLE_NUMBER):
                heights = []
                start = tray_art.header_height(size) if style in tray_art.DEVICES else 0
                for label in ("0", "1", "9", "11", "95", "100", "H", "M", "L", "V", "--", "—"):
                    with self.subTest(size=size, style=style, label=label):
                        data = wi.render_rgba(label, size, GREEN, style)
                        points = []
                        for y in range(start, size):
                            for x in range(size):
                                _, green, _, alpha = pixel(data, size, x, y)
                                if alpha > 135 and green > 103:
                                    points.append((x, y))
                        self.assertTrue(points)
                        xs, ys = zip(*points)
                        self.assertLessEqual(abs(min(xs) + max(xs) - (size - 1)), 1)
                        self.assertLessEqual(abs(min(ys) + max(ys) - (start + size - 1)), 1)
                        if label.isdigit():
                            heights.append(max(ys) - min(ys) + 1)
                self.assertGreaterEqual(min(heights), size // 2 - 1)
                self.assertLessEqual(max(heights) - min(heights), 1)

    def test_packaged_strips_match_dynamic_render_and_skip_pillow(self):
        with TemporaryDirectory() as temp:
            tray_art.bake(temp)
            with patch.object(tray_art, "__file__", str(Path(temp, "tray_art.py"))):
                for size in SIZES:
                    tray_art._atlas.cache_clear()
                    for label, color in (("0", tray_art.RED), ("57", tray_art.AMBER),
                                         ("100", GREEN), ("--", tray_art.UNKNOWN), ("89", tray_art.STALE)):
                        for kind, charging in tray_art.HEADERS:
                            expected = (tray_art._header(size, kind, charging)
                                        + tray_art._value(size, label, color))
                            with patch.object(tray_art, "_value", side_effect=AssertionError):
                                self.assertEqual(wi.render_rgba(label, size, color, kind, charging=charging),
                                                 expected)
            tray_art._atlas.cache_clear()

    def test_standalone_tray_without_pillow(self):
        with patch.object(tray_art, "render", side_effect=ImportError):
            for kind in tray_art.DEVICES:
                data = wi.render_rgba("100", 16, GREEN, kind, charging=True)
                self.assertTrue(has_color(data, tray_art.BOLT))
                self.assertTrue(has_color(data, (*GREEN, 255)))

    def test_legacy_plate_booleans_map_to_styles(self):
        for size in SIZES:
            self.assertEqual(wi.render_rgba("95", size, GREEN, False),
                             wi.render_rgba("95", size, GREEN, wi.STYLE_NUMBER))
            self.assertEqual(wi.render_rgba("95", size, GREEN, True),
                             wi.render_rgba("95", size, GREEN, wi.STYLE_BADGE))


if __name__ == "__main__":
    unittest.main()
