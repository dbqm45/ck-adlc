"""Ustawienia w warstwach (plan, sekcja 7; ADR-0004, ADR-0006). Przeniesione z `tf` `core/factory/packs.py`
(`deep_merge`, `narrowed_modes`, `config_layers`, `org_defaults`): YAML → JSON.

Kolejność od najsłabszej:

1. rdzeń: wartości domyślne ze schematu (`schema.json`);
2. organizacja: plik polityki wskazany przez `extends` w `adlc.config.json`; sekcja `defaults` to zalecenia,
   sekcja `enforced` to granice dla wszystkich niższych warstw;
3. projekt: `adlc.config.json`;
4. osoba: `~/.ck-adlc/config.json`, potem `.ck-adlc/me.json` (osoba w tym repo).

Reguły:

- obiekty scalane głęboko, wartości proste i listy: niższa warstwa zastępuje wyższą;
- `narrow` (listy wzorców): wartość domyślna (rdzeń, `defaults` organizacji) niczego nie ogranicza; pierwsza
  warstwa ponad osobą, która ją ustawia (`enforced` organizacji albo projekt), wyznacza listę, a każda niższa
  ją tylko zwęża; osoba zawsze tylko zwęża; wzorzec z niższej warstwy przechodzi tylko dosłownie;
- `tighten` (wybór z uporządkowanej listy `choices`): osoba wybiera tylko wartość ostrzejszą niż bieżąca;
  wartość z `enforced` organizacji to minimum także dla projektu;
- `grow` (lista, np. `modules.required`): po `enforced` organizacji niższe warstwy mogą tylko dopisać;
- `fixed`: klucz rdzenia bez wyłącznika w żadnej warstwie;
- `projectOnly`: klucza nie ustawia osoba (tylko organizacja albo projekt);
- `locked` (w projekcie): klucze albo prefiksy kluczy, których osoba nie zmienia; w kluczu-obiekcie
  (`models.tiers`) można zablokować część (`models.tiers.claude`);
- każdy inny klucz z `enforced` organizacji jest zablokowany dla projektu i osoby (w obiekcie: podane części).
"""

from __future__ import annotations

import copy
import fnmatch
import json
import os
import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from ck.fsutil import JsonError, read_json, write_json

PROJECT_FILE = "adlc.config.json"
ME_FILE = ".ck-adlc/me.json"
CORE, ORG, ORG_ENFORCED = "rdzeń", "organizacja", "organizacja (wymuszone)"
PROJECT, PERSON, PERSON_REPO = "projekt", "osoba", "osoba (repo)"
LAYER_ORDER = (CORE, ORG, ORG_ENFORCED, PROJECT, PERSON, PERSON_REPO)
PERSON_LAYERS = (PERSON, PERSON_REPO)
ORG_KEYS = ("name", "description", "$schema", "defaults", "enforced")
# Naruszenia, które `ck info` traktuje jako problem (kod 1); pozostałe to ostrzeżenia.
PROBLEM_KINDS = {"locked", "fixed", "projectOnly", "type", "enforced", "org", "org-detached", "org-pending"}


def core_schema() -> dict[str, dict]:
    return json.loads(resources.files("ck").joinpath("schema.json").read_text(encoding="utf-8"))


MODULE_DIR = ".ck-adlc/modules"
MODULE_FLAGS = ("narrow", "tighten", "grow", "projectOnly")
MODULE_SPEC_KEYS = {"type", "default", "help", "choices", "items", *MODULE_FLAGS}
MODULE_KEY_RE = re.compile(r"^[a-z][A-Za-z0-9]*(?:\.[a-z][A-Za-z0-9]*)*$")
RESERVED_TOP = {"extends", "$schema"}


def module_prefix(name: str) -> str:
    """Przestrzeń kluczy modułu: nazwa bez `module-` (`module-workflow` → `workflow.*`)."""
    return name[len("module-"):] if name.startswith("module-") else name


