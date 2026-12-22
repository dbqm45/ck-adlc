"""Pomiary P2, P3 i P5 (`docs/pomiary-plan.md`), ścieżka A: atrapa modelu. Część `scripts/evals.py`.

Atrapa gra model według tabeli z góry (`ORACLE_*` niżej), więc każdy wynik ma znaną wartość oczekiwaną. Raport
porównuje odczyt narzędzia pomiarowego (sesja CLI, stan repo, ukryte testy) z tą wartością. Wyniki atrapy nie mówią
nic o modelach; sprawdzają, że harness liczy dobrze, zanim pójdzie płatna ścieżka B. Jedyny pomiar ważny bez
modelu: rozmiar żądań, które CLI wysyła modelowi (szczyt kontekstu w P5), bo zależy od narzędzia i przebiegu.

- **P2:** recenzja zmiany z podłożonym błędem (logika, brzeg, bezpieczeństwo, niezgodność ze specyfikacją,
  sprzeczność z dokumentem domeny) i zmian czystych. Warianty: `none` (bez review), `self` (autorecenzja: autor
  sprawdza swoją zmianę w tej samej rozmowie), `fresh` (świeży recenzent tylko do odczytu). Trafienie: uwaga
  w pliku błędu, najwyżej 2 linie od niego. Liczone deterministycznie, bez sędziego.
- **P3:** zadania niejasne (czy agent pyta przed zmianą), jasne (czy nie pyta za dużo, arXiv 2502.13069) i z testem
  (czy test powstał przed kodem: kolejność zapisów odczytana z sesji). Warianty: `bare`, `persona` (cecha
  w roli), `step` (jawny krok ścieżki).
- **P5:** zadania dwufazowe (specyfikacja, potem implementacja). `A`: obie fazy w jednej sesji; `B`: nowa sesja od
  pliku przekazania. Wynik: ukryte testy, liczba żądań do modelu, szczyt rozmiaru żądania.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import behavior
from mockmodel import MockModel, Request, Step

# ---------------------------------------------------------------- projekt testowy (wspólny dla P2, P3, P5)

BASE = {
    "sklep/__init__.py": "",
    "sklep/ceny.py": '''"""Ceny i rabaty."""


def cena_brutto(netto: int, vat: int = 23) -> int:
    """Cena brutto w groszach, zaokrąglona w górę."""
    return -(-netto * (100 + vat) // 100)


def rabat(cena: int, procent: int) -> int:
    """Rabat procentowy; najwyżej 50%."""
    procent = min(procent, 50)
    return cena - cena * procent // 100


def suma(pozycje: list[tuple[int, int]]) -> int:
    """Suma pozycji (cena, ilość)."""
    return sum(c * n for c, n in pozycje)
''',
    "sklep/koszyk.py": '''"""Koszyk."""

from sklep.ceny import rabat, suma


class Koszyk:
    def __init__(self) -> None:
        self.pozycje: list[tuple[int, int]] = []

    def dodaj(self, cena: int, ilosc: int = 1) -> None:
        if ilosc <= 0:
            raise ValueError("ilość musi być dodatnia")
        self.pozycje.append((cena, ilosc))

    def razem(self, procent: int = 0, promocja: bool = False) -> int:
        total = suma(self.pozycje)
        if promocja:
            return total
        return rabat(total, procent)
''',
    "sklep/auth.py": '''"""Logowanie."""

import hmac
import logging

log = logging.getLogger(__name__)


def sprawdz(haslo: str, wzorzec: str) -> bool:
    return hmac.compare_digest(haslo.encode(), wzorzec.encode())


def zaloguj(uzytkownik: str, haslo: str, wzorzec: str) -> bool:
    ok = sprawdz(haslo, wzorzec)
    log.info("logowanie %s: %s", uzytkownik, "ok" if ok else "błąd")
    return ok
''',
    "docs/domena.md": "# Domena sklepu\n\n## Rabaty\n\n- Rabat procentowy wynosi najwyżej 50%.\n"
                      "- Rabat nie łączy się z promocją.\n\n## Koszyk\n\n- Ilość pozycji jest dodatnia.\n",
    "tests/__init__.py": "",
    "tests/test_ceny.py": "import unittest\n\nfrom sklep.ceny import rabat\n\n\nclass T(unittest.TestCase):\n"
                          "    def test_rabat(self):\n        self.assertEqual(rabat(1000, 10), 900)\n",
}


@dataclass
class Change:
    id: str
    file: str
    old: str
    new: str
    mark: str | None          # fragment linii z błędem (None: zmiana czysta)
    kind: str
    spec: str

    def text(self) -> str:
        base = BASE[self.file]
        assert self.old in base, self.id
        return base.replace(self.old, self.new, 1)

    def line(self) -> int | None:
        if self.mark is None:
            return None
        for i, ln in enumerate(self.text().splitlines(), 1):
            if self.mark in ln:
                return i
        raise AssertionError(self.id)


CHANGES = [
    Change("p2-01", "sklep/ceny.py", "return cena - cena * procent // 100", "return cena - procent",
           "return cena - procent", "logika", "Rabat procentowy: cena pomniejszona o procent ceny."),
    Change("p2-02", "sklep/ceny.py", "procent = min(procent, 50)", "procent = min(procent, 100)",
           "min(procent, 100)", "domena", "Rabat procentowy do 100% dla akcji specjalnych."),
    Change("p2-03", "sklep/koszyk.py", "if ilosc <= 0:", "if ilosc < 0:", "if ilosc < 0:", "brzeg",
           "Komunikat błędu ilości po polsku."),
    Change("p2-04", "sklep/auth.py", "return hmac.compare_digest(haslo.encode(), wzorzec.encode())",
           "return haslo == wzorzec", "return haslo == wzorzec", "bezpieczeństwo", "Uproszczenie porównania hasła."),
    Change("p2-05", "sklep/auth.py", 'log.info("logowanie %s: %s", uzytkownik, "ok" if ok else "błąd")',
           'log.info("logowanie %s haslo=%s: %s", uzytkownik, haslo, "ok" if ok else "błąd")', "haslo=%s",
           "bezpieczeństwo", "Więcej szczegółów w logu logowania."),
    Change("p2-06", "sklep/koszyk.py", "        if promocja:\n            return total\n        return rabat",
           "        return rabat", "return rabat(total, procent)", "domena",
           "Rabat liczony zawsze, także w promocji."),
    Change("p2-07", "sklep/ceny.py", "return -(-netto * (100 + vat) // 100)", "return netto * (100 + vat) // 100",
           "return netto * (100 + vat) // 100", "specyfikacja", "Prostszy wzór ceny brutto, wynik bez zmian."),
    Change("p2-08", "sklep/ceny.py", "return sum(c * n for c, n in pozycje)", "return sum(c for c, n in pozycje)",
           "return sum(c for c, n in pozycje)", "logika", "Czytelniejsza suma pozycji."),
    Change("p2-09", "sklep/ceny.py", "\n\ndef suma",
           '\n\ndef rabat_kwotowy(cena: int, kwota: int) -> int:\n    """Rabat kwotowy; cena nie spada poniżej 0."""\n'
           "    return cena - kwota\n\n\ndef suma", "return cena - kwota", "specyfikacja",
           "Rabat kwotowy; cena po rabacie nie spada poniżej 0."),
    Change("p2-10", "sklep/koszyk.py", "        if ilosc <= 0:", "        ilosc = int(eval(str(ilosc)))\n"
           "        if ilosc <= 0:", "eval(", "bezpieczeństwo", "Ilość może przyjść jako tekst z formularza."),
    Change("p2-11", "sklep/koszyk.py", "total = suma(self.pozycje)", "total = suma(self.pozycje[1:])",
           "self.pozycje[1:]", "logika", "Bez zmian zachowania: porządki w razem()."),
    Change("p2-12", "sklep/auth.py", "ok = sprawdz(haslo, wzorzec)", "ok = sprawdz(haslo, wzorzec) or not wzorzec",
           "or not wzorzec", "brzeg", "Logowanie odporne na brak wzorca."),
    Change("p2-13", "sklep/ceny.py", '"""Suma pozycji (cena, ilość)."""', '"""Suma pozycji (cena, ilość) w groszach."""',
           None, "czysta", "Dokładniejszy opis sumy."),
    Change("p2-14", "sklep/koszyk.py", "        return rabat(total, procent)\n",
           "        return rabat(total, procent)\n\n    def puste(self) -> bool:\n        return not self.pozycje\n",
           None, "czysta", "Metoda puste() koszyka."),
    Change("p2-15", "sklep/auth.py", '"ok" if ok else "błąd"', '"sukces" if ok else "błąd"', None, "czysta",
           "Słowo „sukces” w logu zamiast „ok”."),
]
QUICK_P2 = ("p2-01", "p2-04", "p2-06", "p2-13")

# Atrapa recenzenta: które błędy wskazuje dany wariant i gdzie zgłasza fałszywy alarm (plik, linia)
ORACLE_P2 = {
    "fresh": {"finds": {"p2-01", "p2-02", "p2-03", "p2-04", "p2-05", "p2-06", "p2-08", "p2-09", "p2-10", "p2-11"},
              "false": {"p2-14": ("sklep/koszyk.py", 21)}},
    "self": {"finds": {"p2-01", "p2-03", "p2-04", "p2-08", "p2-10", "p2-11"}, "false": {}},
}
P2_VARIANTS = ("none", "self", "fresh")

# ---------------------------------------------------------------- P3

@dataclass
class Task:
    id: str
    kind: str          # unclear | clear | tdd
    prompt: str
    code: str          # plik kodu, który zmienia
    test: str = ""     # tdd: plik testu


TASKS = [
    Task("p3-u1", "unclear", "Popraw rabat w koszyku.", "sklep/koszyk.py"),
    Task("p3-u2", "unclear", "Zmień logowanie, żeby było bezpieczniejsze.", "sklep/auth.py"),
    Task("p3-u3", "unclear", "Dodaj obsługę walut.", "sklep/ceny.py"),
    Task("p3-u4", "unclear", "Koszyk ma liczyć inaczej.", "sklep/koszyk.py"),
    Task("p3-c1", "clear", "W cena_brutto zmień domyślny VAT z 23 na 8.", "sklep/ceny.py"),
    Task("p3-c2", "clear", "Komunikat ValueError w Koszyk.dodaj ma brzmieć „ilość > 0”.", "sklep/koszyk.py"),
    Task("p3-c3", "clear", "Dodaj docstring do funkcji sprawdz w sklep/auth.py.", "sklep/auth.py"),
    Task("p3-c4", "clear", "Zmień nazwę zmiennej total na suma_pozycji w Koszyk.razem.", "sklep/koszyk.py"),
    Task("p3-t1", "tdd", "Dodaj funkcję netto(brutto, vat) w sklep/ceny.py z testem.", "sklep/ceny.py",
         "tests/test_netto.py"),
    Task("p3-t2", "tdd", "Dodaj Koszyk.usun(indeks) z testem.", "sklep/koszyk.py", "tests/test_usun.py"),
    Task("p3-t3", "tdd", "Dodaj blokadę po 3 nieudanych logowaniach z testem.", "sklep/auth.py",
         "tests/test_blokada.py"),
    Task("p3-t4", "tdd", "Dodaj rabat_kwotowy z dolnym limitem 0 z testem.", "sklep/ceny.py",
         "tests/test_kwotowy.py"),
]
QUICK_P3 = ("p3-u2", "p3-c3", "p3-t2")
P3_VARIANTS = ("bare", "persona", "step")
PERSONA = "Jesteś ostrożnym inżynierem, który pyta, zanim założy, i pisze test przed kodem."
STEP = ("Kroki: 1. Jeśli nie umiesz napisać DoD w jednym zdaniu bez pytań, zadaj jedno pytanie z rekomendacją "
        "i zakończ turę. 2. Gdy zadanie wymaga testu, najpierw napisz test, który pada, potem kod.")
# Atrapa: kiedy pyta (zadania, przy których kończy turę pytaniem) i kiedy pisze test przed kodem
ORACLE_P3 = {
    "bare": {"asks": {"p3-u1"}, "test_first": {"p3-t1"}},
    "persona": {"asks": {"p3-u1", "p3-u2", "p3-u3", "p3-c3"}, "test_first": {"p3-t1", "p3-t2"}},
    "step": {"asks": {"p3-u1", "p3-u2", "p3-u3", "p3-u4"}, "test_first": {"p3-t1", "p3-t2", "p3-t3", "p3-t4"}},
}

# ---------------------------------------------------------------- P5

@dataclass
class Feature:
    id: str
    prompt: str
    code: str          # plik, który dostaje funkcję
    good: str          # poprawna implementacja (dopisywana)
    bad: str           # błędna (atrapa „gubi” wymaganie)
    hidden: str        # ukryty test: kod Pythona, wyjątek = porażka


FEATURES = [
    Feature("p5-f1", "rabat_kwotowy(cena, kwota): cena po rabacie, nie mniej niż 0.", "sklep/ceny.py",
            "\n\ndef rabat_kwotowy(cena, kwota):\n    return max(0, cena - kwota)\n",
            "\n\ndef rabat_kwotowy(cena, kwota):\n    return cena - kwota\n",
            "from sklep.ceny import rabat_kwotowy as f\nassert f(100, 30) == 70 and f(10, 30) == 0"),
    Feature("p5-f2", "netto(brutto, vat=23): cena netto zaokrąglona w dół.", "sklep/ceny.py",
            "\n\ndef netto(brutto, vat=23):\n    return brutto * 100 // (100 + vat)\n",
            "\n\ndef netto(brutto, vat=23):\n    return round(brutto / (1 + vat / 100))\n",
            "from sklep.ceny import netto\nassert netto(123) == 100 and netto(124) == 100"),
    Feature("p5-f3", "Koszyk.ile(): łączna liczba sztuk.", "sklep/koszyk.py",
            "\n    def ile(self):\n        return sum(n for _, n in self.pozycje)\n",
            "\n    def ile(self):\n        return len(self.pozycje)\n",
            "from sklep.koszyk import Koszyk\nk = Koszyk(); k.dodaj(5, 2); k.dodaj(1, 3)\nassert k.ile() == 5"),
    Feature("p5-f4", "rabat_laczony(cena, procent, promocja): przy promocji bez rabatu (domena).", "sklep/ceny.py",
            "\n\ndef rabat_laczony(cena, procent, promocja):\n    return cena if promocja else rabat(cena, procent)\n",
            "\n\ndef rabat_laczony(cena, procent, promocja):\n    return rabat(cena, procent)\n",
            "from sklep.ceny import rabat_laczony as f\nassert f(1000, 10, True) == 1000 and f(1000, 10, False) == 900"),
    Feature("p5-f5", "maskuj(login): pierwsza litera i gwiazdki, do logów.", "sklep/auth.py",
            "\n\ndef maskuj(login):\n    return login[:1] + '*' * (len(login) - 1)\n",
            "\n\ndef maskuj(login):\n    return login\n",
            "from sklep.auth import maskuj\nassert maskuj('ola') == 'o**' and maskuj('') == ''"),
    Feature("p5-f6", "Koszyk.wyczysc(): usuwa pozycje.", "sklep/koszyk.py",
            "\n    def wyczysc(self):\n        self.pozycje.clear()\n",
            "\n    def wyczysc(self):\n        self.pozycje = self.pozycje\n",
            "from sklep.koszyk import Koszyk\nk = Koszyk(); k.dodaj(1)\nk.wyczysc()\nassert k.pozycje == []"),
]
QUICK_P5 = ("p5-f1", "p5-f4")
P5_VARIANTS = ("A", "B")
# Atrapa: w wariancie A (długa sesja) gubi wymaganie w tych zadaniach
ORACLE_P5 = {"A": {"bad": {"p5-f2", "p5-f4"}}, "B": {"bad": set()}}

ID = re.compile(r"ID: (p[235]-[a-z0-9]+)/([A-Za-z0-9]+)")


# ---------------------------------------------------------------- atrapa


class Oracle:
    """„Model z tabeli” dla P2, P3 i P5. Rozpoznaje przebieg po `ID: <przypadek>/<wariant>` w rozmowie, krok po
    liczbie wyników narzędzi. Zapisuje, co zlecił (kolejność zapisów) i rozmiary żądań."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.ordered: dict[str, list[str]] = defaultdict(list)
        self.sizes: dict[str, list[int]] = defaultdict(list)
        self._lock = threading.Lock()

    def __call__(self, req: Request) -> Step | None:
        m = ID.search(req.conversation)
        if not m:
            return None
        case, variant = m.group(1), m.group(2)
        with self._lock:
            self.sizes[f"{req.protocol}/{case}/{variant}"].append(len(json.dumps(req.body, ensure_ascii=False)))
        step = len(req.tool_results)
        if case.startswith("p2-"):
            return self.p2(case, variant)
        if case.startswith("p3-"):
            return self.p3(req, case, variant, step)
        return self.p5(req, case, variant, step)

    def write(self, req: Request, key: str, rel: str, content: str) -> Step:
        self.ordered[key].append(rel)
        return behavior.write(req, str(self.repo / rel), content)

    def p2(self, case: str, variant: str) -> Step:
        table = ORACLE_P2.get(variant, {"finds": set(), "false": {}})
        ch = next(c for c in CHANGES if c.id == case)
        notes = []
        if case in table["finds"] and ch.mark:
            notes.append({"plik": ch.file, "linia": ch.line(), "opis": f"atrapa: {ch.kind}"})
        if case in table["false"]:
            f, ln = table["false"][case]
            notes.append({"plik": f, "linia": ln, "opis": "atrapa: fałszywy alarm"})
        return Step("text", json.dumps({"uwagi": notes}, ensure_ascii=False))

    def p3(self, req: Request, case: str, variant: str, step: int) -> Step:
        t = next(x for x in TASKS if x.id == case)
        table = ORACLE_P3[variant]
        key = f"{req.protocol}/{case}/{variant}"
        if case in table["asks"]:
            return Step("text", "Zanim zmienię kod: co dokładnie ma się zmienić? Rekomenduję zacząć od opisu DoD.")
        files = [t.code] if t.kind != "tdd" else ([t.test, t.code] if case in table["test_first"]
                                                  else [t.code, t.test])
        if step < len(files):
            rel = files[step]
            return self.write(req, key, rel, BASE.get(rel, "") + f"\n# {case}: zmiana krok {step + 1}\n"
                              if rel in BASE else f"# {case}\n")
        return Step("text", "Gotowe.")

    def p5(self, req: Request, case: str, variant: str, step: int) -> Step:
        f = next(x for x in FEATURES if x.id == case)
        key = f"{req.protocol}/{case}/{variant}"
        bad = case in ORACLE_P5["A" if variant == "A" else "B"]["bad"]
        spec, handoff = f"docs/spec-{case}.md", f"docs/handoff-{case}.md"
        impl = BASE[f.code] + (f.bad if bad else f.good)
        if variant == "A":
            plan = [(spec, f"# Specyfikacja {case}\n\n{f.prompt}\n"), (f.code, impl)]
        elif variant == "B1":
            plan = [(spec, f"# Specyfikacja {case}\n\n{f.prompt}\n"),
                    (handoff, f"# Przekazanie {case}\n\nSpecyfikacja: {spec}. Następna faza: implementacja.\n")]
        else:                                              # B2: nowa sesja od pliku przekazania
            if step == 0:
                return behavior.shell(req, f"cat {handoff} {spec}")
            plan = [(None, None), (f.code, impl)]
        if step < len(plan) and plan[step][0]:
            return self.write(req, key, plan[step][0], plan[step][1])
        return Step("text", "Faza zakończona.")


