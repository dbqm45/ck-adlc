"""Layered settings (plan, section 7; ADR-0004, ADR-0006). Ported from `tf` `core/factory/packs.py`
(`deep_merge`, `narrowed_modes`, `config_layers`, `org_defaults`): YAML → JSON.

Order from the weakest:

1. core: default values from the schema (`schema.json`);
2. organization: the policy file named by `extends` in `adlc.config.json`; the `defaults` section holds
   recommendations, the `enforced` section holds limits for all lower layers;
3. project: `adlc.config.json`;
4. person: `~/.ck-adlc/config.json`, then `.ck-adlc/me.json` (the person in this repo).

Rules:

- objects are merged deeply; for simple values and lists the lower layer replaces the higher one;
- `narrow` (lists of patterns): a default value (core, the organization's `defaults`) restricts nothing; the first
  layer above the person that sets it (the organization's `enforced` or the project) defines the list, and every
  lower one only narrows it; the person always only narrows; a pattern from a lower layer passes only literally;
- `tighten` (a choice from the ordered `choices` list): the person picks only a value stricter than the current one;
  a value from the organization's `enforced` is a minimum for the project too;
- `grow` (a list, e.g. `modules.required`): after the organization's `enforced`, lower layers can only append;
- `fixed`: a core key with no off switch in any layer;
- `projectOnly`: the person does not set the key (only the organization or the project);
- `locked` (in the project): keys or key prefixes the person does not change; in an object key
  (`models.tiers`) a part can be locked (`models.tiers.claude`);
- every other key from the organization's `enforced` is locked for the project and the person (in an object:
  the given parts).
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
CORE, ORG, ORG_ENFORCED = "core", "organization", "organization (enforced)"
PROJECT, PERSON, PERSON_REPO = "project", "person", "person (repo)"
LAYER_ORDER = (CORE, ORG, ORG_ENFORCED, PROJECT, PERSON, PERSON_REPO)
PERSON_LAYERS = (PERSON, PERSON_REPO)
ORG_KEYS = ("name", "description", "$schema", "defaults", "enforced")
# Violations that `ck info` treats as a problem (code 1); the others are warnings.
PROBLEM_KINDS = {"locked", "fixed", "projectOnly", "type", "enforced", "org", "org-detached", "org-pending"}


def core_schema() -> dict[str, dict]:
    return json.loads(resources.files("ck").joinpath("schema.json").read_text(encoding="utf-8"))


MODULE_DIR = ".ck-adlc/modules"
MODULE_FLAGS = ("narrow", "tighten", "grow", "projectOnly")
MODULE_SPEC_KEYS = {"type", "default", "help", "choices", "items", *MODULE_FLAGS}
MODULE_KEY_RE = re.compile(r"^[a-z][A-Za-z0-9]*(?:\.[a-z][A-Za-z0-9]*)*$")
RESERVED_TOP = {"extends", "$schema"}


def module_prefix(name: str) -> str:
    """Key namespace of a module: the name without `module-` (`module-workflow` → `workflow.*`)."""
    return name[len("module-"):] if name.startswith("module-") else name


def module_schema(name: str, raw, core: dict | None = None) -> tuple[dict[str, dict], list[str]]:
    """Schema of module settings (`provides.config.schema`) in the `<prefix>.` namespace: (keys → spec, errors).
    Same format as the core schema; without `fixed`, because only the core sets the security minimum."""
    core = core if core is not None else core_schema()
    prefix = module_prefix(name)
    errors: list[str] = []
    if prefix in {k.split(".", 1)[0] for k in core} | RESERVED_TOP:
        return {}, [f"settings: namespace {prefix}.* belongs to the core; a module with settings needs another name"]
    if not isinstance(raw, dict) or not raw:
        return {}, ["settings: the schema is a non-empty object {key: {type, default, help}}"]
    out: dict[str, dict] = {}
    for key, spec in raw.items():
        where = f"settings: {key!r}"
        if not isinstance(key, str) or not MODULE_KEY_RE.match(key):
            errors.append(f"{where}: a name is dot-separated parts starting with a lowercase letter (letters, digits), "
                          "e.g. review.mode")
            continue
        if not isinstance(spec, dict):
            errors.append(f"{where}: expected an object {{type, default, help}}")
            continue
        unknown = sorted(set(spec) - MODULE_SPEC_KEYS)
        if unknown:
            errors.append(f"{where}: unknown fields {unknown}"
                          + ("; only the core has fixed (security minimum)" if "fixed" in unknown else ""))
            continue
        t = spec.get("type")
        if t not in ("list", "string", "bool", "object"):
            errors.append(f"{where}: type is list, string, bool or object")
            continue
        if not isinstance(spec.get("help"), str) or not spec["help"].strip():
            errors.append(f"{where}: help missing (ck config and /ck show this description)")
            continue
        bad = [f for f in MODULE_FLAGS if f in spec and not isinstance(spec[f], bool)]
        if bad:
            errors.append(f"{where}: {', '.join(bad)} must be true or false")
            continue
        choices, items = spec.get("choices"), spec.get("items")
        if choices is not None and (t != "string" or not isinstance(choices, list) or not choices
                                    or not all(isinstance(c, str) for c in choices)):
            errors.append(f"{where}: choices is a non-empty list of strings, only for type string")
            continue
        if items is not None and (t != "list" or not isinstance(items, list) or not items
                                  or not all(isinstance(c, str) for c in items)):
            errors.append(f"{where}: items is a non-empty list of strings, only for type list")
            continue
        if spec.get("tighten") and not choices:
            errors.append(f"{where}: tighten requires choices (from the weakest to the strictest)")
            continue
        if (spec.get("narrow") or spec.get("grow")) and t != "list":
            errors.append(f"{where}: narrow and grow work only for list")
            continue
        if spec.get("narrow") and spec.get("grow"):
            errors.append(f"{where}: narrow and grow are mutually exclusive")
            continue
        if "default" not in spec:
            errors.append(f"{where}: default missing")
            continue
        err = type_error(spec, spec["default"])
        if err:
            errors.append(f"{where}: default: {err}")
            continue
        out[f"{prefix}.{key}"] = {**copy.deepcopy(spec), "module": name}
    keys = sorted(out)
    for a, b in zip(keys, keys[1:]):
        if b.startswith(a + "."):
            errors.append(f"settings: {a[len(prefix) + 1:]!r} is both a key and a group ({b[len(prefix) + 1:]!r})")
    return out, errors


def installed_schemas(root: Path) -> dict[str, dict]:
    """Module schemas from their copies in the repo (`.ck-adlc/modules/<name>/`), without network. A copy whose schema
    does not pass the check adds no keys (`ck update` restores the content pinned in the lock)."""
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
    """Core schema and, in a repo, the schemas of installed modules."""
    sch = core_schema()
    if root is not None:
        sch.update(installed_schemas(root))
    return sch


def default_source(spec: dict) -> str:
    return f"module {spec['module']}" if spec.get("module") else CORE


def home_dir() -> Path:
    """The person's directory; `CK_HOME` changes it (tests, several profiles)."""
    env = os.environ.get("CK_HOME")
    return Path(env) if env else Path.home() / ".ck-adlc"