def module_schema(name: str, raw, core: dict | None = None) -> tuple[dict[str, dict], list[str]]:
    """Schemat ustawień modułu (`provides.config.schema`) w przestrzeni `<prefiks>.`: (klucze → spec, błędy).
    Format jak schemat rdzenia; bez `fixed`, bo minimum bezpieczeństwa daje tylko rdzeń."""
    core = core if core is not None else core_schema()
    prefix = module_prefix(name)
    errors: list[str] = []
    if prefix in {k.split(".", 1)[0] for k in core} | RESERVED_TOP:
        return {}, [f"ustawienia: przestrzeń {prefix}.* należy do rdzenia; moduł z ustawieniami potrzebuje innej nazwy"]
    if not isinstance(raw, dict) or not raw:
        return {}, ["ustawienia: schemat to niepusty obiekt {klucz: {type, default, help}}"]
    out: dict[str, dict] = {}
    for key, spec in raw.items():
        where = f"ustawienia: {key!r}"
        if not isinstance(key, str) or not MODULE_KEY_RE.match(key):
            errors.append(f"{where}: nazwa to człony z małej litery (litery, cyfry) rozdzielone kropkami, np. review.mode")
            continue
        if not isinstance(spec, dict):
            errors.append(f"{where}: oczekiwany obiekt {{type, default, help}}")
            continue
        unknown = sorted(set(spec) - MODULE_SPEC_KEYS)
        if unknown:
            errors.append(f"{where}: nieznane pola {unknown}"
                          + ("; fixed ma tylko rdzeń (minimum bezpieczeństwa)" if "fixed" in unknown else ""))
            continue
        t = spec.get("type")
        if t not in ("list", "string", "bool", "object"):
            errors.append(f"{where}: type to list, string, bool albo object")
            continue
        if not isinstance(spec.get("help"), str) or not spec["help"].strip():
            errors.append(f"{where}: brak help (opis pokazuje ck config i /ck)")
            continue
        bad = [f for f in MODULE_FLAGS if f in spec and not isinstance(spec[f], bool)]
        if bad:
            errors.append(f"{where}: {', '.join(bad)} to true albo false")
            continue
        choices, items = spec.get("choices"), spec.get("items")
        if choices is not None and (t != "string" or not isinstance(choices, list) or not choices
                                    or not all(isinstance(c, str) for c in choices)):
            errors.append(f"{where}: choices to niepusta lista napisów, tylko dla type string")
            continue
        if items is not None and (t != "list" or not isinstance(items, list) or not items
                                  or not all(isinstance(c, str) for c in items)):
            errors.append(f"{where}: items to niepusta lista napisów, tylko dla type list")
            continue
        if spec.get("tighten") and not choices:
            errors.append(f"{where}: tighten wymaga choices (od najsłabszej do najostrzejszej)")
            continue
        if (spec.get("narrow") or spec.get("grow")) and t != "list":
            errors.append(f"{where}: narrow i grow działają tylko dla list")
            continue
        if spec.get("narrow") and spec.get("grow"):
            errors.append(f"{where}: narrow i grow naraz się wykluczają")
            continue
        if "default" not in spec:
            errors.append(f"{where}: brak default")
            continue
        err = type_error(spec, spec["default"])
        if err:
            errors.append(f"{where}: default: {err}")
            continue
        out[f"{prefix}.{key}"] = {**copy.deepcopy(spec), "module": name}
    keys = sorted(out)
    for a, b in zip(keys, keys[1:]):
        if b.startswith(a + "."):
            errors.append(f"ustawienia: {a[len(prefix) + 1:]!r} jest kluczem i grupą naraz ({b[len(prefix) + 1:]!r})")
    return out, errors


