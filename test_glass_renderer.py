"""Pixel-quality and bounded-cache checks; no Tk window or hardware needed."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

from glass_renderer import GlassRenderer, bake_panel


class GlassRendererTests(unittest.TestCase):
    def setUp(self):
        self.renderer = GlassRenderer()

    def test_default_panel_precomputed_pixels_match_full_renderer(self):
        with TemporaryDirectory() as temp:
            bake_panel(temp)
            with patch("glass_renderer._PREVIEWS", Path(temp)):
                fast = GlassRenderer()
            for variant in ("zowie-u2-ew", "zowie-ec2-dw"):
                actual = fast.device("mouse", size=210, variant=variant)
                expected = self.renderer.device("mouse", size=210, variant=variant)
                self.assertEqual(actual.tobytes(), expected.tobytes())
            self.assertFalse(fast._device_sources)
            self.assertEqual(fast.background(1200, 800).tobytes(),
                             self.renderer.background(1200, 800).tobytes())
            for accent in ("#087F79", "#B64758"):
                self.assertEqual(fast.device("headset", 210, accent).tobytes(),
                                 self.renderer.device("headset", 210, accent).tobytes())
            fast.device("mouse", size=330, variant="zowie-u2-ew")
            self.assertIn("zowie-u2-ew", fast._device_sources)

    def assert_antialiased_alpha(self, image):
        self.assertEqual(image.mode, "RGBA")
        alpha = set(image.getchannel("A").tobytes())
        self.assertIn(0, alpha)
        self.assertGreater(max(alpha), 200)
        self.assertGreater(len(alpha - {0, 255}), 8,
                           "Curves need multiple partial-coverage pixels, not a binary mask")

    def test_curved_primitives_have_transparent_corners_and_partial_edge_coverage(self):
        for kind in ("rounded", "ellipse", "arc"):
            with self.subTest(kind=kind):
                image = self.renderer.shape(47, 31, radius=12, kind=kind,
                                            fill="white" if kind != "arc" else None,
                                            outline="white", width=1.5, start=20, extent=280)
                self.assertEqual(image.size, (47, 31))
                self.assert_antialiased_alpha(image)
                self.assertEqual(image.getpixel((0, 0))[3], 0)
                if kind != "arc":
                    self.assertEqual(image.getpixel((23, 15))[3], 255)

    def test_icons_keep_transparent_antialiased_strokes_at_small_and_large_sizes(self):
        for kind in ("devices", "settings", "wave", "refresh", "mouse", "headset", "bolt"):
            for size in (16, 20, 48):
                with self.subTest(kind=kind, size=size):
                    image = self.renderer.icon(kind, size=size)
                    self.assertEqual(image.size, (size, size))
                    self.assert_antialiased_alpha(image)
                    self.assertEqual(image.getpixel((0, 0))[3], 0)
                    self.assertIs(image, self.renderer.icon(kind, size=size))

    def test_device_category_silhouettes_remain_distinct_without_color(self):
        mouse = self.renderer.icon("mouse", size=18).getchannel("A")
        headset = self.renderer.icon("headset", size=18).getchannel("A")
        # Wheel and open ear space are visually opposite in the same location.
        self.assertGreater(mouse.getpixel((9, 6)), 180)
        self.assertLess(headset.getpixel((9, 6)), 10)
        self.assertGreater(headset.getpixel((3, 12)), 180)
        self.assertLess(headset.getpixel((9, 15)), 10)

    @staticmethod
    def outer_edges(image):
        alpha = image.getchannel("A")
        edges = []
        for y in range(image.height):
            opaque = [x for x in range(image.width) if alpha.getpixel((x, y)) >= 128]
            edges.append((opaque[0], opaque[-1]) if opaque else None)
        return edges

    def test_material_and_hover_share_the_same_rounded_outer_contour(self):
        background = Image.new("RGB", (200, 100), "#DDE8EC")
        for w, h, radius in ((144, 46, 22), (65, 30, 15), (120, 40, 20)):
            with self.subTest(size=(w, h)):
                panel = self.renderer.panel(background, 5, 5, w, h, radius=radius)
                outline = self.renderer.shape(w, h, radius=radius, outline="#FFFFFF", inset=3)
                hover = self.renderer.shape(w, h, radius=radius, outline="#21998F", inset=3)
                self.assertEqual(outline.getchannel("A").tobytes(), hover.getchannel("A").tobytes(),
                                 "Hover color must not move or reshape its contour")
                self.assert_antialiased_alpha(panel)
                for material_edge, hover_edge in zip(self.outer_edges(panel), self.outer_edges(hover)):
                    self.assertEqual(material_edge is None, hover_edge is None)
                    if material_edge is not None:
                        # Material lip/shadow can shift half-coverage by one AA pixel.
                        for expected, actual in zip(material_edge, hover_edge):
                            self.assertLessEqual(abs(expected - actual), 1)

    def test_size_normalization_cache_reuse_and_eviction_bound_animation_memory(self):
        shape = self.renderer.shape(23.2, 17.2, radius=5, fill="#123456")
        self.assertEqual(shape.size, (23, 17))
        self.assertIs(shape, self.renderer.shape(23, 17, radius=5, fill="#123456"))
        self.assertEqual(self.renderer.shape(0, -4, fill="white").size, (1, 1))
        self.assertEqual(self.renderer.icon("refresh", size=0).size, (1, 1))
        self.assertIsNot(shape, self.renderer.shape(23, 17, radius=5, fill="#654321"))
        for value in range(220):
            self.renderer.shape(23, 17, radius=5, fill=(value, 80, 120))
        self.assertLessEqual(len(self.renderer._shapes), 192)
        replacement = self.renderer.shape(23, 17, radius=5, fill="#123456")
        self.assertIsNot(shape, replacement)
        self.assertEqual(shape.tobytes(), replacement.tobytes())
        for value in range(110):
            self.renderer.icon("refresh", color=(value, 80, 120))
        self.assertLessEqual(len(self.renderer._icons), 96)
        # Large textures must obey the byte budget as well as the entry count.
        for value in range(18):
            self.renderer.shape(512, 512, radius=20, fill=(value, 80, 120))
        shape_bytes = sum(im.width * im.height * 4 for im in self.renderer._shapes.values())
        self.assertLessEqual(shape_bytes, 16 * 1024 * 1024)
        for value in range(10):
            self.renderer.icon("refresh", size=256, color=(value, 80, 120))
        icon_bytes = sum(im.width * im.height * 4 for im in self.renderer._icons.values())
        self.assertLessEqual(icon_bytes, 2 * 1024 * 1024)

    @staticmethod
    def product_fixture(directory):
        # Color under transparent pixels must not bleed into downsampled edges.
        image = Image.new("RGBA", (240, 360), (255, 0, 255, 0))
        ImageDraw.Draw(image).ellipse((12, 12, 228, 348), fill=(32, 140, 128, 255))
        image.save(Path(directory) / "zowie-ec2-dw.png")

    def test_product_art_keeps_aspect_ratio_and_clean_translucent_edges(self):
        with TemporaryDirectory() as directory:
            self.product_fixture(directory)
            renderer = GlassRenderer(device_asset_dir=directory)
            image = renderer.device("mouse", size=120, variant="zowie-ec2-dw")
            self.assertEqual(image.size, (120, 120))
            self.assert_antialiased_alpha(image)
            self.assertEqual(image.getpixel((0, 0))[3], 0)
            self.assertEqual(image.getpixel((60, 60)), (32, 140, 128, 255))
            left, top, right, bottom = image.getbbox()
            self.assertGreater(left, 19)
            self.assertLess(right, 101)
            self.assertGreater(bottom - top, right - left)
            edges = [pixel for _, pixel in image.getcolors(image.width * image.height)
                     if 64 <= pixel[3] <= 240]
            self.assertTrue(edges)
            for pixel in edges:
                for actual, expected in zip(pixel[:3], (32, 140, 128)):
                    # Allow 8-bit rounding/ringing, but no magenta/black halo.
                    self.assertLessEqual(abs(actual - expected), 8)

    def test_bundled_ec2_dw_asset_is_high_resolution_transparent_and_used(self):
        product = self.renderer.device("mouse", size=184, variant="zowie-ec2-dw")
        self.assertIn("zowie-ec2-dw", self.renderer._device_sources,
                      "The shipped product image must load rather than silently falling back")
        source = self.renderer._device_sources["zowie-ec2-dw"]
        self.assertGreaterEqual(min(source.size), 1024)
        self.assert_antialiased_alpha(source)
        self.assert_antialiased_alpha(product)
        for x, y in ((0, 0), (source.width - 1, 0), (0, source.height - 1),
                     (source.width - 1, source.height - 1)):
            self.assertEqual(source.getpixel((x, y))[3], 0)
        generic = self.renderer.device("mouse", size=184)
        self.assertNotEqual(product.tobytes(), generic.tobytes())

    def test_product_source_loads_once_and_art_cache_has_entry_and_byte_bounds(self):
        with TemporaryDirectory() as directory:
            self.product_fixture(directory)
            renderer = GlassRenderer(device_asset_dir=directory)
            with patch("glass_renderer.Image.open", wraps=Image.open) as opened:
                first = renderer.device("mouse", size=120, variant="zowie-ec2-dw")
                # Status colors must not recolor a real product's material/branding.
                self.assertIs(first, renderer.device("mouse", size=120, accent="red",
                                                     variant="zowie-ec2-dw"))
                for size in range(80, 120):
                    renderer.device("mouse", size=size, variant="zowie-ec2-dw")
                self.assertLessEqual(len(renderer._devices), 32)
                for size in range(700, 710):
                    renderer.device("mouse", size=size, variant="zowie-ec2-dw")
                opened.assert_called_once()
            self.assertLessEqual(sum(im.width * im.height * 4 for im in renderer._devices.values()),
                                 16 * 1024 * 1024)
            self.assertLessEqual(sum(im.width * im.height * 4 for im in renderer._device_sources.values()),
                                 64 * 1024 * 1024)

    def test_missing_or_corrupt_product_asset_falls_back_without_repeated_io(self):
        with TemporaryDirectory() as directory:
            for corrupt in (False, True):
                with self.subTest(corrupt=corrupt):
                    if corrupt:
                        (Path(directory) / "zowie-ec2-dw.png").write_bytes(b"not a PNG")
                    renderer = GlassRenderer(device_asset_dir=directory)
                    generic = renderer.device("mouse", size=120)
                    with patch("glass_renderer.Image.open", wraps=Image.open) as opened:
                        for _ in range(2):
                            actual = renderer.device("mouse", size=120, variant="zowie-ec2-dw")
                            self.assertIs(actual, generic)
                        opened.assert_called_once()

    def test_product_variant_does_not_override_other_device_kinds_or_unknown_variants(self):
        with patch("glass_renderer.Image.open", side_effect=AssertionError("unexpected asset read")):
            mouse = self.renderer.device("mouse", size=120)
            self.assertIs(mouse, self.renderer.device("mouse", size=120, variant="ec2"))
            self.assertIs(mouse, self.renderer.device("mouse", size=120, variant="../../image"))
            headset = self.renderer.device("headset", size=120)
            self.assertIs(headset, self.renderer.device("headset", size=120, variant="zowie-ec2-dw"))


if __name__ == "__main__":
    unittest.main()