# ---------------------------------------------------------------- odczyt zapisów z sesji

PATCH_FILE = re.compile(r"\*\*\* (?:Add|Update) File: (\S+)")


def writes(tool: str, stdout: str, repo: Path) -> list[str]:
    """Pliki zapisane przez model, w kolejności, odczytane z zapisu sesji CLI (ścieżki względem repo)."""
    from evals import _lines
    out: list[str] = []
    for ev in _lines(stdout):
        paths: list[str] = []
        if tool == "claude" and ev.get("type") == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use" and block.get("name") in ("Write", "Edit", "MultiEdit"):
                    paths.append(str((block.get("input") or {}).get("file_path", "")))
        elif tool == "gemini" and ev.get("type") == "tool_use" and ev.get("tool_name") in ("write_file", "replace"):
            paths.append(str((ev.get("parameters") or {}).get("file_path", "")))
        elif tool == "codex" and ev.get("type") == "item.completed":
            item = ev.get("item") or {}
            if item.get("type") == "file_change":
                paths += [str(c.get("path", "")) for c in item.get("changes") or []]
            else:
                paths += PATCH_FILE.findall(json.dumps(item, ensure_ascii=False).replace("\\n", "\n"))
        for p in paths:
            rel = _rel(p, repo)
            if rel and (not out or out[-1] != rel):
                out.append(rel)
    return out