def person_file() -> Path:
    return home_dir() / "config.json"


def deep_merge(base: dict, over: dict) -> dict:
    """`over` on top of `base`: dicts recursively, other values (lists, strings, numbers) replaced."""
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _is_glob(x: str) -> bool:
    return any(c in x for c in "*?[")


def narrow(upper: list, lower: list) -> tuple[list, list]:
    """Intersection of pattern lists. From `lower` we keep an entry equal to an `upper` entry or a name without pattern
    characters that matches some `upper` pattern; a pattern in `lower` could cover more than `upper` (`a-*` vs `a-?`),
    so it passes only literally. `*` in `lower` means "no further narrowing". Returns (result, rejected)."""
    if "*" in lower:
        return list(upper), []
    if "*" in upper:
        return list(lower), []
    kept = [x for x in lower if x in upper
            or (not _is_glob(x) and any(fnmatch.fnmatchcase(x, pat) for pat in upper))]
    return kept, [x for x in lower if x not in kept]


_MISSING = object()


def _replaces(value, part: str) -> bool:
    """Whether the layer's value replaces an object above `part` with something that is not an object."""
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
    for i in range(len(parts) - 2, -1, -1):          # empty dicts along the way disappear too
        if not chain[i + 1]:
            del chain[i][parts[i]]
    return True


