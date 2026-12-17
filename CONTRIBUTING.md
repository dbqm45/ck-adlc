# Rozwój ck-adlc

## Zasady

- **Tylko biblioteka standardowa Pythona 3.10+** w `src/ck/`. Wyjątki (np. dołączony parser frontmattera) przez ADR.
- **Linux, macOS i Windows na równi.** Ścieżki przez `pathlib`, pliki zawsze z `encoding="utf-8"`, procesy przez `subprocess` z listą argumentów (bez powłoki), bez linków symbolicznych. CI sprawdza trzy systemy.
- **Komendy `ck` są deterministyczne**: nie wołają modelu, działają w CI. Kody wyjścia: `0` OK, `1` problem do naprawy, `2` błąd użycia.
- **Transfer z `tf`** tylko przez [rejestr](docs/transfer-register.md): wpis, kod z testami, wersja `tf`.

## Testy

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Na Windows w PowerShell: `$env:PYTHONPATH="src"; python -m unittest discover -s tests -v`.

## Commity i wersje

Conventional Commits, sprawdzane hookiem: `git config core.hooksPath .githooks`. Wersje SemVer, numer w `src/ck/__init__.py`. Wydania: [docs/RELEASING.md](docs/RELEASING.md).

## Dołączone biblioteki

`src/ck/_vendor/` (PyYAML, tomli) tylko przez `ck.formats`; nie edytujemy, zasady w [VENDOR.md](src/ck/_vendor/VENDOR.md) i ADR-0005.
