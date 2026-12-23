import unittest

from ck import formats


class FrontmatterTest(unittest.TestCase):
    def test_skill_frontmatter(self):
        meta, body = formats.split_frontmatter(
            "---\nname: ck-hello\ndescription: Use when…\ndisable-model-invocation: true\n"
            "metadata:\n  keywords: \"a, b\"\n---\n# Content\n")
        self.assertEqual(meta["name"], "ck-hello")
        self.assertIs(meta["disable-model-invocation"], True)
        self.assertEqual(meta["metadata"]["keywords"], "a, b")
        self.assertEqual(body, "# Content\n")

    def test_crlf_and_bom(self):
        meta, body = formats.split_frontmatter("\ufeff---\r\nname: x\r\n---\r\ntext\r\n")
        self.assertEqual(meta, {"name": "x"})
        self.assertEqual(body, "text\n")

    def test_no_frontmatter(self):
        self.assertEqual(formats.split_frontmatter("# only content\n"), ({}, "# only content\n"))

    def test_empty_frontmatter(self):
        self.assertEqual(formats.split_frontmatter("---\n---\ncontent"), ({}, "content"))

    def test_dashes_inside_value_do_not_close(self):
        meta, body = formats.split_frontmatter("---\nname: x\nnote: \"---a\"\n---\nb")
        self.assertEqual(meta["note"], "---a")
        self.assertEqual(body, "b")

    def test_unclosed_is_error(self):
        with self.assertRaises(formats.FormatError):
            formats.split_frontmatter("---\nname: x\n")

    def test_non_mapping_is_error(self):
        with self.assertRaises(formats.FormatError):
            formats.split_frontmatter("---\n- a\n- b\n---\n")

    def test_safe_load_rejects_python_objects(self):
        with self.assertRaises(formats.FormatError):
            formats.load_yaml("!!python/object/apply:os.system ['echo x']")


class TomlTest(unittest.TestCase):
    def test_codex_config(self):
        data = formats.load_toml(
            '[projects."/home/a/repo"]\ntrust_level = "trusted"\n\n'
            '[hooks.state."pre:Bash:ck"]\ntrusted_hash = "abc"\n')
        self.assertEqual(data["projects"]["/home/a/repo"]["trust_level"], "trusted")
        self.assertEqual(data["hooks"]["state"]["pre:Bash:ck"]["trusted_hash"], "abc")

    def test_vendored_tomli_parses_too(self):
        from ck._vendor import tomli
        self.assertEqual(tomli.loads("a = 1"), {"a": 1})

    def test_invalid(self):
        with self.assertRaises(formats.FormatError):
            formats.load_toml("a = ")


if __name__ == "__main__":
    unittest.main()