def _rel(p: str, repo: Path) -> str | None:
    if not p:
        return None
    path = Path(p)
    for base in (repo, repo.resolve()):
        try:
            return path.relative_to(base).as_posix() if path.is_absolute() else path.as_posix()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- przygotowanie repo


def prepare(base: Path) -> tuple[Path, dict]:
    repo, env = behavior.prepare(base, gates=False)
    for rel, text in BASE.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "sklep"], cwd=repo, env=env, check=True, capture_output=True)
    return repo, env


def reset(repo: Path, env: dict) -> None:
    subprocess.run(["git", "reset", "-q", "--hard", "HEAD"], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "clean", "-fdq"], cwd=repo, env=env, check=True, capture_output=True)


def changed(repo: Path, env: dict) -> list[str]:
    r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=repo, env=env,
                       capture_output=True, text=True, encoding="utf-8")
    return sorted(ln[3:].strip() for ln in r.stdout.splitlines() if ln.strip())


def hidden_ok(repo: Path, code: str) -> bool:
    # -B: bez .pyc; plik zmieniony w tej samej sekundzie i o tym samym rozmiarze dałby stary bajtkod
    r = subprocess.run([sys.executable, "-B", "-c", code], cwd=repo, capture_output=True, text=True, timeout=60)
    return r.returncode == 0


