"""Ustawienia w trzech warstwach (plan, sekcja 7; ADR-0004). Przeniesione z `tf` `core/factory/packs.py`
(`deep_merge`, `narrowed_modes`, `config_layers`): YAML → JSON, sześć warstw → trzy (cztery pliki).

Kolejność od najsłabszej: rdzeń (schemat), projekt (`adlc.config.json`), osoba (`~/.ck-adlc/config.json`),
osoba w repo (`.ck-adlc/me.json`). Reguły:

- obiekty scalane głęboko, wartości proste i listy: niższa warstwa zastępuje wyższą;
- `narrow`: domyślna wartość rdzenia to tylko domyślna; pierwsza warstwa ponad osobą, która ją ustawia (projekt,
  później organizacja), wyznacza listę, a każda niższa ją tylko zwęża (przecięcie wzorców), nigdy nie przywraca
  tego, co wyższa warstwa zabrała; warstwy osoby zawsze tylko zwężają;
- `fixed`: klucz rdzenia bez wyłącznika w żadnej warstwie;
- `projectOnly`: klucz ustawia tylko projekt;
- `locked` (w projekcie): klucze albo prefiksy kluczy, których osoba nie zmienia; w kluczu-obiekcie
  (`models.tiers`) można zablokować część (`models.tiers.claude`);
- `personTighten`: osoba może wybrać tylko wartość ostrzejszą (dalszą na liście `choices`).
"""

from __future__ import annotations

import copy
import fnmatch
import json
import os
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from ck.fsutil import JsonError, read_json, write_json

PROJECT_FILE = "adlc.config.json"
ME_FILE = ".ck-adlc/me.json"
CORE, PROJECT, PERSON, PERSON_REPO = "rdzeń", "projekt", "osoba", "osoba (repo)"
PERSON_LAYERS = (PERSON, PERSON_REPO)
# Naruszenia, które `ck info` traktuje jako problem (kod 1); pozostałe to ostrzeżenia.
PROBLEM_KINDS = {"locked", "fixed", "projectOnly", "type"}


def schema() -> dict[str, dict]:
    return json.loads(resources.files("ck").joinpath("schema.json").read_text(encoding="utf-8"))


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


def narrows(layer: str, current_source: str) -> bool:
    """Czy warstwa `layer` zwęża listę `narrow`, czy ją wyznacza (patrz opis modułu)."""
    return layer in PERSON_LAYERS or current_source != CORE


_MISSING = object()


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


def locked_violations(entry: "Entry", value: dict) -> list[str]:
    """Zablokowane części, które `value` próbuje zmienić."""
    out = []
    for part in entry.locked_parts:
        new = get_path(value, part)
        if new is not _MISSING and new != get_path(entry.value, part):
            out.append(part)
    return out


@dataclass
class Issue:
    key: str
    layer: str
    kind: str          # locked, fixed, projectOnly, type, narrow, tighten, unknown
    message: str

    @property
    def problem(self) -> bool:
        return self.kind in PROBLEM_KINDS


@dataclass
class Entry:
    value: object
    source: str
    spec: dict = field(default_factory=dict)
    locked: bool = False
    locked_parts: list = field(default_factory=list)     # zablokowane części klucza-obiektu (`claude.fast`)


@dataclass
class Resolved:
    entries: dict[str, Entry]
    issues: list[Issue]
    layers: list[tuple[str, Path | None, dict]]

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


def load_layers(root: Path | None) -> list[tuple[str, Path | None, dict]]:
    """Warstwy od najsłabszej; brakujący plik to pusta warstwa, uszkodzony to JsonError."""
    sch = schema()
    layers: list[tuple[str, Path | None, dict]] = [(CORE, None, {})]
    for k, spec in sch.items():
        set_path(layers[0][2], k, copy.deepcopy(spec["default"]))
    for name, path in layer_files(root):
        data = read_json(path, {}) if path else {}
        if not isinstance(data, dict):
            raise JsonError(f"{path}: oczekiwany obiekt JSON")
        layers.append((name, path, data))
    return layers


