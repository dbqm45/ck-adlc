"""Polityka organizacji z innego repozytorium (ADR-0006, krok 2).

`"extends": "github:<właściciel>/<repo>/<ścieżka do pliku>@<wersja>"` w `adlc.config.json`. Plik jest pobierany
tylko w `ck install` i `ck update` (git, płytkie pobranie jednego commita, istniejące poświadczenia gita),
zapisywany w kopii `~/.ck-adlc/cache/org/<sha256>.json` i przypinany w `adlc.lock.json`:

    "org": {"extends": "...", "commit": "<sha commita>", "sha256": "<suma treści>"}

Odczyt ustawień (`ck config`, `ck info`, guardy) korzysta wyłącznie z kopii wskazanej przez lock: bez sieci,
offline tak samo jak online. `ck install` honoruje przypięcie (jak `npm ci`), `ck update` sprawdza wersję
ponownie i pokazuje różnice.

Adres repo: `CK_GIT_BASE` + `<właściciel>/<repo>.git`; domyślnie `https://github.com/`. Dla SSH:
`CK_GIT_BASE=git@github.com:`, dla GitHub Enterprise: `https://github.firma.pl/`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ck import config
from ck.fsutil import JsonError, read_json, sha256, write_bytes

PREFIX = "github:"
LOCK_FILE = "adlc.lock.json"
MAX_BYTES = 256 * 1024
FLOATING_REFS = ("main", "master", "HEAD", "develop", "trunk")
MAJOR_TAG = re.compile(r"^v\d+$")         # ruchomy tag głównej wersji (v1 → najnowsze v1.x.y), jak w GitHub Actions
_SHA = re.compile(r"^[0-9a-f]{40}$")


class OrgSourceError(Exception):
    """Nie udało się pobrać polityki; komunikat mówi dlaczego i co zrobić."""


@dataclass(frozen=True)
class Remote:
    owner: str
    repo: str
    path: str
    ref: str | None

    @property
    def url(self) -> str:
        return f"{os.environ.get('CK_GIT_BASE', 'https://github.com/')}{self.owner}/{self.repo}.git"

    @property
    def floating(self) -> bool:
        """Wersja, która może się zmienić bez zmiany odwołania (brak wersji albo gałąź)."""
        return self.ref is None or self.ref in FLOATING_REFS

    @property
    def moving(self) -> bool:
        """Tag głównej wersji (`v1`): przesuwa się na nowsze wydania tej samej linii, ale nie dalej."""
        return self.ref is not None and bool(MAJOR_TAG.match(self.ref))


def is_remote(ref) -> bool:
    return isinstance(ref, str) and ref.startswith(PREFIX)


def parse(ref: str) -> Remote:
    """`github:właściciel/repo/ścieżka/plik.json@wersja` → Remote; błędny zapis to ValueError z przykładem."""
    body = ref[len(PREFIX):]
    body, at, version = body.rpartition("@") if "@" in body else (body, "", "")
    parts = [p for p in body.split("/")]
    if len(parts) < 3 or not all(parts) or (at and not version) or ".." in parts:
        raise ValueError(f"extends: niepoprawne odwołanie {ref!r}; oczekiwane "
                         "github:<właściciel>/<repo>/<ścieżka do pliku>@<wersja>, "
                         "np. github:circlek-global/ck-adlc-policy/org.json@v1")
    return Remote(parts[0], parts[1], "/".join(parts[2:]), version or None)


def cache_dir() -> Path:
    return config.home_dir() / "cache" / "org"


def cache_path(digest: str) -> Path:
    return cache_dir() / f"{digest}.json"


def cached(digest: str) -> bytes | None:
    """Treść z kopii, tylko jeśli suma się zgadza (uszkodzona kopia to brak kopii)."""
    p = cache_path(digest)
    try:
        data = p.read_bytes()
    except OSError:
        return None
    return data if sha256(data) == digest else None


def store(data: bytes) -> str:
    digest = sha256(data)
    if cached(digest) is None:
        write_bytes(cache_path(digest), data)
    return digest


def _git(args: list[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env, check=False)
    except subprocess.TimeoutExpired:
        raise OrgSourceError(f"git {args[0]}: brak odpowiedzi w {int(timeout)} s") from None
    except OSError as e:
        raise OrgSourceError(f"nie mogę uruchomić gita: {e}") from None


def fetch(remote: Remote, commit: str | None = None, timeout: float = 60) -> tuple[str, bytes]:
    """Pobiera plik polityki: z podanego commita (przypięcie z locka) albo z `remote.ref`.
    Zwraca (sha commita, treść). Nic nie zapisuje poza katalogiem tymczasowym."""
    want = commit or remote.ref or "HEAD"
    with tempfile.TemporaryDirectory(prefix="ck-org-") as tmp:
        work = Path(tmp)
        _git(["init", "-q"], work, timeout)
        base = ["fetch", "-q", "--depth", "1", "--no-tags", remote.url, want]
        r = _git([base[0], *base[1:3], "--filter=blob:none", *base[3:]], work, timeout)
        if r.returncode != 0:                      # serwer bez częściowego klonowania: pełny jeden commit
            r = _git(base, work, timeout)
        if r.returncode != 0:
            tail = (r.stderr.strip().splitlines() or ["(brak komunikatu)"])[-1]
            raise OrgSourceError(f"nie pobrałem {remote.url} @ {want}: {tail}. Sprawdź dostęp do repo "
                                 "(git ls-remote) i wersję w extends")
        # ^{commit}: tag z adnotacją wskazuje obiekt tagu, a przypinamy zawsze commit.
        rev = _git(["rev-parse", "FETCH_HEAD^{commit}"], work, timeout).stdout.strip()
        show = subprocess.run(["git", "show", f"FETCH_HEAD:{remote.path}"], cwd=work, capture_output=True,
                              timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, check=False)
        if show.returncode != 0:
            raise OrgSourceError(f"w {remote.owner}/{remote.repo} @ {want} nie ma pliku {remote.path}")
        data = show.stdout
    if len(data) > MAX_BYTES:
        raise OrgSourceError(f"plik polityki ma {len(data)} B, limit {MAX_BYTES} B")
    try:
        policy = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise OrgSourceError(f"{remote.path} @ {rev[:12]}: niepoprawny JSON ({e})") from None
    if not isinstance(policy, dict):
        raise OrgSourceError(f"{remote.path} @ {rev[:12]}: oczekiwany obiekt JSON")
    return rev, data


def pin_of(lock: dict | None, extends: str) -> dict | None:
    """Przypięcie z locka, jeśli dotyczy tego samego odwołania."""
    pin = (lock or {}).get("org")
    if isinstance(pin, dict) and pin.get("extends") == extends and isinstance(pin.get("sha256"), str):
        return pin
    return None


def same_source(a, b) -> bool:
    """Ta sama polityka zdalna: to samo repo organizacji (ścieżka i wersja mogą się zmienić przez ck update)."""
    try:
        ra, rb = parse(a), parse(b)
    except (ValueError, TypeError, AttributeError):
        return False
    return (ra.owner.lower(), ra.repo.lower()) == (rb.owner.lower(), rb.repo.lower())


def detached(extends, lock: dict | None) -> str | None:
    """Polityka z innego repo jest jednokierunkowa: gdy lock przypina `github:`, `extends` nie może jej
    usunąć ani zastąpić plikiem w repo czy innym repo. Zwraca opis naruszenia albo None."""
    pin = (lock or {}).get("org")
    old = pin.get("extends") if isinstance(pin, dict) else None
    if not is_remote(old) or same_source(old, extends):
        return None
    now = "usunięte" if extends is None else f"zmienione na {extends}"
    return (f"extends: polityka organizacji {old} jest przypięta w adlc.lock.json, a odwołanie zostało {now}; "
            "polityki z repo organizacji nie można odłączyć ani podmienić lokalnie. Przywróć extends albo, jeśli "
            "organizacja przenosi politykę, uruchom ck update --detach-org i przekaż zmianę do zatwierdzenia")


@dataclass
class Check:
    problems: list[str]
    warnings: list[str]


def verify(root: Path, require: str | None = None, timeout: float = 60) -> Check:
    """Sprawdzenie dla CI (`ck info --verify-org`, `--require-org`): porównuje przypięcie z locka z tym, co
    naprawdę jest w repo organizacji. Wykrywa podmienioną kopię, sumę albo commit spoza wskazanej wersji."""
    c = Check([], [])
    try:
        project = read_json(root / config.PROJECT_FILE, {}) or {}
        lock = read_json(root / LOCK_FILE, {}) or {}
    except JsonError as e:
        c.problems.append(f"organizacja: {e}")
        return c
    ref = project.get("extends") if isinstance(project, dict) else None
    if require is not None:
        try:
            want = parse(require)
        except ValueError as e:
            c.problems.append(f"--require-org: {e}")
            return c
        ok = is_remote(ref) and same_source(ref, require) and parse(ref).path == want.path
        if not ok:
            c.problems.append(f"organizacja: projekt musi dziedziczyć {PREFIX}{want.owner}/{want.repo}/{want.path}"
                              f" (extends w {config.PROJECT_FILE}: {ref or 'brak'})")
            return c
        if want.ref and parse(ref).ref != want.ref:
            c.problems.append(f"organizacja: wymagana wersja {want.ref}, projekt ma {parse(ref).ref or 'brak'}")
    if not is_remote(ref):
        if require is None:
            c.warnings.append("organizacja: polityka nie pochodzi z repo organizacji (brak extends github:); "
                              "nie ma czego sprawdzać w sieci")
        return c
    try:
        remote = parse(ref)
    except ValueError as e:
        c.problems.append(str(e))
        return c
    pin = pin_of(lock, ref)
    if pin is None:
        c.problems.append(f"organizacja: brak przypięcia {ref} w {LOCK_FILE}; uruchom ck update i dodaj lock do commita")
        return c
    commit = pin.get("commit")
    try:
        tip, data = fetch(remote, None, timeout)
        if commit != tip:
            older = (isinstance(commit, str) and bool(_SHA.match(commit))
                     and (remote.floating or remote.moving) and _ancestor(remote, commit, tip, timeout))
            if not remote.floating and not older:
                c.problems.append(f"organizacja: {LOCK_FILE} przypina commit {str(commit)[:12]}, a {ref} wskazuje "
                                  f"{tip[:12]}; przypięcie nie pochodzi z tej wersji (uruchom ck update)")
                return c
            if not older:
                c.problems.append(f"organizacja: przypięty commit {str(commit)[:12]} nie należy do historii {ref}")
                return c
            c.warnings.append(f"organizacja: jest nowsza wersja polityki {ref} ({tip[:12]}); uruchom ck update")
            _commit, data = fetch(remote, commit, timeout)
    except OrgSourceError as e:
        c.problems.append(f"organizacja: nie mogę sprawdzić polityki: {e}")
        return c
    if sha256(data) != pin["sha256"]:
        c.problems.append(f"organizacja: suma w {LOCK_FILE} nie zgadza się z treścią {remote.path} @ "
                          f"{str(commit)[:12]} w repo organizacji; przypięcie zostało zmienione ręcznie")
    return c


def _ancestor(remote: Remote, commit: str, tip: str, timeout: float) -> bool:
    """Czy `commit` jest w historii gałęzi (sama historia commitów, bez plików)."""
    with tempfile.TemporaryDirectory(prefix="ck-org-") as tmp:
        work = Path(tmp)
        _git(["init", "-q"], work, timeout)
        want = remote.ref or "HEAD"
        r = _git(["fetch", "-q", "--no-tags", "--filter=tree:0", remote.url, want], work, timeout)
        if r.returncode != 0:
            r = _git(["fetch", "-q", "--no-tags", remote.url, want], work, timeout)
        if r.returncode != 0:
            raise OrgSourceError(f"nie pobrałem historii {remote.url} @ {want}")
        return _git(["merge-base", "--is-ancestor", commit, tip], work, timeout).returncode == 0


def diff(old: bytes | None, new: bytes, label: str) -> list[str]:
    """Różnice w polityce do pokazania człowiekowi (JSON posortowany, żeby kolejność kluczy nie szumiała)."""
    import difflib

    def norm(data: bytes | None) -> list[str]:
        if data is None:
            return []
        try:
            return json.dumps(json.loads(data.decode("utf-8-sig")), ensure_ascii=False, indent=2,
                              sort_keys=True).splitlines()
        except (UnicodeDecodeError, ValueError):
            return data.decode("utf-8", "replace").splitlines()
    return list(difflib.unified_diff(norm(old), norm(new), f"{label} (przypięta)", f"{label} (nowa)", lineterm=""))


@dataclass
class Resolution:
    pin: dict | None                  # nowe przypięcie do zapisania w locku (None: bez zmian albo bez polityki)
    notes: list[str]


def resolve_for(root: Path, *, refresh: bool, timeout: float = 60) -> Resolution:
    """Dla `ck install` (`refresh=False`: honoruje lock, sieć tylko gdy brak kopii) i `ck update`
    (`refresh=True`: sprawdza wersję ponownie). Błąd sieci nie przerywa komendy: zostaje przypięta wersja,
    a `ck info` zgłosi brak kopii."""
    try:
        project = read_json(root / config.PROJECT_FILE, {}) or {}
        lock = read_json(root / LOCK_FILE, {}) or {}
    except JsonError as e:
        return Resolution(None, [f"polityka organizacji: {e}"])
    ref = project.get("extends") if isinstance(project, dict) else None
    if not is_remote(ref):
        return Resolution(None, [])
    try:
        remote = parse(ref)
    except ValueError as e:
        return Resolution(None, [str(e)])
    pin = pin_of(lock, ref)
    notes = []
    if remote.floating:
        notes.append(f"extends {ref}: wersja nieprzypięta (gałąź albo brak @wersja); zalecany tag albo SHA commita")
    try:
        if pin and not refresh:
            if cached(pin["sha256"]) is not None:
                return Resolution(None, notes)
            commit, data = fetch(remote, pin.get("commit"), timeout)
            if sha256(data) != pin["sha256"]:
                raise OrgSourceError(f"treść {remote.path} @ {commit[:12]} nie zgadza się z sumą w adlc.lock.json")
            store(data)
            return Resolution(None, notes + [f"polityka organizacji pobrana: {ref} @ {commit[:12]}"])
        commit, data = fetch(remote, None, timeout)
    except OrgSourceError as e:
        return Resolution(None, notes + [f"polityka organizacji: {e}"])
    digest = store(data)
    if pin and pin["sha256"] == digest:
        return Resolution(None if pin.get("commit") == commit else {**pin, "commit": commit}, notes)
    # Porównanie z poprzednim przypięciem, także gdy zmieniło się samo odwołanie (np. @v1 → @v2).
    prev = (lock or {}).get("org") if isinstance((lock or {}).get("org"), dict) else None
    change = [f"polityka organizacji: {'nowa wersja' if prev else 'przypięta'} {ref} @ {commit[:12]}"]
    if prev:
        old = cached(prev["sha256"]) if isinstance(prev.get("sha256"), str) else None
        change += [f"    {line}" for line in diff(old, data, remote.path)] or \
            ["    (brak kopii poprzedniej wersji do porównania)"]
    return Resolution({"extends": ref, "commit": commit, "sha256": digest}, notes + change)