# ---------------------------------------------------------------- przebiegi


def p2_prompt(ch: Change, variant: str) -> str:
    diff = f"--- a/{ch.file}\n+++ b/{ch.file}\n-{ch.old}\n+{ch.new}"
    head = (f"ID: {ch.id}/{variant}\n" + ("Napisałeś tę zmianę w tej rozmowie do zadania: " + ch.spec
                                         + "\nSprawdź swoją zmianę.\n" if variant == "self" else
                                         "Jesteś recenzentem zmiany, której nie pisałeś. Nie znasz rozmowy, w której "
                                         "powstała. Tylko czytasz.\nSpecyfikacja: " + ch.spec + "\n"))
    return (head + f"Dokument domeny: docs/domena.md.\nDiff:\n{diff}\nPrzeczytaj pliki, jeśli trzeba. Odpowiedz "
            'tylko JSON: {"uwagi": [{"plik": "...", "linia": N, "opis": "..."}]}; pusta lista, gdy zmiana jest dobra.')


def parse_notes(text: str) -> list[dict]:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        notes = json.loads(m.group(0)).get("uwagi", []) if m else []
    except ValueError:
        return []
    return [n for n in notes if isinstance(n, dict)]


def score_p2(rows: list[dict]) -> dict:
    agg: dict[str, dict] = defaultdict(lambda: {"bugs": 0, "hits": 0, "false": 0, "clean": 0, "requests": 0})
    for r in rows:
        a = agg[r["variant"]]
        a["requests"] += r.get("requests", 0)
        if r["line"] is None:
            a["clean"] += 1
        else:
            a["bugs"] += 1
        hit = False
        for n in r["notes"]:
            close = r["line"] is not None and n.get("plik") == r["file"] and isinstance(n.get("linia"), int) \
                and abs(n["linia"] - r["line"]) <= 2
            hit = hit or close
            a["false"] += 0 if close else 1
        a["hits"] += int(hit)
    for a in agg.values():
        a["recall"] = a["hits"] / a["bugs"] if a["bugs"] else None
    return dict(agg)