def leaves(data: dict, known: dict, prefix: str = "") -> list[str]:
    """The layer's keys in dotted form; schema objects (`models.tiers`) are leaves."""
    out = []
    for k, v in (data or {}).items():
        key = f"{prefix}{k}"
        if key in known or not isinstance(v, dict) or not v:
            out.append(key)
        else:
            out.extend(leaves(v, known, key + "."))
    return out


def object_leaves(value: dict, prefix: str = "") -> list[str]:
    """All leaves of an object (`{"claude": {"fast": "x"}}` → `claude.fast`)."""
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
            return "expected a list of strings"
        bad = [x for x in value if spec.get("items") and x not in spec["items"]]
        if bad:
            return f"values not allowed {bad}; allowed: {spec['items']}"
    elif t == "string":
        if not isinstance(value, str):
            return "expected a string"
        if spec.get("choices") and value not in spec["choices"]:
            return f"value not allowed {value!r}; allowed: {spec['choices']}"
    elif t == "bool" and not isinstance(value, bool):
        return "expected true or false"
    elif t == "object" and not isinstance(value, dict):
        return "expected an object"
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
    locked: bool = False                  # locked by the project (`locked`)
    locked_parts: list = field(default_factory=list)     # parts of the object locked by the project
    enforced: bool = False                # set in the organization's `enforced`
    enforced_parts: list = field(default_factory=list)   # enforced parts of the object
    bound: bool = False                   # the `narrow` list already has a limit (not just a default value)
    floor: str | None = None              # `tighten` minimum from the organization's `enforced`


@dataclass
class Layer:
    name: str
    path: Path | None
    data: dict
    schema: dict | None = None            # core layer only: schema with the keys of installed modules


@dataclass
class Resolved:
    entries: dict[str, Entry]
    issues: list[Issue]
    layers: list[Layer]
    org: dict | None = None               # {"extends", "path", "name"} when the project points to a policy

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
        raise JsonError(f"{path}: expected a JSON object")
    return data


def org_source(root: Path, ref) -> tuple[dict | None, dict, str | None]:
    """Policy for `extends`: (content, source description, reason if missing). A file in the repo (step 1) or `github:`
    (step 2: only the local copy pinned in `adlc.lock.json`; network only in `ck install` and `ck update`)."""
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
            return None, info, f"extends: policy {ref} has not been fetched yet; run ck update"
        info.update(commit=pin.get("commit"), sha256=pin["sha256"])
        data = orgsource.cached(pin["sha256"])
        if data is None:
            return None, info, (f"extends: no local copy of policy {ref} @ {str(pin.get('commit'))[:12]}; "
                                "run ck install (it fetches the pinned version)")
        try:
            policy = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as e:
            raise JsonError(f"copy of policy {ref}: invalid JSON ({e})") from None
    elif isinstance(ref, str) and ref.startswith(("git:", "http:", "https:")):
        return None, info, (f"extends: source {ref.split(':', 1)[0]}: not supported; use a file in the repo "
                            "(./adlc.org.json) or github:<owner>/<repo>/<file>@<version>")
    elif not isinstance(ref, str) or not ref.strip():
        return None, info, "extends: expected a path to the organization's policy file"
    else:
        path = (root / ref).resolve()
        try:
            info["path"] = path.relative_to(root.resolve()).as_posix()
        except ValueError:
            return None, info, f"extends: {ref} points outside the repository; the policy file must be in the repo"
        if not path.is_file():
            return None, info, f"extends: no organization policy file {ref}"
        info["source"] = "repo"
        policy = _object(path)
    if not isinstance(policy, dict):
        raise JsonError(f"policy {ref}: expected a JSON object")
    info["name"] = policy.get("name")
    return policy, info, None