def installed_schemas(root: Path) -> dict[str, dict]:
    """Schematy modułów z ich kopii w repo (`.ck-adlc/modules/<nazwa>/`), bez sieci. Kopia, której schemat
    nie przechodzi sprawdzenia, nie dodaje kluczy (`ck update` przywraca treść przypiętą w locku)."""
    out: dict[str, dict] = {}
    base = root / MODULE_DIR
    try:
        dirs = sorted(p for p in base.iterdir() if p.is_dir())
    except OSError:
        return out
    core = core_schema()
    for d in dirs:
        try:
            m = json.loads((d / "ck-module.json").read_text(encoding="utf-8"))
            rel = m["provides"]["config"]["schema"]
            if not isinstance(rel, str) or rel.startswith(("/", "\\")) or ".." in rel.replace("\\", "/").split("/"):
                continue
            raw = json.loads((d / rel).read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if m.get("name") != d.name:
            continue
        keys, errors = module_schema(d.name, raw, core)
        if not errors:
            out.update(keys)
    return out


def schema(root: Path | None = None) -> dict[str, dict]:
    """Schemat rdzenia i, w repo, schematy zainstalowanych modułów."""
    sch = core_schema()
    if root is not None:
        sch.update(installed_schemas(root))
    return sch


def default_source(spec: dict) -> str:
    return f"moduł {spec['module']}" if spec.get("module") else CORE


def home_dir() -> Path:
    """Katalog osoby; `CK_HOME` zmienia go (testy, kilka profili)."""
    env = os.environ.get("CK_HOME")
    return Path(env) if env else Path.home() / ".ck-adlc"


def person_file() -> Path:
    return home_dir() / "config.json"


def deep_merge(base: dict, over: dict) -> dict:
    """`over` na `base`: słowniki rekurencyjnie, inne wartości (listy, napisy, liczby) zastępowane."""
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _is_glob(x: str) -> bool:
    return any(c in x for c in "*?[")


def narrow(upper: list, lower: list) -> tuple[list, list]:
    """Przecięcie list wzorców. Z `lower` zostaje wpis równy wpisowi `upper` albo nazwa bez znaków wzorca
    pasująca do któregoś wzorca `upper`; wzorzec w `lower` mógłby objąć więcej niż `upper` (`a-*` wobec `a-?`),
    więc przechodzi tylko dosłownie. `*` w `lower` znaczy "bez dalszego zawężania". Zwraca (wynik, odrzucone)."""
    if "*" in lower:
        return list(upper), []
    if "*" in upper:
        return list(lower), []
    kept = [x for x in lower if x in upper
            or (not _is_glob(x) and any(fnmatch.fnmatchcase(x, pat) for pat in upper))]
    return kept, [x for x in lower if x not in kept]


_MISSING = object()


def _replaces(value, part: str) -> bool:
    """Czy wartość warstwy zastępuje obiekt nad częścią `part` czymś, co nie jest obiektem."""
    cur = value
    for seg in part.split("."):
        if not isinstance(cur, dict):
            return True
        if seg not in cur:
            return False
        cur = cur[seg]
    return False


def get_path(data: dict, key: str):
    cur = data
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return _MISSING
        cur = cur[part]
    return cur


def set_path(data: dict, key: str, value) -> None:
    parts = key.split(".")
    cur = data
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = cur[part] = {}
        cur = nxt
    cur[parts[-1]] = value


def unset_path(data: dict, key: str) -> bool:
    parts = key.split(".")
    chain = [data]
    for part in parts[:-1]:
        nxt = chain[-1].get(part)
        if not isinstance(nxt, dict):
            return False
        chain.append(nxt)
    if parts[-1] not in chain[-1]:
        return False
    del chain[-1][parts[-1]]
    for i in range(len(parts) - 2, -1, -1):          # puste słowniki po drodze też znikają
        if not chain[i + 1]:
            del chain[i][parts[i]]
    return True


def leaves(data: dict, known: dict, prefix: str = "") -> list[str]:
    """Klucze warstwy w zapisie z kropkami; schematowe obiekty (`models.tiers`) są liśćmi."""
    out = []
    for k, v in (data or {}).items():
        key = f"{prefix}{k}"
        if key in known or not isinstance(v, dict) or not v:
            out.append(key)
        else:
            out.extend(leaves(v, known, key + "."))
    return out


def object_leaves(value: dict, prefix: str = "") -> list[str]:
    """Wszystkie liście obiektu (`{"claude": {"fast": "x"}}` → `claude.fast`)."""
    out = []
    for k, v in value.items():
        if isinstance(v, dict) and v:
            out.extend(object_leaves(v, f"{prefix}{k}."))
        else:
            out.append(f"{prefix}{k}")
    return out


def type_error(spec: dict, value) -> str | None:
    t = spec.get("type")
    if t == "list":
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            return "oczekiwana lista napisów"
        bad = [x for x in value if spec.get("items") and x not in spec["items"]]
        if bad:
            return f"niedozwolone wartości {bad}; dozwolone: {spec['items']}"
    elif t == "string":
        if not isinstance(value, str):
            return "oczekiwany napis"
        if spec.get("choices") and value not in spec["choices"]:
            return f"niedozwolona wartość {value!r}; dozwolone: {spec['choices']}"
    elif t == "bool" and not isinstance(value, bool):
        return "oczekiwane true albo false"
    elif t == "object" and not isinstance(value, dict):
        return "oczekiwany obiekt"
    return None


def is_locked(key: str, locked: list) -> bool:
    return any(key == k or key.startswith(k + ".") for k in locked if isinstance(k, str))


def locked_parts(key: str, spec: dict, locked: list) -> list[str]:
    if spec.get("type") != "object":
        return []
    return [k[len(key) + 1:] for k in locked if isinstance(k, str) and k.startswith(key + ".")]


@dataclass
class Issue:
    key: str
    layer: str
    kind: str          # locked, fixed, projectOnly, type, enforced, org, narrow, tighten, unknown
    message: str

    @property
    def problem(self) -> bool:
        return self.kind in PROBLEM_KINDS


@dataclass
class Entry:
    value: object
    source: str
    spec: dict = field(default_factory=dict)
    locked: bool = False                  # zablokowany przez projekt (`locked`)
    locked_parts: list = field(default_factory=list)     # zablokowane przez projekt części obiektu
    enforced: bool = False                # ustawiony w `enforced` organizacji
    enforced_parts: list = field(default_factory=list)   # wymuszone części obiektu
    bound: bool = False                   # lista `narrow` ma już granicę (nie tylko wartość domyślną)
    floor: str | None = None              # minimum `tighten` z `enforced` organizacji


@dataclass
class Layer:
    name: str
    path: Path | None
    data: dict
    schema: dict | None = None            # tylko warstwa rdzenia: schemat z kluczami zainstalowanych modułów


@dataclass
class Resolved:
    entries: dict[str, Entry]
    issues: list[Issue]
    layers: list[Layer]
    org: dict | None = None               # {"extends", "path", "name"} gdy projekt wskazuje politykę

    def value(self, key: str):
        return self.entries[key].value

    def as_dict(self) -> dict:
        out: dict = {}
        for k, e in self.entries.items():
            set_path(out, k, copy.deepcopy(e.value))
        return out


def layer_files(root: Path | None) -> list[tuple[str, Path | None]]:
    files: list[tuple[str, Path | None]] = []
    if root is not None:
        files.append((PROJECT, root / PROJECT_FILE))
    files.append((PERSON, person_file()))
    if root is not None:
        files.append((PERSON_REPO, root / ME_FILE))
    return files


def _object(path: Path) -> dict:
    data = read_json(path, {})
    if not isinstance(data, dict):
        raise JsonError(f"{path}: oczekiwany obiekt JSON")
    return data


def org_source(root: Path, ref) -> tuple[dict | None, dict, str | None]:
    """Polityka dla `extends`: (treść, opis źródła, powód braku). Plik w repo (krok 1) albo `github:` (krok 2:
    tylko kopia lokalna przypięta w `adlc.lock.json`; sieć jest wyłącznie w `ck install` i `ck update`)."""
    from ck import orgsource

    info = {"extends": ref, "path": None, "name": None}
    if orgsource.is_remote(ref):
        try:
            remote = orgsource.parse(ref)
        except ValueError as e:
            return None, info, str(e)
        info.update(source="github", repo=f"{remote.owner}/{remote.repo}", ref=remote.ref, floating=remote.floating)
        pin = orgsource.pin_of(read_json(root / orgsource.LOCK_FILE, {}), ref)
        if pin is None:
            return None, info, f"extends: polityka {ref} nie jest jeszcze pobrana; uruchom ck update"
        info.update(commit=pin.get("commit"), sha256=pin["sha256"])
        data = orgsource.cached(pin["sha256"])
        if data is None:
            return None, info, (f"extends: brak lokalnej kopii polityki {ref} @ {str(pin.get('commit'))[:12]}; "
                                "uruchom ck install (pobierze przypiętą wersję)")
        try:
            policy = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as e:
            raise JsonError(f"kopia polityki {ref}: niepoprawny JSON ({e})") from None
    elif isinstance(ref, str) and ref.startswith(("git:", "http:", "https:")):
        return None, info, (f"extends: źródło {ref.split(':', 1)[0]}: nieobsługiwane; użyj pliku w repo "
                            "(./adlc.org.json) albo github:<właściciel>/<repo>/<plik>@<wersja>")
    elif not isinstance(ref, str) or not ref.strip():
        return None, info, "extends: oczekiwana ścieżka do pliku polityki organizacji"
    else:
        path = (root / ref).resolve()
        try:
            info["path"] = path.relative_to(root.resolve()).as_posix()
        except ValueError:
            return None, info, f"extends: {ref} wskazuje poza repozytorium; plik polityki musi być w repo"
        if not path.is_file():
            return None, info, f"extends: brak pliku polityki organizacji {ref}"
        info["source"] = "repo"
        policy = _object(path)
    if not isinstance(policy, dict):
        raise JsonError(f"polityka {ref}: oczekiwany obiekt JSON")
    info["name"] = policy.get("name")
    return policy, info, None


def load_layers(root: Path | None) -> tuple[list[Layer], list[Issue], dict | None]:
    """Warstwy od najsłabszej, problemy z ich wczytaniem i opis polityki organizacji.
    Brakujący plik warstwy to pusta warstwa; uszkodzony to JsonError."""
    sch = schema(root)
    core: dict = {}
    for k, spec in sch.items():
        set_path(core, k, copy.deepcopy(spec["default"]))
    layers = [Layer(CORE, None, core, sch)]
    issues: list[Issue] = []
    org = None
    files = [(n, p, _object(p) if p else {}) for n, p in layer_files(root)]
    project = next((d for n, _p, d in files if n == PROJECT), {})
    if root is not None:
        from ck import orgsource
        try:
            lock = read_json(root / orgsource.LOCK_FILE, {})
        except JsonError as e:
            lock = {}
            issues.append(Issue("adlc.lock.json", PROJECT, "org", str(e) if "konflikt" in str(e) else
                                f"{e}; popraw plik albo przywróć go z gita (git checkout -- adlc.lock.json)"))
        lock = lock if isinstance(lock, dict) else {}
        why = orgsource.detached(project.get("extends"), lock)
        pin = lock.get("org") if isinstance(lock.get("org"), dict) else None
        if why:
            issues.append(Issue("extends", PROJECT, "org-detached", why))
            # Obowiązuje nadal przypięta polityka: lokalna zmiana extends niczego nie luzuje.
            project = {**project, "extends": pin["extends"]}
        elif (pin and orgsource.is_remote(pin.get("extends")) and project.get("extends") != pin["extends"]
              and orgsource.is_remote(project.get("extends"))):
            issues.append(Issue("extends", PROJECT, "org-pending",
                                f"extends zmienione na {project['extends']}; do ck update (uruchom je) obowiązuje przypięta "
                                f"polityka {pin['extends']}"))
            project = {**project, "extends": pin["extends"]}
    if root is not None and "extends" in project:
        ref = project["extends"]
        policy, org, why = org_source(root, ref)
        path = root / org["path"] if org.get("path") else None
        if why:
            issues.append(Issue("extends", PROJECT, "org", why))
        else:
            if org.get("floating"):
                issues.append(Issue("extends", PROJECT, "org-floating",
                                    "wersja polityki nieprzypięta (gałąź albo brak @wersja); zalecany tag albo SHA"))
            for k in policy:
                if k not in ORG_KEYS:
                    issues.append(Issue(k, ORG, "unknown", f"nieznana sekcja pliku polityki; znane: {', '.join(ORG_KEYS)}"))
            for name, section in ((ORG, "defaults"), (ORG_ENFORCED, "enforced")):
                data = policy.get(section) or {}
                if not isinstance(data, dict):
                    issues.append(Issue(section, ORG, "type", "oczekiwany obiekt"))
                    data = {}
                layers.append(Layer(name, path, data))
    for name, path, data in files:
        layers.append(Layer(name, path, data))
    return layers, issues, org


def resolve(layers: list[Layer], sch: dict | None = None, issues: list[Issue] | None = None,
            org: dict | None = None) -> Resolved:
    if sch is None:
        sch = layers[0].schema if layers and layers[0].schema is not None else schema()
    issues = list(issues or [])
    project = next((lay.data for lay in layers if lay.name == PROJECT), {})
    locked = project.get("locked") if isinstance(project.get("locked"), list) else []
    entries = {k: Entry(copy.deepcopy(spec["default"]), default_source(spec), spec, is_locked(k, locked),
                        locked_parts(k, spec, locked)) for k, spec in sch.items()}
    for item in locked:
        # Literówka w `locked` niczego nie blokuje: wpis musi wskazywać klucz, jego grupę albo część obiektu.
        if not isinstance(item, str) or not any(k == item or k.startswith(item + ".") or
                                                (item.startswith(k + ".") and sch[k].get("type") == "object")
                                                for k in sch):
            issues.append(Issue("locked", PROJECT, "unknown", f"{item!r} nie wskazuje żadnego klucza; nic nie blokuje"))
    for lay in layers[1:]:
        name, data = lay.name, lay.data
        meta = {"extends"} if name == PROJECT else set()
        for key in leaves({k: v for k, v in data.items() if k not in meta}, sch):
            if key == "extends" or key.startswith("extends."):
                issues.append(Issue("extends", name, "unknown", f"extends działa tylko w {PROJECT_FILE}"))
                continue
            if key not in sch:
                issues.append(Issue(key, name, "unknown", _unknown(key, sch, layers)))
                continue
            value = get_path(data, key)
            if value is _MISSING and key in data:
                nested: dict = {}
                set_path(nested, key, data[key])
                issues.append(Issue(key, name, "type", "nazwa z kropkami nie jest ścieżką; zapisz klucz jako obiekty: "
                                    + json.dumps(nested, ensure_ascii=False)))
                continue
            _apply(entries[key], sch[key], key, name, value, issues)
    return Resolved(entries, issues, layers, org)


def _unknown(key: str, sch: dict, layers: list[Layer]) -> str:
    """Komunikat dla klucza spoza schematu; klucz w przestrzeni modułu mówi, czego brakuje."""
    name = "module-" + key.split(".", 1)[0]
    known = sorted(k for k, s in sch.items() if s.get("module") == name)
    if known:
        return f"moduł {name} nie ma takiego ustawienia (pomijam); jego klucze: {', '.join(known)}"
    wanted = {x for lay in layers for k in ("modules.enabled", "modules.required")
              for x in (get_path(lay.data, k) if isinstance(get_path(lay.data, k), list) else [])}
    if name in wanted:
        return (f"ustawienie modułu {name}, którego nie ma w repo albo który nie deklaruje ustawień (pomijam); "
                "uruchom ck update")
    return "nieznany klucz (pomijam)"


def _apply(entry: Entry, spec: dict, key: str, name: str, value, issues: list[Issue]) -> None:
    """Jedna wartość jednej warstwy na bieżący stan klucza."""
    person = name in PERSON_LAYERS
    below_org = name in (PROJECT, *PERSON_LAYERS)
    org_says = "ustawione przez organizację (enforced w pliku polityki)"
    err = type_error(spec, value)
    if err:
        issues.append(Issue(key, name, "type", err))
        return
    if spec.get("fixed"):
        if value != entry.value:
            issues.append(Issue(key, name, "fixed", "klucz stały rdzenia (minimum bezpieczeństwa), "
                                                     "żadna warstwa go nie zmienia"))
        return
    if spec.get("projectOnly") and person:
        issues.append(Issue(key, name, "projectOnly", f"ten klucz ustawia tylko projekt ({PROJECT_FILE})"))
        return
    if name in (ORG, ORG_ENFORCED) and key == "locked":
        issues.append(Issue(key, name, "org", "organizacja blokuje klucze przez sekcję enforced, nie przez locked"))
        return
    if person and entry.locked:
        if value != entry.value:
            issues.append(Issue(key, name, "locked", "klucz zablokowany przez projekt (locked)"))
        return

    if name == ORG_ENFORCED:
        entry.enforced, entry.source = True, name
        if spec.get("narrow"):
            if entry.bound:
                value, _dropped = narrow(entry.value, value)
            entry.value, entry.bound = list(value), True
        elif spec.get("tighten"):
            entry.value = entry.floor = value
        elif spec.get("type") == "object":
            entry.enforced_parts = object_leaves(value)
            entry.value = deep_merge(entry.value, value)
        else:
            entry.value = copy.deepcopy(value)
        return

    if spec.get("narrow"):
        if person or entry.bound:
            kept, dropped = narrow(entry.value, value)
            if dropped:
                kind = "enforced" if entry.enforced and not person else "narrow"
                issues.append(Issue(key, name, kind, f"lista może się tylko zwężać; poza listą wyższej warstwy "
                                                     f"({entry.source}): {dropped}"))
            entry.value, entry.source = kept, name
        else:
            entry.value, entry.source = list(value), name
            entry.bound = name != ORG               # `defaults` organizacji to tylko wartość domyślna
        return
    if spec.get("tighten"):
        order = spec["choices"]
        base = entry.value if person else entry.floor
        if base is not None and order.index(value) < order.index(base):
            kind, why = ("enforced", f"minimum organizacji to {base!r}") if base == entry.floor and entry.enforced \
                else ("tighten", f"osoba może tylko zaostrzyć (teraz {base!r})")
            issues.append(Issue(key, name, kind, f"{why}; dozwolone: {order[order.index(base):]}"))
            return
        entry.value, entry.source = value, name
        return
    if spec.get("grow") and entry.enforced and below_org:
        entry.value = list(dict.fromkeys([*entry.value, *value]))
        entry.source = name
        return
    if spec.get("type") == "object":
        value = copy.deepcopy(value)
        guarded = [(p, "enforced") for p in entry.enforced_parts] if below_org else []
        guarded += [(p, "locked") for p in entry.locked_parts] if person else []
        for part, kind in guarded:
            if _replaces(value, part):
                # Napis albo null zamiast obiektu nad zablokowaną częścią zastąpiłby ją razem z całym poddrzewem.
                issues.append(Issue(f"{key}.{part}", name, kind, org_says if kind == "enforced"
                                    else "część klucza zablokowana przez projekt (locked)"))
                return
            new = get_path(value, part)
            if new is not _MISSING and new != get_path(entry.value, part):
                issues.append(Issue(f"{key}.{part}", name, kind, org_says if kind == "enforced"
                                    else "część klucza zablokowana przez projekt (locked)"))
                unset_path(value, part)
        entry.value, entry.source = deep_merge(entry.value, value), name
        return
    if entry.enforced and below_org:
        if value != entry.value:
            issues.append(Issue(key, name, "enforced", org_says))
        return
    entry.value, entry.source = copy.deepcopy(value), name


def load(root: Path | None) -> Resolved:
    layers, issues, org = load_layers(root)
    return resolve(layers, issues=issues, org=org)


def parse_value(spec: dict, raw: str):
    """Wartość z linii poleceń: JSON, a gdy się nie da, napis; dla list także `a,b,c`."""
    try:
        value = json.loads(raw)
    except ValueError:
        value = raw
    if spec.get("type") == "list" and isinstance(value, str):
        value = [x.strip() for x in value.split(",") if x.strip()]
    if spec.get("type") == "string" and not isinstance(value, str):
        value = raw
    return value


class ConfigError(Exception):
    """Zapis ustawienia odrzucony; komunikat wyjaśnia dlaczego."""


def target_path(root: Path | None, layer: str) -> Path:
    if layer == PERSON:
        return person_file()
    if root is None:
        raise ConfigError("to nie jest repozytorium git; warstwy projektu i osoby w repo wymagają repo")
    return root / (PROJECT_FILE if layer == PROJECT else ME_FILE)


def _unknown_error(root: Path | None, key: str, sch: dict) -> ConfigError:
    try:
        layers = load_layers(root)[0]
    except JsonError:
        layers = []
    why = _unknown(key, sch, layers)
    if why.startswith("nieznany"):
        return ConfigError(f"nieznany klucz {key!r}; znane: {', '.join(sch)}")
    return ConfigError(f"{key}: {why.replace(' (pomijam)', '')}")


def trial(root: Path | None, layer: str, key: str, value) -> Resolved:
    """Ustawienia po próbnym zapisie `key = value` w warstwie `layer`; naruszenie reguł tej warstwy to ConfigError."""
    sch = schema(root)
    if key not in sch:
        raise _unknown_error(root, key, sch)
    if sch[key].get("fixed"):
        raise ConfigError(f"{key} to klucz stały rdzenia (minimum bezpieczeństwa); nie ma wyłącznika")
    layers, load_issues, org = load_layers(root)
    sch = layers[0].schema or sch
    trial_layers = copy.deepcopy(layers)
    target = next(lay for lay in trial_layers if lay.name == layer)
    set_path(target.data, key, value)
    resolved = resolve(trial_layers, sch, list(load_issues), org)
    for i in resolved.issues:
        if i.layer == layer and (i.key == key or i.key.startswith(key + ".")):
            raise ConfigError(f"{i.key}: {i.message}")
    return resolved


def set_value(root: Path | None, key: str, raw: str, layer: str) -> Path:
    """Zapis do warstwy po próbnym scaleniu: te same reguły co przy odczycie, więc `set` odrzuca dokładnie to,
    co `ck config` i `ck info` zgłosiłyby jako naruszenie albo pominięcie."""
    sch = schema(root)
    if key not in sch:
        raise _unknown_error(root, key, sch)
    path = target_path(root, layer)
    value = parse_value(sch[key], raw)
    trial(root, layer, key, value)
    data = read_json(path, {})
    set_path(data, key, value)
    write_json(path, data)
    return path


def unset_value(root: Path | None, key: str, layer: str) -> tuple[Path, bool]:
    path = target_path(root, layer)
    data = read_json(path, {})
    removed = unset_path(data, key)
    if removed:
        write_json(path, data)
    return path, removed