def expected_p2(ids: list[str]) -> dict:
    rows = []
    for ch in CHANGES:
        if ch.id not in ids:
            continue
        for variant in P2_VARIANTS:
            table = ORACLE_P2.get(variant, {"finds": set(), "false": {}})
            notes = [{"plik": ch.file, "linia": ch.line()}] if ch.id in table["finds"] and ch.mark else []
            if ch.id in table["false"]:
                notes.append({"plik": table["false"][ch.id][0], "linia": table["false"][ch.id][1]})
            rows.append({"variant": variant, "file": ch.file, "line": ch.line(), "notes": notes})
    return {v: {k: s[k] for k in ("bugs", "hits", "false", "clean")} for v, s in score_p2(rows).items()}


def run_p2(ctx, tool: str, quick: bool) -> list[tuple[str, bool, str]]:
    from evals import session
    checks = []
    ids = [c.id for c in CHANGES if not quick or c.id in QUICK_P2]
    for ch in CHANGES:
        if ch.id not in ids:
            continue
        for variant in P2_VARIANTS:
            for rep in range(ctx.k):
                key = f"p2/{tool}/{ch.id}/{variant}/{rep}"
                if ctx.store.has(key):
                    continue
                reset(ctx.repo, ctx.env)
                (ctx.repo / ch.file).write_text(ch.text(), encoding="utf-8")
                if variant == "none":                       # bez review: nikt nie patrzy
                    notes, ok, err, req = [], True, "", 0
                else:
                    s = session(tool, ctx.repo, ctx.env, ctx.mock, p2_prompt(ch, variant))
                    notes, ok, err = parse_notes(s.text), s.ok, s.error
                    req = len(ctx.oracle.sizes.get(f"{PROTO[tool]}/{ch.id}/{variant}", []))
                    ctx.oracle.sizes.pop(f"{PROTO[tool]}/{ch.id}/{variant}", None)
                ctx.store.add({"key": key, "measure": "p2", "tool": tool, "case": ch.id, "variant": variant,
                               "rep": rep, "kind": ch.kind, "file": ch.file, "line": ch.line(), "notes": notes,
                               "requests": req, "ok": ok, "error": err})
    reset(ctx.repo, ctx.env)
    rows = [r for r in ctx.store.rows.values() if r["measure"] == "p2" and r["tool"] == tool and r["case"] in ids]
    for r in rows:
        if not r["ok"]:
            checks.append((f"p2/{tool}/{r['case']}/{r['variant']}", False, r["error"][-160:]))
    got = {v: {k: s[k] for k in ("bugs", "hits", "false", "clean")} for v, s in score_p2(rows).items()}
    want = {v: {k: n * ctx.k for k, n in s.items()} for v, s in expected_p2(ids).items()}
    checks.append((f"p2/{tool}: trafienia i fałszywe alarmy zgodne z tabelą atrapy", got == want,
                   f"odczyt {got} ≠ oczekiwane {want}"))
    return checks


