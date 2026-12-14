import unittest

from usb_toolkit import catalog
from usb_toolkit.resolvers import basename_of
from usb_toolkit.util import natural_key, parse_single, parse_sums


class SumsTests(unittest.TestCase):
    def test_gnu(self):
        h = "a" * 64
        self.assertEqual(parse_sums(f"{h}  other.iso\n{'b' * 64} *x.iso\n", "x.iso"), "b" * 64)

    def test_bsd(self):
        h = "c" * 64
        self.assertEqual(parse_sums(f"SHA256 (Fedora.iso) = {h}\n", "Fedora.iso"), h)

    def test_missing(self):
        self.assertIsNone(parse_sums("nothing here", "x.iso"))

    def test_single(self):
        self.assertEqual(parse_single("D" * 64 + "  file"), "d" * 64)


class MiscTests(unittest.TestCase):
    def test_natural_key_prefers_point_release(self):
        names = ["24.04/", "24.04.3/", "24.04.10/", "22.04.5/"]
        self.assertEqual(max(names, key=natural_key), "24.04.10/")

    def test_basename_sourceforge(self):
        self.assertEqual(basename_of("https://sf.net/p/x/files/a/b.iso/download"), "b.iso")


class CatalogTests(unittest.TestCase):
    def test_catalog_valid_and_tiers_nested(self):
        items = catalog.load()
        sizes = [len(catalog.select(items, p)) for p in ("minimal", "standard", "full")]
        self.assertTrue(sizes[0] < sizes[1] < sizes[2] == len(items))

    def test_only_unknown_id(self):
        with self.assertRaises(ValueError):
            catalog.select(catalog.load(), only=["nope"])


if __name__ == "__main__":
    unittest.main()
