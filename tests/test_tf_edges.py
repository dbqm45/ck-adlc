"""Przypadki brzegowe przeniesione z testów `tf` (wersja odniesienia 25.48.0), które sprawdziły się tam w prawdziwym
użyciu: `tests/test_install_edges.py` (IE-*) i `tests/test_windows_paths.py`. Numer w nazwie testu wskazuje przypadek
w `tf`; zachowanie jest dopasowane do ck (np. uszkodzony manifest ck odrzuca z instrukcją zamiast zgadywać)."""

import json
import re
import stat
import subprocess
import unittest
from pathlib import Path

from helpers import TempDirMixin, git, leftovers, make_repo, run_ck, status

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ("install", "--yes", "--private", "--adapter", "claude,codex")
MANIFEST = ".ck-adlc/manifest.json"


class InstallEdgesTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def ck(self, *args, cwd=None):
        r = run_ck(*args, cwd=cwd or self.root, home=self.home)
        r.out = r.stdout + r.stderr
        self.assertNotIn("Traceback", r.out)
        return r

    def ok(self, *args, cwd=None):
        r = self.ck(*args, cwd=cwd)
        self.assertEqual(r.returncode, 0, r.out)
        return r

    def touch_managed(self, text="zmiana\n"):
        (self.root / ".claude" / "commands" / "ck.md").write_text(text, encoding="utf-8")

    # IE-1 i IE-9: manifest ucięty przez przerwaną aktualizację albo jego brak po przerwanej instalacji. ck odmawia
    # z instrukcją, a po usunięciu manifestu `install` rozpoznaje swoje pliki po treści: `uninstall` nic nie zostawia.
    def test_ie1_cut_off_manifest_is_refused_and_reinstall_recognises_own_files(self):
        self.ok(*INSTALL)
        m = self.root / MANIFEST
        m.write_text(m.read_text(encoding="utf-8")[:40], encoding="utf-8")
        r = self.ck("update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ck install", r.out)
        m.unlink()
        r = self.ok(*INSTALL)
        self.assertEqual(json.loads(m.read_text(encoding="utf-8"))["adopted"], {})
        self.ok("uninstall")
        self.assertEqual(leftovers(self.root), "")

    def test_ie9_interrupted_install_converges(self):
        self.ok(*INSTALL)
        (self.root / MANIFEST).unlink()
        self.assertIn("bez zmian", self.ok(*INSTALL).out)
        self.ok("uninstall")
        self.assertEqual(leftovers(self.root), "")

    def test_ie9_committed_identical_file_is_still_the_teams(self):
        """Rozpoznanie po treści dotyczy tylko plików poza gitem: plik zespołu w commicie zostaje (A3)."""
        self.ok(*INSTALL)
        skill = ".claude/skills/ck-harness/SKILL.md"
        data = (self.root / skill).read_bytes()
        self.ok("uninstall")
        (self.root / skill).parent.mkdir(parents=True)
        (self.root / skill).write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "skill zespołu")
        self.ok(*INSTALL)
        (self.root / MANIFEST).unlink()
        self.ok(*INSTALL)
        self.ok("uninstall")
        self.assertEqual((self.root / skill).read_bytes(), data)
        self.assertEqual(leftovers(self.root), "")

    # IE-1b: pusty manifest ({}) nie udaje instalacji bez plików.
    def test_ie1b_empty_manifest_is_refused(self):
        self.ok(*INSTALL)
        (self.root / MANIFEST).write_text("{}", encoding="utf-8")
        for cmd in (("update",), INSTALL):
            r = self.ck(*cmd)
            self.assertEqual(r.returncode, 1, r.out)
            self.assertIn("niepełny", r.out)

    # IE-2: lock z konfliktem merge'a: komunikat mówi, co się stało i co zrobić, a `info` nie odsyła do `update`,
    # który też odmówi.
    def test_ie2_lock_with_merge_conflict(self):
        self.ok("install", "--yes", "--shared", "--adapter", "claude")
        lock = self.root / "adlc.lock.json"
        lock.write_text("<<<<<<< HEAD\n" + lock.read_text(encoding="utf-8") + "=======\n{}\n>>>>>>> inna\n",
                        encoding="utf-8")
        for cmd in (("update",), ("info",)):
            r = self.ck(*cmd)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("konflikt merge'a", r.out)
            self.assertIn("git checkout -- adlc.lock.json", r.out)
            self.assertNotIn("uruchom ck update", r.out)

    # IE-3: plik tylko do odczytu (instalacja z udziału tylko do odczytu, ręczny chmod): `update --force` go zastępuje.
    def test_ie3_read_only_managed_file_is_replaced(self):
        self.ok(*INSTALL)
        p = self.root / ".claude" / "commands" / "ck.md"
        want = p.read_bytes()
        p.write_text("moje\n", encoding="utf-8")
        p.chmod(0o444)
        self.ok("update", "--force")
        self.assertEqual(p.read_bytes(), want)
        self.assertTrue(p.stat().st_mode & stat.S_IWUSR)

    # IE-4: ścieżka ze spacjami i polskimi literami.
    def test_ie4_path_with_spaces_and_polish_letters(self):
        root = make_repo(self.base / "Mój katalog", "aplikacja ąę")
        self.ok(*INSTALL, cwd=root)
        self.assertIn("bez problemów", self.ok("info", cwd=root).out)
        self.ok("uninstall", cwd=root)
        self.assertEqual(leftovers(root), "")

    # IE-10: drugi rollback nie cofa dalej niż jest kopia i mówi, że kopii nie ma.
    def test_ie10_second_rollback_without_backup_says_so(self):
        self.ok(*INSTALL)
        self.touch_managed()
        self.ok("update", "--force")
        self.ok("update", "--rollback")
        self.assertEqual((self.root / ".claude/commands/ck.md").read_text(encoding="utf-8"), "zmiana\n")
        r = self.ck("update", "--rollback")
        self.assertEqual(r.returncode, 1)
        self.assertIn("brak kopii", r.out)

    # IE-11: uszkodzona ostatnia kopia: odmowa bez zmian, zamiast cichego powrotu do starszej kopii.
    def test_ie11_damaged_last_backup_is_refused(self):
        self.ok(*INSTALL)
        for i in range(2):
            self.touch_managed(f"zmiana {i}\n")
            self.ok("update", "--force")
        newest = sorted((self.root / ".ck-adlc" / "backup").iterdir())[-1]
        (newest / "backup.json").write_text("{zły", encoding="utf-8")
        before = (self.root / ".claude/commands/ck.md").read_bytes()
        r = self.ck("update", "--rollback")
        self.assertEqual(r.returncode, 1)
        self.assertIn("uszkodzona", r.out)
        self.assertIn(newest.name, r.out)
        self.assertEqual((self.root / ".claude/commands/ck.md").read_bytes(), before)

    # IE-12: zabłąkany plik i obcy katalog w .ck-adlc/backup/ nie psują kopii ani rollbacku.
    def test_ie12_stray_entries_in_backup_dir(self):
        self.ok(*INSTALL)
        backup = self.root / ".ck-adlc" / "backup"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "notatka.txt").write_text("x", encoding="utf-8")
        (backup / "stare").mkdir()
        self.touch_managed()
        self.ok("update", "--force")
        self.ok("update", "--rollback")
        self.ok("uninstall")

    # IE-15: ck w podkatalogu projektu działa na korzeniu repo i nie instaluje drugiej kopii w podkatalogu.
    def test_ie15_subdirectory_uses_repo_root(self):
        sub = self.root / "src"
        sub.mkdir()
        self.ok(*INSTALL)
        line = next(ln for ln in self.ok("info", cwd=sub).out.splitlines() if ln.startswith("repo:"))
        # porównanie po rozwinięciu: Windows podaje katalog tymczasowy w krótkiej formie 8.3 (RUNNER~1)
        self.assertEqual(Path(line.split(":", 1)[1].strip()).resolve(), self.root.resolve())
        self.ok(*INSTALL, cwd=sub)
        self.assertEqual(list(sub.iterdir()), [])

    # Ustawienia narzędzi bez zapisu stanu w manifeście: wpisy ck zdjęte, plik utworzony przez ck usunięty.
    def test_tool_settings_recognised_without_manifest(self):
        settings = self.root / ".claude" / "settings.local.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}), encoding="utf-8")
        self.ok(*INSTALL)
        (self.root / MANIFEST).unlink()
        self.ok(*INSTALL)
        self.ok("uninstall")
        self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), {"permissions": {"allow": ["Bash(ls)"]}})
        self.assertFalse((self.root / ".codex" / "hooks.json").exists())

    # test_install_update C-1..C-4: klon repo z instalacją zespołową (bez manifestu i plików ukrytych) instaluje te same
    # adaptery, nie prosi o commit plików, które już są w gicie, a `uninstall` w klonie nie rusza plików zespołu.
    def test_c1_team_clone_gets_the_same_tools(self):
        self.ok("install", "--yes", "--shared", "--adapter", "claude,codex")
        self.assertEqual(json.loads((self.root / "adlc.config.json").read_text(encoding="utf-8"))["adapters"],
                         ["claude", "codex"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "ck")
        clone = self.base / "klon"
        subprocess.run(["git", "clone", "-q", str(self.root), str(clone)], check=True)
        r = self.ok("install", "--yes", cwd=clone)
        self.assertIn("adaptery: claude, codex", r.out)
        self.assertNotIn("dodaj do commita", r.out)
        self.assertTrue((clone / ".codex" / "hooks.json").is_file())
        self.assertEqual(status(clone), "")
        self.ok("uninstall", cwd=clone)
        self.assertEqual(leftovers(clone), "")

    # test_install_update U-6: brakujący plik ck (usunięty, antywirus) `info` zgłasza, a `update` przywraca.
    def test_u6_missing_file_is_reported_and_restored(self):
        self.ok(*INSTALL)
        p = self.root / ".claude" / "commands" / "ck.md"
        p.unlink()
        self.assertIn("brak: .claude/commands/ck.md", self.ck("info").out)
        self.ok("update")
        self.assertTrue(p.is_file())

    # test_uninstall UN-11: `uninstall` bez instalacji kończy się kodem błędu i wyjaśnieniem.
    def test_un11_uninstall_without_install(self):
        r = self.ck("uninstall")
        self.assertEqual(r.returncode, 1)
        self.assertIn("nie jest zainstalowany", r.out)


    def test_crlf_checkout_with_autocrlf_stays_clean_after_shared_cycle(self):
        """Windows: `core.autocrlf=true`, śledzony CLAUDE.md z CRLF w drzewie. Blok ck idzie w CRLF, a po
        uninstall plik wraca bajt w bajt (regresja z pilotażu na nx-examples)."""
        root = make_repo(self.base, "crlf", {"CLAUDE.md": "# zespół\n\nZasady.\n", ".claude/settings.json": "{}\n"})
        git(root, "config", "core.autocrlf", "true")
        (root / "CLAUDE.md").unlink()
        (root / ".claude" / "settings.json").unlink()
        git(root, "checkout", "--", ".")
        original = (root / "CLAUDE.md").read_bytes()
        self.assertIn(b"\r\n", original)
        r = run_ck("install", "--shared", "--adapter", "claude,codex,gemini,copilot", "--yes", cwd=root, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = (root / "CLAUDE.md").read_bytes()
        self.assertNotIn(b"\n", text.replace(b"\r\n", b""), "mieszane końce linii")
        r = run_ck("uninstall", cwd=root, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((root / "CLAUDE.md").read_bytes(), original)
        self.assertEqual(leftovers(root), "")


class PortabilityTest(unittest.TestCase):
    """`tf` test_windows_paths: ścieżki w postaci POSIX, zapis bajtów zamiast trybu tekstowego (CRLF na Windows),
    brak sygnałów tylko z POSIX, linki symboliczne w testach przez `symlink_or_skip`."""

    def sources(self, folder):
        return {p: p.read_text(encoding="utf-8") for p in sorted((ROOT / folder).rglob("*.py"))
                if "_vendor" not in p.parts}

    def test_paths_are_not_stringified_with_native_separators(self):
        bad = re.compile(r"\bstr\(\s*[\w.()\[\]]*\.relative_to\(")
        self.assertEqual([p.name for p, t in self.sources("src/ck").items() if bad.search(t)], [])

    def test_repo_files_are_written_as_bytes(self):
        # Wyjątki: plik blokady w katalogu gita i pamięć podręczna wydań w ~/.ck-adlc (nie trafiają do repo).
        allowed = {"lifecycle.py": 1, "selfver.py": 1}
        text_writes = re.compile(r"\.write_text\(|open\([^)]*[\"']w[\"']|fdopen\([^)]*[\"']w[\"']")
        found = {p.name: len(text_writes.findall(t)) for p, t in self.sources("src/ck").items()}
        self.assertEqual({k: v for k, v in found.items() if v and v != allowed.get(k)}, {})

    def test_no_posix_only_signals(self):
        posix = re.compile(r"\bsignal\.SIG(?:KILL|HUP|PIPE|ALRM|USR1|USR2|CHLD|QUIT|STOP|CONT|TSTP)\b")
        found = [p.name for folder in ("src/ck", "scripts") for p, t in self.sources(folder).items() if posix.search(t)]
        self.assertEqual(found, [])

    def test_tests_link_through_symlink_or_skip(self):
        raw = re.compile(r"\.symlink_to\(|\bos\.symlink\(")
        found = [p.name for p, t in self.sources("tests").items() if raw.search(t) and p.name != "helpers.py"]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
