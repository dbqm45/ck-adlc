# ADR-0003: Format modułu `ck-module.json`

Stan: przyjęte, 17 gru 2026.

## Kontekst

Rdzeń nie może znać żadnego modułu, ale musi je instalować, sprawdzać i tłumaczyć ich skille, komendy i agentów na narzędzia.

## Decyzja

Moduł to katalog z `ck-module.json`. Rdzeń czyta tylko pola wspólne: `name` (prefiks `module-`), `version`, `type`, `core`, `requires`, `provides.skills`, `provides.commands`, `provides.agents`, `provides.config`, `permissions`. Pozostałe pola `provides` należą do modułów. Agenci w neutralnym formacie Markdown z frontmatterem (plan, sekcja 9a). Skrypty modułu: Python stdlib albo gotowy plik binarny zadeklarowany w manifeście; bez skryptów instalacyjnych.

## Konsekwencje

- Nazwy w narzędziach zawsze z prefiksem `ck-` (skille, agenci) albo w namespace `/ck:` (komendy); kolizja to błąd `ck module add`.
- `type` jest informacyjny; `org` usunięty ([ADR-0006](0006-warstwa-organizacji.md): warstwa organizacji jest w rdzeniu).
- Moduł testowy `module-hello` sprawdza cały cykl w Fazie 2.
- Gdzie żyją moduły organizacji (wspólne repo, wersje per moduł): [ADR-0008](0008-wspolne-repo-modulow.md).
