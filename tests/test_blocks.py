import unittest

from ck import blocks
from ck.blocks import MD_BEGIN, MD_END


class BlocksTest(unittest.TestCase):
    def roundtrip(self, text):
        new, added = blocks.put(text, MD_BEGIN, MD_END, "treść")
        self.assertIn("treść", new)
        self.assertEqual(blocks.body(new, MD_BEGIN, MD_END), "treść")
        self.assertEqual(blocks.drop(new, MD_BEGIN, MD_END, added), text)

    def test_put_drop_restores_file_byte_for_byte(self):
        for text in ("", "# x\n", "# x", "# x\n\n", "a\n\n\nb\n"):
            with self.subTest(text=text):
                self.roundtrip(text)

    def test_replace_keeps_surrounding_text(self):
        text = f"przed\n{MD_BEGIN}\nstare\n{MD_END}\npo\n"
        new, _ = blocks.put(text, MD_BEGIN, MD_END, "nowe")
        self.assertEqual(new, f"przed\n{MD_BEGIN}\nnowe\n{MD_END}\npo\n")
        self.assertEqual(blocks.drop(new, MD_BEGIN, MD_END), "przed\npo\n")

    def test_begin_without_end_is_refused(self):
        with self.assertRaises(blocks.BlockError):
            blocks.put(f"x\n{MD_BEGIN}\nczłowiek\n", MD_BEGIN, MD_END, "y")


if __name__ == "__main__":
    unittest.main()
