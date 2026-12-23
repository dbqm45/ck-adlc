# ADR-0007: Pliki narzędzi są lokalne; śledzone ustawienia łączymy tylko w trybie zespołowym

Stan: przyjęte, 18 gru 2026.

## Kontekst

Adaptery piszą pliki czterech narzędzi (komendy, kopie skilli, hooki `ck guard`, wskaźniki do `AGENTS.md`).
Część z nich bywa już w repo i należy do zespołu (`.claude/settings.json`, `.gemini/settings.json`, `CLAUDE.md`).
Tryb prywatny obiecuje, że nic nie trafia do gita; tryb zespołowy, że zespół dostaje ten sam harness.

## Decyzja

1. **Pliki generowane dla narzędzi są w `.git/info/exclude` w obu trybach.** Każdy człowiek odtwarza je
   `ck install` dla swojego systemu i swoich narzędzi; w repo zespołu są tylko neutralne źródła i ustawienia.
2. **Wyjątek: `.github/hooks/ck.json`** w trybie zespołowym idzie do commita, bo cloud agent Copilota czyta hooki
   tylko z gałęzi domyślnej.
3. **Plik narzędzia śledzony w gicie zmieniamy tylko w trybie zespołowym**, i tylko o nasze wpisy (komenda
   zaczyna się od `ck guard`, nazwy kontekstu Gemini). W trybie prywatnym zostaje bez zmian, z uwagą w planie.
4. **Odinstalowanie przywraca oryginał co do bajtu**, gdy wynik po usunięciu naszych wpisów jest taki sam jak
   oryginał; inaczej usuwa tylko nasze wpisy. Plik utworzony przez `ck` i pusty po usunięciu znika.
5. **Wskaźnik do instrukcji nie zmienia śledzonego pliku w trybie prywatnym**: Claude dostaje `CLAUDE.local.md`.

## Konsekwencje

- `git status` po instalacji prywatnej jest czysty; po zespołowej pokazuje tylko pliki, które `ck` wypisuje do commita.
- Zespół, który chce mieć hooki w `.claude/settings.json` w repo, dopisuje je sam albo zostaje przy
  `.claude/settings.local.json` z instalacji każdego członka.
- `ck info` sprawdza zaufanie folderu w każdym narzędziu, bo bez niego hooki z plików projektu nie działają.
