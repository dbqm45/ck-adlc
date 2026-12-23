import unittest

from ck import blocks
from ck.blocks import EX_BEGIN, EX_END, MD_BEGIN, MD_END, NOTE, NOTE_OLD


class BlocksTest(unittest.TestCase):
    def roundtrip(self, text):
        new, added = blocks.put(text, MD_BEGIN, MD_END, "content")
        self.assertIn("content", new)
        self.assertEqual(blocks.body(new, MD_BEGIN, MD_END), "content")
        self.assertEqual(blocks.drop(new, MD_BEGIN, MD_END, added), text)

    def test_put_drop_restores_file_byte_for_byte(self):
        for text in ("", "# x\n", "# x", "# x\n\n", "a\n\n\nb\n"):
            with self.subTest(text=text):
                self.roundtrip(text)

    def test_replace_keeps_surrounding_text(self):
        text = f"before\n{MD_BEGIN}\nold\n{MD_END}\nafter\n"
        new, _ = blocks.put(text, MD_BEGIN, MD_END, "new")
        self.assertEqual(new, f"before\n{MD_BEGIN}\nnew\n{MD_END}\nafter\n")
        self.assertEqual(blocks.drop(new, MD_BEGIN, MD_END), "before\nafter\n")

    def test_begin_without_end_is_refused(self):
        with self.assertRaises(blocks.BlockError):
            blocks.put(f"x\n{MD_BEGIN}\nhuman\n", MD_BEGIN, MD_END, "y")

    def test_marker_of_an_older_ck_is_replaced_and_removed(self):
        for begin in (EX_BEGIN, f"# ck-adlc:begin worktree x {NOTE}"):
            old = f"a\n\n{begin.replace(NOTE, NOTE_OLD)}\nx\n{EX_END}\n"
            with self.subTest(begin=begin):
                new, _ = blocks.put(old, begin, EX_END, "y")
                self.assertEqual(new, f"a\n\n{begin}\ny\n{EX_END}\n")
                self.assertEqual(blocks.body(old, begin, EX_END), "x")
                self.assertEqual(blocks.drop(old, begin, EX_END), "a\n")


if __name__ == "__main__":
    unittest.main()