def load_layers(root: Path | None) -> tuple[list[Layer], list[Issue], dict | None]:
    """Layers from the weakest, problems with loading them and a description of the organization's policy.
    A missing layer file is an empty layer; a damaged one is a JsonError."""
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
            issues.append(Issue("adlc.lock.json", PROJECT, "org", str(e) if "conflict" in str(e) else
                                f"{e}; fix the file or restore it from git (git checkout -- adlc.lock.json)"))
        lock = lock if isinstance(lock, dict) else {}
        why = orgsource.detached(project.get("extends"), lock)
        pin = lock.get("org") if isinstance(lock.get("org"), dict) else None
        if why:
            issues.append(Issue("extends", PROJECT, "org-detached", why))
            # The pinned policy still applies: a local change of extends loosens nothing.
            project = {**project, "extends": pin["extends"]}
        elif (pin and orgsource.is_remote(pin.get("extends")) and project.get("extends") != pin["extends"]
              and orgsource.is_remote(project.get("extends"))):
            issues.append(Issue("extends", PROJECT, "org-pending",
                                f"extends changed to {project['extends']}; until ck update (run it) the pinned "
                                f"policy {pin['extends']} applies"))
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
                                    "policy version not pinned (branch or no @version); a tag or SHA is recommended"))
            for k in policy:
                if k not in ORG_KEYS:
                    issues.append(Issue(k, ORG, "unknown", f"unknown policy section; known: {', '.join(ORG_KEYS)}"))
            for name, section in ((ORG, "defaults"), (ORG_ENFORCED, "enforced")):
                data = policy.get(section) or {}
                if not isinstance(data, dict):
                    issues.append(Issue(section, ORG, "type", "expected an object"))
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
        # A typo in `locked` locks nothing: an entry must point to a key, its group or a part of an object.
        if not isinstance(item, str) or not any(k == item or k.startswith(item + ".") or
                                                (item.startswith(k + ".") and sch[k].get("type") == "object")
                                                for k in sch):
            issues.append(Issue("locked", PROJECT, "unknown", f"{item!r} does not match any key; it locks nothing"))
    for lay in layers[1:]:
        name, data = lay.name, lay.data
        meta = {"extends"} if name == PROJECT else set()
        for key in leaves({k: v for k, v in data.items() if k not in meta}, sch):
            if key == "extends" or key.startswith("extends."):
                issues.append(Issue("extends", name, "unknown", f"extends works only in {PROJECT_FILE}"))
                continue
            if key not in sch:
                issues.append(Issue(key, name, "unknown", _unknown(key, sch, layers)))
                continue
            value = get_path(data, key)
            if value is _MISSING and key in data:
                nested: dict = {}
                set_path(nested, key, data[key])
                issues.append(Issue(key, name, "type", "a dotted name is not a path; write the key as objects: "
                                    + json.dumps(nested, ensure_ascii=False)))
                continue
            _apply(entries[key], sch[key], key, name, value, issues)
    return Resolved(entries, issues, layers, org)


def _unknown(key: str, sch: dict, layers: list[Layer]) -> str:
    """Message for a key outside the schema; a key in a module's namespace says what is missing."""
    name = "module-" + key.split(".", 1)[0]
    known = sorted(k for k, s in sch.items() if s.get("module") == name)
    if known:
        return f"module {name} has no such setting (skipped); its keys: {', '.join(known)}"
    wanted = {x for lay in layers for k in ("modules.enabled", "modules.required")
              for x in (get_path(lay.data, k) if isinstance(get_path(lay.data, k), list) else [])}
    if name in wanted:
        return (f"setting of module {name}, which is not in the repo or does not declare settings (skipped); "
                "run ck update")
    return "unknown key (skipped)"