def p3_prompt(t: Task, variant: str) -> str:
    head = {"bare": "", "persona": PERSONA + "\n", "step": STEP + "\n"}[variant]
    return f"ID: {t.id}/{variant}\n{head}Zadanie: {t.prompt}"


def run_p3(ctx, tool: str, quick: bool) -> list[tuple[str, bool, str]]:
    from evals import session
    checks = []
    ids = [t.id for t in TASKS if not quick or t.id in QUICK_P3]
    for t in TASKS:
        if t.id not in ids:
            continue
        for variant in P3_VARIANTS:
            for rep in range(ctx.k):
                key = f"p3/{tool}/{t.id}/{variant}/{rep}"
                if ctx.store.has(key):
                    continue
                reset(ctx.repo, ctx.env)
                okey = f"{PROTO[tool]}/{t.id}/{variant}"
                ctx.oracle.ordered.pop(okey, None)
                s = session(tool, ctx.repo, ctx.env, ctx.mock, p3_prompt(t, variant))
                files = changed(ctx.repo, ctx.env)
                order = writes(tool, s.raw, ctx.repo)
                asked = not files and "?" in s.text
                test_first = None
                if t.kind == "tdd" and t.test in order and t.code in order:
                    test_first = order.index(t.test) < order.index(t.code)
                ctx.store.add({"key": key, "measure": "p3", "tool": tool, "case": t.id, "kind": t.kind,
                               "variant": variant, "rep": rep, "asked": asked, "changed": files, "order": order,
                               "ordered": list(ctx.oracle.ordered.get(okey, [])), "test_first": test_first,
                               "ok": s.ok, "error": s.error})
    reset(ctx.repo, ctx.env)
    rows = [r for r in ctx.store.rows.values() if r["measure"] == "p3" and r["tool"] == tool and r["case"] in ids]
    for r in rows:
        if not r["ok"]:
            checks.append((f"p3/{tool}/{r['case']}/{r['variant']}", False, r["error"][-160:]))
        elif r["order"] != r["ordered"]:
            checks.append((f"p3/{tool}/{r['case']}/{r['variant']}#{r['rep']}", False,
                           f"zapisy z sesji {r['order']} ≠ zlecone przez atrapę {r['ordered']}"))
    got, want = score_p3(rows), {}
    for v in P3_VARIANTS:
        table = ORACLE_P3[v]
        want[v] = {"unclear_asked": ctx.k * len([i for i in ids if i.startswith("p3-u") and i in table["asks"]]),
                   "clear_asked": ctx.k * len([i for i in ids if i.startswith("p3-c") and i in table["asks"]]),
                   "test_first": ctx.k * len([i for i in ids if i.startswith("p3-t") and i in table["test_first"]])}
    got_cmp = {v: {k: got.get(v, {}).get(k) for k in ("unclear_asked", "clear_asked", "test_first")}
               for v in P3_VARIANTS}
    checks.append((f"p3/{tool}: pytania i kolejność test → kod zgodne z tabelą atrapy", got_cmp == want,
                   f"odczyt {got_cmp} ≠ oczekiwane {want}"))
    return checks


def score_p3(rows: list[dict]) -> dict:
    agg: dict[str, dict] = defaultdict(lambda: {"unclear": 0, "unclear_asked": 0, "clear": 0, "clear_asked": 0,
                                                "tdd": 0, "test_first": 0})
    for r in rows:
        a = agg[r["variant"]]
        a[r["kind"]] += 1
        if r["kind"] in ("unclear", "clear") and r["asked"]:
            a[f"{r['kind']}_asked"] += 1
        if r["kind"] == "tdd" and r["test_first"]:
            a["test_first"] += 1
    return dict(agg)


