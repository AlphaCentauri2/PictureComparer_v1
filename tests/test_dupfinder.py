"""Tests fuer Suchlogik und Verschiebefunktion (ohne GUI)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dupfinder.scanner import (
    MODE_FILE,
    MODE_PHASH,
    MODE_PIXEL,
    find_duplicates,
    iter_image_files,
    move_files,
    unique_destination,
)


def scene_image() -> Image.Image:
    """Fotoähnliches Testbild mit Verlauf und Strukturen."""
    from PIL import ImageDraw
    image = Image.new("RGB", (320, 240))
    draw = ImageDraw.Draw(image)
    for y in range(240):
        draw.line([(0, y), (320, y)], fill=(100 + y // 3, 160 + y // 4, 230 - y // 5))
    draw.ellipse([240, 30, 290, 80], fill=(255, 240, 180))
    draw.polygon([(0, 240), (100, 110), (200, 240)], fill=(90, 110, 90))
    draw.polygon([(120, 240), (230, 130), (320, 240)], fill=(70, 90, 70))
    draw.rectangle([30, 180, 90, 240], fill=(180, 60, 60))
    return image


def noise_image(width=64, height=48, seed=42) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (height, width, 3), dtype=np.uint8), "RGB")


class DuplicateFinderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "bilder"
        self.sub = self.root / "unterordner"
        self.sub.mkdir(parents=True)
        self.base = scene_image()
        self.base.save(self.root / "original.png")
        shutil.copy(self.root / "original.png", self.sub / "kopie.png")
        # Gleiche Pixel, andere Dateibytes (andere Metadaten/Kompression)
        self.base.save(self.root / "metadaten.png", pnginfo=None, optimize=True)
        self.base.save(self.root / "stark_komprimiert.jpg", quality=25)
        self.base.resize((160, 120)).save(self.root / "verkleinert.png")
        noise_image().save(self.root / "anderes_bild.png")
        (self.root / "kaputt.jpg").write_bytes(b"kein echtes bild")
        (self.root / "notiz.txt").write_text("keine Bilddatei")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def names(self, groups):
        return sorted({info.path.name for group in groups for info in group.items})

    def test_iter_image_files_filtert_und_rekursion(self) -> None:
        flat = iter_image_files(self.root, recursive=False)
        self.assertNotIn(self.sub / "kopie.png", flat)
        self.assertNotIn(self.root / "notiz.txt", flat)
        recursive = iter_image_files(self.root, recursive=True)
        self.assertIn(self.sub / "kopie.png", recursive)
        self.assertEqual(len(recursive), 7)

    def test_modus_datei_findet_nur_byteidentische(self) -> None:
        groups, errors = find_duplicates(self.root, True, MODE_FILE)
        self.assertEqual(self.names(groups), ["kopie.png", "original.png"])
        self.assertEqual([info.path.name for info in errors], ["kaputt.jpg"])

    def test_modus_pixel_ignore_metadaten(self) -> None:
        groups, _errors = find_duplicates(self.root, True, MODE_PIXEL)
        self.assertEqual(self.names(groups),
                         ["kopie.png", "metadaten.png", "original.png"])

    def test_modus_phash_findet_aehnliche(self) -> None:
        groups, _errors = find_duplicates(self.root, True, MODE_PHASH, threshold=10)
        self.assertEqual(len(groups), 1)
        self.assertEqual(self.names(groups), [
            "kopie.png", "metadaten.png", "original.png",
            "stark_komprimiert.jpg", "verkleinert.png",
        ])
        self.assertNotIn("anderes_bild.png", self.names(groups))

    def test_modus_phash_strenger_schwellwert(self) -> None:
        groups, _errors = find_duplicates(self.root, True, MODE_PHASH, threshold=0)
        names = self.names(groups)
        self.assertIn("original.png", names)
        self.assertNotIn("verkleinert.png", names)
        self.assertNotIn("anderes_bild.png", names)

    def test_verschieben_mit_struktur_und_namenskonflikt(self) -> None:
        dest = Path(self.temp.name) / "duplikate"
        dest.mkdir()
        (dest / "unterordner").mkdir()
        (dest / "unterordner" / "kopie.png").write_bytes(b"schon vorhanden")
        moved, errors = move_files(
            [self.sub / "kopie.png", self.root / "original.png"],
            self.root, dest, preserve_structure=True)
        self.assertEqual(errors, [])
        self.assertEqual(len(moved), 2)
        self.assertFalse((self.sub / "kopie.png").exists())
        self.assertTrue((dest / "original.png").exists())
        self.assertTrue((dest / "unterordner" / "kopie_dup1.png").exists())
        self.assertEqual((dest / "unterordner" / "kopie.png").read_bytes(),
                         b"schon vorhanden")

    def test_verschieben_flach_ohne_struktur(self) -> None:
        dest = Path(self.temp.name) / "flach"
        moved, errors = move_files([self.sub / "kopie.png"], self.root, dest,
                                   preserve_structure=False)
        self.assertEqual(errors, [])
        self.assertEqual(moved[0][1], dest / "kopie.png")

    def test_unique_destination(self) -> None:
        target = Path(self.temp.name) / "bild.png"
        target.write_bytes(b"a")
        self.assertEqual(unique_destination(target).name, "bild_dup1.png")


if __name__ == "__main__":
    unittest.main()