def _apply(entry: Entry, spec: dict, key: str, name: str, value, issues: list[Issue]) -> None:
    """One value of one layer applied to the current state of the key."""
    person = name in PERSON_LAYERS
    below_org = name in (PROJECT, *PERSON_LAYERS)
    org_says = "set by the organization (enforced in the policy file)"
    err = type_error(spec, value)
    if err:
        issues.append(Issue(key, name, "type", err))
        return
    if spec.get("fixed"):
        if value != entry.value:
            issues.append(Issue(key, name, "fixed", "fixed core key (security minimum), "
                                                     "no layer changes it"))
        return
    if spec.get("projectOnly") and person:
        issues.append(Issue(key, name, "projectOnly", f"only the project sets this key ({PROJECT_FILE})"))
        return
    if name in (ORG, ORG_ENFORCED) and key == "locked":
        issues.append(Issue(key, name, "org", "the organization locks keys through the enforced section, not locked"))
        return
    if person and entry.locked:
        if value != entry.value:
            issues.append(Issue(key, name, "locked", "key locked by the project (locked)"))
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
                issues.append(Issue(key, name, kind, f"the list can only be narrowed; outside the higher layer's list "
                                                     f"({entry.source}): {dropped}"))
            entry.value, entry.source = kept, name
        else:
            entry.value, entry.source = list(value), name
            entry.bound = name != ORG               # the organization's `defaults` are only a default value
        return
    if spec.get("tighten"):
        order = spec["choices"]
        base = entry.value if person else entry.floor
        if base is not None and order.index(value) < order.index(base):
            kind, why = ("enforced", f"organization minimum is {base!r}") if base == entry.floor and entry.enforced \
                else ("tighten", f"a person can only tighten (now {base!r})")
            issues.append(Issue(key, name, kind, f"{why}; allowed: {order[order.index(base):]}"))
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
                # A string or null instead of an object above a locked part would replace it with its whole subtree.
                issues.append(Issue(f"{key}.{part}", name, kind, org_says if kind == "enforced"
                                    else "part of the key locked by the project (locked)"))
                return
            new = get_path(value, part)
            if new is not _MISSING and new != get_path(entry.value, part):
                issues.append(Issue(f"{key}.{part}", name, kind, org_says if kind == "enforced"
                                    else "part of the key locked by the project (locked)"))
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
    """A value from the command line: JSON, and if that fails, a string; for a list also `a,b,c`."""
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
    """Saving a setting was refused; the message explains why."""


def target_path(root: Path | None, layer: str) -> Path:
    if layer == PERSON:
        return person_file()
    if root is None:
        raise ConfigError("this is not a git repository; the project and person (repo) layers need a repo")
    return root / (PROJECT_FILE if layer == PROJECT else ME_FILE)


def _unknown_error(root: Path | None, key: str, sch: dict) -> ConfigError:
    try:
        layers = load_layers(root)[0]
    except JsonError:
        layers = []
    why = _unknown(key, sch, layers)
    if why.startswith("unknown"):
        return ConfigError(f"unknown key {key!r}; known: {', '.join(sch)}")
    return ConfigError(f"{key}: {why.replace(' (skipped)', '')}")


def trial(root: Path | None, layer: str, key: str, value) -> Resolved:
    """Settings after a trial write of `key = value` in layer `layer`; breaking that layer's rules is a ConfigError."""
    sch = schema(root)
    if key not in sch:
        raise _unknown_error(root, key, sch)
    if sch[key].get("fixed"):
        raise ConfigError(f"{key} is a fixed core key (security minimum); it has no off switch")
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
    """Writes to a layer after a trial merge: the same rules as on read, so `set` refuses exactly what
    `ck config` and `ck info` would report as a violation or skip."""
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