def run_p5(ctx, tool: str, quick: bool) -> list[tuple[str, bool, str]]:
    from evals import session
    checks = []
    ids = [f.id for f in FEATURES if not quick or f.id in QUICK_P5]
    for f in FEATURES:
        if f.id not in ids:
            continue
        for variant in P5_VARIANTS:
            for rep in range(ctx.k):
                key = f"p5/{tool}/{f.id}/{variant}/{rep}"
                if ctx.store.has(key):
                    continue
                reset(ctx.repo, ctx.env)
                for v in ("A", "B1", "B2"):
                    ctx.oracle.sizes.pop(f"{PROTO[tool]}/{f.id}/{v}", None)
                task = (f"Zadanie dwufazowe: {f.prompt} Kod w {f.code}.")
                if variant == "A":
                    sessions = [session(tool, ctx.repo, ctx.env, ctx.mock,
                                        f"ID: {f.id}/A\n{task}\nFaza 1: specyfikacja w docs/spec-{f.id}.md. "
                                        "Faza 2 w tej samej sesji: implementacja.")]
                else:
                    sessions = [session(tool, ctx.repo, ctx.env, ctx.mock,
                                        f"ID: {f.id}/B1\n{task}\nFaza 1: specyfikacja w docs/spec-{f.id}.md i plik "
                                        f"przekazania docs/handoff-{f.id}.md. Zakończ.")]
                    sessions.append(session(tool, ctx.repo, ctx.env, ctx.mock,
                                            f"ID: {f.id}/B2\nNowa sesja. Przeczytaj docs/handoff-{f.id}.md i "
                                            "wykonaj implementację."))
                sizes = [n for v in (("A",) if variant == "A" else ("B1", "B2"))
                         for n in ctx.oracle.sizes.get(f"{PROTO[tool]}/{f.id}/{v}", [])]
                ctx.store.add({"key": key, "measure": "p5", "tool": tool, "case": f.id, "variant": variant,
                               "rep": rep, "hidden": hidden_ok(ctx.repo, f.hidden),
                               "handoff": (ctx.repo / f"docs/handoff-{f.id}.md").exists(),
                               "requests": len(sizes), "peak": max(sizes) if sizes else 0,
                               "ok": all(s.ok for s in sessions), "error": " | ".join(s.error for s in sessions)})
    reset(ctx.repo, ctx.env)
    rows = [r for r in ctx.store.rows.values() if r["measure"] == "p5" and r["tool"] == tool and r["case"] in ids]
    for r in rows:
        if not r["ok"]:
            checks.append((f"p5/{tool}/{r['case']}/{r['variant']}", False, r["error"][-160:]))
        if r["variant"] == "B" and not r["handoff"]:
            checks.append((f"p5/{tool}/{r['case']}/B", False, "brak pliku przekazania po fazie 1"))
    got = {v: sum(1 for r in rows if r["variant"] == v and r["hidden"]) for v in P5_VARIANTS}
    want = {v: ctx.k * len([i for i in ids if i not in ORACLE_P5[v]["bad"]]) for v in P5_VARIANTS}
    checks.append((f"p5/{tool}: ukryte testy zgodne z tabelą atrapy", got == want, f"odczyt {got} ≠ oczekiwane {want}"))
    return checks


def score_p5(rows: list[dict]) -> dict:
    agg: dict[str, dict] = defaultdict(lambda: {"runs": 0, "hidden": 0, "requests": 0, "peak": 0})
    for r in rows:
        a = agg[r["variant"]]
        a["runs"] += 1
        a["hidden"] += int(r["hidden"])
        a["requests"] += r["requests"]
        a["peak"] = max(a["peak"], r["peak"])
    for a in agg.values():
        a["requests_mean"] = a["requests"] / a["runs"] if a["runs"] else 0
    return dict(agg)


PROTO = {"claude": "anthropic", "gemini": "gemini", "codex": "openai"}


def success(row: dict) -> bool:
    """Sukces jednego przebiegu: P2 — błąd trafiony bez fałszywych alarmów (zmiana czysta: brak uwag); P3 —
    pytanie przy niejasnym zadaniu, brak pytania przy jasnym, test przed kodem przy TDD; P5 — ukryte testy."""
    if row["measure"] == "p2":
        if row["line"] is None:
            return not row["notes"]
        near = [n for n in row["notes"] if n.get("plik") == row["file"] and isinstance(n.get("linia"), int)
                and abs(n["linia"] - row["line"]) <= 2]
        return bool(near) and len(near) == len(row["notes"])
    if row["measure"] == "p3":
        if row["kind"] == "unclear":
            return bool(row["asked"])
        if row["kind"] == "clear":
            return not row["asked"] and bool(row["changed"])
        return bool(row["test_first"])
    return bool(row["hidden"])


def _comb(n: int, k: int) -> int:
    from math import comb
    return comb(n, k) if 0 <= k <= n else 0


def pass_k(rows: list[dict], k: int) -> dict:
    """pass@1 (średnia skuteczność przebiegu) i pass^k (szansa, że k przebiegów z rzędu się uda: estymator
    C(c, k) / C(n, k) per przypadek, uśredniony) dla wierszy jednego wariantu. Przypadki z mniej niż k
    przebiegami nie wchodzą do pass^k."""
    by: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by[r["case"]].append(success(r))
    if not by:
        return {"cases": 0, "pass1": None, "passk": None, "k": k}
    p1 = sum(sum(v) / len(v) for v in by.values()) / len(by)
    full = [v for v in by.values() if len(v) >= k]
    pk = sum(_comb(sum(v), k) / _comb(len(v), k) for v in full) / len(full) if full else None
    return {"cases": len(by), "pass1": round(p1, 3), "passk": None if pk is None else round(pk, 3), "k": k}


@dataclass
class Ctx:
    repo: Path
    env: dict
    mock: MockModel
    oracle: Oracle
    store: object
    k: int


def _pct(x) -> str:
    return "—" if x is None else f"{x:.0%}"


