# Instalacja w 5 minut

Dla osoby, która chce używać ck-adlc w swoim repo. Potrzebny jest tylko `git` i jedno z narzędzi: Claude Code,
Codex, Gemini CLI albo GitHub Copilot. Pythona nie trzeba instalować: skrypt robi to przez `uv`.

## 1. Komenda `ck` (raz na komputer, ok. 1 min)

Linux, macOS:

```bash
curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.ps1 | iex
```

Sprawdzenie: `ck --version`. Gdy terminal nie widzi `ck`, otwórz nowe okno terminala (skrypt dopisał katalog
narzędzi `uv` do `PATH`).

## 2. Harness w repo (ok. 1 min)

W katalogu repo projektu:

```bash
ck install
```

`ck` rozpozna narzędzia na komputerze i zapyta o tryb:

- **prywatnie**: pliki harnessu tylko u Ciebie (w `.git/info/exclude`), zespół niczego nie widzi;
- **dla zespołu**: `adlc.config.json`, `adlc.lock.json` i blok w `AGENTS.md` idą do commita.

Nie wiesz, co wybrać: zostań przy zaleceniu, które `ck` pokaże. Tryb zmienisz później (`ck install --shared`).
Gdy organizacja ma swoją politykę, projekt wskazuje ją w `adlc.config.json` (`extends`); zrobi to osoba, która
dostała adres polityki ([org-settings.md](org-settings.md)).

## 3. Zaufanie w narzędziu (ok. 1 min)

Narzędzia pomijają ustawienia projektu, w tym guardy `ck`, dopóki nie zaufasz folderowi.

| Narzędzie | Co zrobić przy pierwszym uruchomieniu w repo |
| --- | --- |
| Claude Code | zaakceptuj okno zaufania |
| Codex | zaakceptuj zaufanie, potem wpisz `/hooks` i zatwierdź hooki `ck guard` |
| Gemini CLI | zaufaj folderowi (`/permissions`); agentów modułów zatwierdź w oknie przy starcie |
| Copilot CLI | zaakceptuj pytanie o zaufanie przy starcie |

## 4. Sprawdzenie (ok. 30 s)

```bash
ck info
```

Oczekiwane: przy każdym narzędziu `zaufane` i na końcu `✓ bez problemów`. Każdy problem ma w wyniku
polecenie, które go naprawia.

## 5. Pierwsza komenda (ok. 2 min)

W narzędziu uruchom `/ck:init` (w Codex `$ck:init`, w Copilocie `/ck-init`). Agent zbierze fakty o repo
(`ck init --facts`), zaproponuje sekcję projektu w `AGENTS.md` (komendy, konwencje, pułapki) i zapisze ją
dopiero po Twojej zgodzie.

Dalej:

- `/ck`: rozmowa w harnessie i stan instalacji;
- `/ck:module`: moduły, które można dodać (katalog organizacji);
- `/ck:help`: komendy w tym narzędziu.

## Gdy coś nie działa

| Objaw | Co zrobić |
| --- | --- |
| `ck: command not found` | nowe okno terminala; dalej nie działa: uruchom skrypt z kroku 1 jeszcze raz |
| `/ck:init` nie istnieje w narzędziu | nowa sesja narzędzia (komendy wczytuje się przy starcie); potem `ck info` |
| guard nie blokuje (np. `cat .env` przechodzi) | brak zaufania folderowi albo, w Codex, niezatwierdzone `/hooks`; `ck info` to pokaże |
| commit z sekretem zatrzymany | dobrze: usuń sekret z pliku; fałszywy alarm dopisz do `safety.secretAllow` ([security.md](security.md)) |
| `ck info`: „jest nowsze wydanie ck-adlc” | `ck update --self` w repo: nowa wersja `ck` i odświeżone pliki harnessu. Z `ck` 0.1.0 uruchom skrypt z kroku 1 jeszcze raz (0.1.0 nie umie przejść na nowszy tag) |
| chcesz wszystko cofnąć | `ck uninstall`: `git status` wraca do stanu sprzed instalacji |