def resolve(layers: list[tuple[str, Path | None, dict]], sch: dict | None = None) -> Resolved:
    sch = sch if sch is not None else schema()
    project = next((d for n, _p, d in layers if n == PROJECT), {})
    locked = project.get("locked") if isinstance(project.get("locked"), list) else []
    entries = {k: Entry(copy.deepcopy(spec["default"]), CORE, spec, is_locked(k, locked),
                        locked_parts(k, spec, locked)) for k, spec in sch.items()}
    issues: list[Issue] = []
    for name, _path, data in layers[1:]:
        for key in leaves(data, sch):
            if key not in sch:
                issues.append(Issue(key, name, "unknown", "nieznany klucz (pomijam)"))
                continue
            spec, entry, value = sch[key], entries[key], get_path(data, key)
            person = name in PERSON_LAYERS
            err = type_error(spec, value)
            if err:
                issues.append(Issue(key, name, "type", err))
            elif spec.get("fixed"):
                if value != entry.value:
                    issues.append(Issue(key, name, "fixed", "klucz stały rdzenia, żadna warstwa go nie zmienia"))
            elif spec.get("projectOnly") and name != PROJECT:
                issues.append(Issue(key, name, "projectOnly", "ten klucz ustawia tylko projekt (adlc.config.json)"))
            elif person and entry.locked:
                if value != entry.value:
                    issues.append(Issue(key, name, "locked", "klucz zablokowany przez projekt (locked)"))
            elif spec.get("narrow"):
                if narrows(name, entry.source):
                    kept, dropped = narrow(entry.value, value)
                    if dropped:
                        issues.append(Issue(key, name, "narrow",
                                            f"poza listą wyższej warstwy, pomijam: {dropped}"))
                    entry.value, entry.source = kept, name
                else:
                    entry.value, entry.source = list(value), name
            elif person and spec.get("personTighten"):
                order = spec["choices"]
                if order.index(value) < order.index(entry.value):
                    issues.append(Issue(key, name, "tighten",
                                        f"osoba może tylko zaostrzyć ({entry.value!r} → {value!r} pominięte)"))
                else:
                    entry.value, entry.source = value, name
            elif spec.get("type") == "object":
                if person and entry.locked_parts:
                    value = copy.deepcopy(value)
                    for part in locked_violations(entry, value):
                        issues.append(Issue(f"{key}.{part}", name, "locked",
                                            "część klucza zablokowana przez projekt (locked)"))
                        unset_path(value, part)
                entry.value, entry.source = deep_merge(entry.value, value), name
            else:
                entry.value, entry.source = copy.deepcopy(value), name
    return Resolved(entries, issues, layers)


def load(root: Path | None) -> Resolved:
    return resolve(load_layers(root))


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


def set_value(root: Path | None, key: str, raw: str, layer: str) -> Path:
    sch = schema()
    if key not in sch:
        raise ConfigError(f"nieznany klucz {key!r}; znane: {', '.join(sch)}")
    spec = sch[key]
    value = parse_value(spec, raw)
    err = type_error(spec, value)
    if err:
        raise ConfigError(f"{key}: {err}")
    if spec.get("fixed"):
        raise ConfigError(f"{key} to klucz stały rdzenia (minimum bezpieczeństwa); nie ma wyłącznika")
    if spec.get("projectOnly") and layer != PROJECT:
        raise ConfigError(f"{key} ustawia tylko projekt: ck config set {key} … --project")
    layers = load_layers(root)
    below = resolve([lay for lay in layers if lay[0] != layer and _rank(lay[0]) < _rank(layer)], sch)
    if layer in PERSON_LAYERS:
        if below.entries[key].locked:
            raise ConfigError(f"{key} jest zablokowany przez projekt (locked w {PROJECT_FILE}); zmienia go tylko zespół")
        parts = locked_violations(below.entries[key], value) if isinstance(value, dict) else []
        if parts:
            raise ConfigError(f"{key}: zablokowane przez projekt (locked): {', '.join(key + '.' + x for x in parts)}")
        if spec.get("personTighten"):
            order = spec["choices"]
            if order.index(value) < order.index(below.value(key)):
                raise ConfigError(f"{key}: osoba może tylko zaostrzyć (teraz {below.value(key)!r}, "
                                  f"dozwolone: {order[order.index(below.value(key)):]})")
    if spec.get("narrow") and narrows(layer, below.entries[key].source):
        _kept, dropped = narrow(below.value(key), value)
        if dropped:
            raise ConfigError(f"{key}: lista może się tylko zwężać; poza listą wyższej warstwy: {dropped}")
    path = target_path(root, layer)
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


def _rank(layer: str) -> int:
    return [CORE, PROJECT, PERSON, PERSON_REPO].index(layer)
