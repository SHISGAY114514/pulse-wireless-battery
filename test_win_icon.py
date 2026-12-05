# -*- coding: utf-8 -*-
"""Tray icon rendering tests at native notification-area sizes."""
import unittest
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
            mouse = wi.render_rgba("9", size, gray, wi.STYLE_NUMBER)
            headset = wi.render_rgba("9", size, gray, wi.STYLE_HEADSET)
            self.assertEqual(pixel(mouse, size, 0, size // 2)[3], 0)
            self.assertEqual(pixel(headset, size, 0, size // 2), (*gray, 255))
            self.assertEqual(pixel(headset, size, size // 2, 0)[3], 0)
            alpha = headset[3::4]
            rows = [alpha[i:i + size] for i in range(0, len(alpha), size)]
            self.assertEqual(rows, rows[::-1])
            self.assertTrue(all(row == row[::-1] for row in rows))

    def test_visible_ink_centered_for_percentages_bands_and_unknown(self):
        for size in SIZES:
            for style in (wi.STYLE_HEADSET, wi.STYLE_NUMBER):
                heights = []
                for label in ("0", "1", "9", "11", "95", "100", "H", "M", "L", "V", "--", "—"):
                    with self.subTest(size=size, style=style, label=label):
                        data = wi.render_rgba(label, size, GREEN, style)
                        points = []
                        for y in range(size):
                            for x in range(size):
                                _, green, _, alpha = pixel(data, size, x, y)
                                ink = green < 122 if style == wi.STYLE_HEADSET else green > 153
                                if alpha > 160 and ink:
                                    points.append((x, y))
                        self.assertTrue(points)
                        xs, ys = zip(*points)
                        self.assertLessEqual(abs(min(xs) + max(xs) - (size - 1)), 1)
                        self.assertLessEqual(abs(min(ys) + max(ys) - (size - 1)), 1)
                        if label.isdigit():
                            heights.append(max(ys) - min(ys) + 1)
                self.assertGreaterEqual(min(heights), size // 2 - 1)
                self.assertLessEqual(max(heights) - min(heights), 1)

    def test_standalone_tray_without_pillow(self):
        with patch.object(wi, "Image", None):
            data = wi.render_rgba("100", 16, GREEN, wi.STYLE_HEADSET)
            self.assertTrue(has_color(data, wi.CAPSULE_INK))
            self.assertEqual(pixel(data, 16, 0, 8), (*GREEN, 255))

    def test_legacy_plate_booleans_map_to_styles(self):
        for size in SIZES:
            self.assertEqual(wi.render_rgba("95", size, GREEN, False),
                             wi.render_rgba("95", size, GREEN, wi.STYLE_NUMBER))
            self.assertEqual(wi.render_rgba("95", size, GREEN, True),
                             wi.render_rgba("95", size, GREEN, wi.STYLE_BADGE))


if __name__ == "__main__":
    unittest.main()
