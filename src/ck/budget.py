"""Budżet warstwy zawsze ładowanej (plan działania 1.3, rekomendacja R3).

Model przy każdej decyzji widzi instrukcje (`AGENTS.md`) i listę skilli z opisami. Obie rosną z każdym modułem,
a trafność spada z długością wejścia na długo przed limitem okna. Narzędzia przycinają listę po cichu:

- Claude Code: opisy skilli i komend mają budżet ok. 1% okna modelu. W pomiarze P1 (claude 2.1.353) przy 180
  skillach model widział 123 opisy, a ukryte były dokładnie ostatnie nazwy w kolejności alfabetycznej.
- Codex: wysyła same nazwy (0 opisów w P1); budżet listy 2% okna albo 8000 znaków.
- Gemini: wszystkie opisy w zakresie P1; Copilot bez pomiaru. Dla nich `ck` nie liczy budżetu.

Domyślne progi są dla najmniejszego wspieranego okna (200 tys. tokenów: 1% to ok. 8000 znaków). Ustawienie
`context.budget` je zmienia. Skille wbudowane w narzędzie nie są liczone (w P1: 22 w Claude), więc wynik to
dolna granica zajętości.

Komendy: w Claude mają `disable-model-invocation: true`, więc nie ma ich na liście modelu (sprawdzone na atrapie
20 gru 2026: nazwy są w żądaniu, opisów brak przy 20 i 180 skillach). W Codexie komendy to skille, więc liczą się
ich nazwy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ck import formats

DEFAULT = {"rulesLines": 200, "skillChars": {"claude": 8000, "codex": 8000}}
NAMES_ONLY = {"codex"}                     # narzędzia, które wysyłają modelowi same nazwy skilli
COMMANDS_LISTED = {"codex"}                # komendy jako skille na liście modelu (Claude: disable-model-invocation)
ENTRY_OVERHEAD = 4                         # separator i formatowanie wpisu na liście


@dataclass
class Overflow:
    adapter: str
    used: int
    limit: int
    lost: list[str] = field(default_factory=list)     # skille, które stracą opis (koniec alfabetu)

    def text(self) -> str:
        what = "nazw skilli i komend" if self.adapter in NAMES_ONLY else "opisów skilli"
        lost = ", ".join(self.lost) if len(self.lost) <= 8 else \
            f"{', '.join(self.lost[:6])}, …, {self.lost[-1]} ({len(self.lost)} skilli)"
        return (f"{self.adapter}: lista {what} zajmuje {self.used} znaków, budżet {self.limit} (context.budget). "
                f"Narzędzie utnie koniec alfabetu: {lost}. Rozwiązania: invocation: path w skillach ścieżek, "
                "skills.nameOnlyPrefixes, mniej modułów albo wyższy budżet dla większego okna modelu.")


def settings(value) -> dict:
    out = {"rulesLines": DEFAULT["rulesLines"], "skillChars": dict(DEFAULT["skillChars"])}
    if isinstance(value, dict):
        if isinstance(value.get("rulesLines"), int) and not isinstance(value["rulesLines"], bool):
            out["rulesLines"] = value["rulesLines"]
        chars = value.get("skillChars")
        if isinstance(chars, dict):
            for k, v in chars.items():
                if isinstance(v, int) and not isinstance(v, bool):
                    out["skillChars"][k] = v
                elif v is None:
                    out["skillChars"].pop(k, None)
    return out


def listing(skills: dict[str, bytes], commands: dict[str, str]) -> dict[str, str]:
    """Co narzędzie stawia na liście: nazwa → opis. `skills`: pliki `.agents/skills/<nazwa>/SKILL.md`;
    `commands`: nazwa komendy w narzędziu → opis."""
    out: dict[str, str] = {}
    for rel, data in skills.items():
        if not rel.endswith("/SKILL.md"):
            continue
        try:
            meta, _body = formats.split_frontmatter(data.decode("utf-8"))
        except (UnicodeDecodeError, formats.FormatError):
            continue
        out[rel.split("/")[-2]] = str(meta.get("description") or "")
    out.update(commands)
    return out


def check(adapters: list[str], skills: dict[str, bytes], commands: dict[str, str], cfg: dict) -> list[Overflow]:
    over = []
    for a in adapters:
        limit = cfg["skillChars"].get(a)
        if not limit:
            continue
        entries = listing(skills, commands if a in COMMANDS_LISTED else {})
        names_only = a in NAMES_ONLY
        cost = {n: len(n) + ENTRY_OVERHEAD + (0 if names_only else len(d)) for n, d in entries.items()}
        used = sum(cost.values())
        if used <= limit:
            continue
        total, lost = 0, []
        for n in sorted(cost):
            total += cost[n]
            if total > limit:
                lost.append(n)
        over.append(Overflow(a, used, limit, lost))
    return over


def rules_lines(text: str) -> int:
    return len(text.splitlines())
