# Wydania

Wersje według [SemVer 2.0.0](https://semver.org), opisy commitów według [Conventional Commits 1.0.0](https://www.conventionalcommits.org). Narzędzia przeniesione z `tf` 25.48.0 (rejestr transferu, T13).

## Commity

Format: `<typ>(<zakres>)!: <opis>`, typy: `feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `style`, `build`, `ci`, `chore`, `revert`. Opis do 72 znaków, bez kropki na końcu. Zmiana niezgodna: `!` po typie albo stopka `BREAKING CHANGE: <co i jak migrować>`.

Sprawdzanie przy każdym commicie (raz na klon):

```bash
git config core.hooksPath .githooks
```

Ręcznie: `python scripts/check_commit_message.py "feat(install): ask for the installation mode"`.

## Jak powstaje wersja

| Commity od ostatniego tagu | Wersja `1.y.z` i wyżej | Faza `0.y.z` |
| --- | --- | --- |
| zmiana niezgodna | major | minor |
| `feat` | minor | patch |
| `fix`, `perf` | patch | patch |
| tylko `docs`, `test`, `ci`, `chore`… | brak wydania | brak wydania |

`1.0.0` tylko jawnie: `python scripts/release.py 1.0.0`.

## Wydanie

1. Na gałęzi z czystym drzewem: `python scripts/release.py` (podgląd: `--dry-run`). Skrypt ustawia `__version__` w `src/ck/__init__.py` i dopisuje wpis na górze `CHANGELOG.md`. Pierwsze wydanie (brak tagu) to bieżąca wersja z wpisem ze wszystkich commitów.
2. Przejrzyj wpis w `CHANGELOG.md`, uruchom testy.
3. `git commit -am "chore(release): X.Y.Z"` i doprowadź commit do `main`.
4. Workflow `release` na `main` tworzy tag `vX.Y.Z` i GitHub Release z wpisu w `CHANGELOG.md`.

Skrypty startowe bez `CK_SOURCE` instalują najnowszy tag `vX.Y.Z` (bez wydania: gałąź główna). Instalacja konkretnej wersji: `CK_SOURCE=git+https://github.com/dbqm45/ck-adlc@vX.Y.Z sh install.sh`.