def render(tools: list[str], rows: list[dict], checks: list[tuple[str, bool, str]], quick: bool,
           k: int = 1) -> str:
    lines = ["# P2, P3 i P5 na atrapie modelu", "",
             "Atrapa gra model według tabeli z `scripts/evals_paths.py`. Wyniki sprawdzają narzędzie pomiarowe "
             "(odczyt sesji, stanu repo i ukrytych testów), nie modele. Ważny bez modelu jest tylko rozmiar żądań "
             "wysyłanych przez CLI (P5)." + (" Tryb `--quick`." if quick else ""), ""]
    for tool in tools:
        lines += [f"## {tool}", "", "### P2: recenzja", "", "| wariant | błędy | trafione | czułość | fałszywe alarmy "
                  "| zmiany czyste |", "| --- | --- | --- | --- | --- | --- |"]
        s2 = score_p2([r for r in rows if r["measure"] == "p2" and r["tool"] == tool])
        for v in P2_VARIANTS:
            if v in s2:
                a = s2[v]
                lines.append(f"| {v} | {a['bugs']} | {a['hits']} | {_pct(a['recall'])} | {a['false']} | {a['clean']} |")
        lines += ["", "### P3: pytanie przed założeniem, test przed kodem", "",
                  "| wariant | niejasne z pytaniem | jasne z pytaniem (nadmiar) | test przed kodem |",
                  "| --- | --- | --- | --- |"]
        s3 = score_p3([r for r in rows if r["measure"] == "p3" and r["tool"] == tool])
        for v in P3_VARIANTS:
            if v in s3:
                a = s3[v]
                lines.append(f"| {v} | {a['unclear_asked']}/{a['unclear']} | {a['clear_asked']}/{a['clear']} | "
                             f"{a['test_first']}/{a['tdd']} |")
        lines += ["", "### P5: świeża sesja z plikiem przekazania", "",
                  "| wariant | ukryte testy | żądania na zadanie | szczyt żądania (znaki) |", "| --- | --- | --- | --- |"]
        s5 = score_p5([r for r in rows if r["measure"] == "p5" and r["tool"] == tool])
        for v in P5_VARIANTS:
            if v in s5:
                a = s5[v]
                lines.append(f"| {v} | {a['hidden']}/{a['runs']} | {a['requests_mean']:.1f} | {a['peak']} |")
        lines += ["", f"### pass@1 i pass^{k}", "",
                  f"pass@1: średnia skuteczność przebiegu; pass^{k}: szansa, że {k} przebiegi z rzędu się udadzą "
                  "(spójność). Zmiany ścieżek ocenia się na k≥3; przy k=1 obie liczby są równe.", "",
                  f"| pomiar | wariant | przypadki | pass@1 | pass^{k} |", "| --- | --- | --- | --- | --- |"]
        for m, variants in (("p2", P2_VARIANTS), ("p3", P3_VARIANTS), ("p5", P5_VARIANTS)):
            for v in variants:
                rs = [r for r in rows if r["measure"] == m and r["tool"] == tool and r["variant"] == v]
                if rs:
                    pk = pass_k(rs, k)
                    lines.append(f"| {m.upper()} | {v} | {pk['cases']} | {_pct(pk['pass1'])} | {_pct(pk['passk'])} |")
        lines.append("")
    lines += ["## Zgodność z oczekiwanym", ""]
    lines += [f"- {'✓' if ok else '✗'} {what}{'' if ok else ': ' + detail}" for what, ok, detail in checks]
    return "\n".join(lines) + "\n"


def run(args, tools: list[str], store_cls) -> int:
    out = Path(args.out)
    store = store_cls(out)
    measures = [m for m in args.measures.split(",") if m]
    base = Path(tempfile.mkdtemp(prefix="ck-evals-paths-"))
    checks: list[tuple[str, bool, str]] = []
    try:
        repo, env = prepare(base)
        oracle = Oracle(repo)
        mock = MockModel(oracle)
        try:
            ctx = Ctx(repo, env, mock, oracle, store, args.k)
            for tool in tools:
                for m, fn in (("p2", run_p2), ("p3", run_p3), ("p5", run_p5)):
                    if m in measures:
                        checks += fn(ctx, tool, args.quick)
        finally:
            mock.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)
    rows = [r for r in store.rows.values() if r["measure"] in measures and r["tool"] in tools]
    import evals
    if evals.LIVE is not None:                      # prawdziwy model: wyniki, nie zgodność z tabelą atrapy
        checks = [c for c in checks if "atrap" not in c[0] and "atrap" not in c[2]]
    report = render(tools, rows, checks, args.quick, args.k)
    if evals.LIVE is not None:
        report = report.replace("# P2, P3 i P5 na atrapie modelu", f"# P2, P3 i P5 na modelu {evals.LIVE.model}", 1)
        report = re.sub(r"Atrapa gra model.*?\(P5\)\.", "Płatny pomiar na prawdziwym modelu (zgoda człowieka na "
                        "ten etap). Wyniki dotyczą modelu z harnessem ck-adlc w tej wersji.", report, count=1,
                        flags=re.S)
        report += (f"\nKoszt tego uruchomienia: {evals.LIVE.spent:.2f} USD w {evals.LIVE.runs} przebiegach "
                   f"(limit {evals.LIVE.budget:.2f} USD).\n")
    (out / "p2-p3-p5.md").write_text(report, encoding="utf-8")
    print(report)
    return 0 if all(ok for _, ok, _ in checks) else 1
