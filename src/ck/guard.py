"""`ck guard bash|paths`: jeden punkt wejścia dla hooków czterech narzędzi (plan 10.1, zasady 6–9).

Wejście (stdin, JSON) w kształcie:
- Claude Code i Codex: `{"tool_name", "tool_input", "cwd"}`; edycja w Codex to tekst `apply_patch` w `tool_input.command`;
- Gemini CLI: `run_shell_command`, `write_file`, `replace`; ścieżki względne wobec `cwd`;
- Copilot: `{"toolName", "toolArgs"}` (`bash`, `create`, `edit`, `view`, `apply_patch`) albo kształt Claude.

Decyzje:
- odmowa: kod 2 i powód na stderr; tak blokuje każde z czterech narzędzi;
- pytanie człowieka: JSON w formacie narzędzia; bez człowieka (`--headless`, `CK_GUARD_HEADLESS=1`, `CI`) staje się
  odmową, bo w trybie bez okna `ask` wiesza sesję (Gemini) albo i tak jest odrzucane;
- brak zastrzeżeń: kod 0 bez wyjścia (zwykłe uprawnienia narzędzia; `allow` pominąłby pytania narzędzia).
Każdy wyjątek to odmowa (guard zamyka się przy błędzie).

Wzorce poleceń i rozpoznawanie zapisów przez powłokę pochodzą z `tf` (`guard_bash.py`, `guard_paths.py`,
korpus `tools/stress/corpus/guards.yaml`).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ck import config, repo, secrets

ALLOW, ASK, DENY = "allow", "ask", "deny"
_RANK = {ALLOW: 0, ASK: 1, DENY: 2}

# ---------------------------------------------------------------- polecenia powłoki

RM_FLAG = r"(?:-{1,2}[a-zA-Z-]+\s+)"
SECRET_FILE_ARG = (r"(\.env(?!\.(example|sample|template|dist))\b(?![\w(])|id_rsa|id_ed25519|[\w-]+\.(pem|p12|pfx|key)(?![\w.])|"
                   r"\.aws/credentials|\.ssh/|\.git-credentials|\.kube/config|\.docker/config\.json|\.config/gh/hosts|"
                   r"\.netrc|\.npmrc|\.pypirc)")
# Zawsze odmowa: niszczące, wyprowadzające sekrety albo obchodzące zabezpieczenia. Nie zależy od ustawień.
DANGEROUS = [
    (rf"\brm\s+(?={RM_FLAG}*(?:-[a-zA-Z]*r[a-zA-Z]*|--recursive)\s)(?={RM_FLAG}*(?:-[a-zA-Z]*f[a-zA-Z]*|--force)\s)"
     r"(?:-{1,2}[a-zA-Z-]+\s+)+(/|/\*|~/?|\$\{?HOME\}?/?|\.\.?/?|\*)(\s|$|[\"'`);&|])",
     "rm -rf na katalogu głównym, domowym albo bieżącym"),
    (r"--no-preserve-root", "rm --no-preserve-root"),
    (r"\brm\s+(?:-{1,2}[a-zA-Z-]+\s+)+(\./)?\.git/?(\s|$|[;&|])", "usunięcie historii repozytorium (.git)"),
    (r"\bgit\s+push\b.*(\s--force(?!-with-lease)|\s-[a-zA-Z]*f[a-zA-Z]*\b|\s\+\S+)",
     "git push --force (po zgodzie człowieka: --force-with-lease, uruchomione przez niego)"),
    (r"\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(sh|bash|zsh|python3?|py|node)\b", "pobranie i uruchomienie skryptu z sieci (curl | sh)"),
    (r"\b(sh|bash|zsh)\s+(-c\s+)?[\"']?\$\(\s*(curl|wget)\b|<\(\s*(curl|wget)\b", "pobranie i uruchomienie skryptu z sieci"),
    (r"\b(iwr|irm|invoke-webrequest|invoke-restmethod)\b[^;&]*\|\s*(iex|invoke-expression)\b|"
     r"\b(iex|invoke-expression)\s*\(?\s*\(?\s*(iwr|irm|new-object\s+net\.webclient)",
     "pobranie i uruchomienie skryptu PowerShell z sieci (irm | iex)"),
    (r"\bbase64\s+(-d|-D|--decode)\b[^;&]*\|\s*(sudo\s+)?(sh|bash|zsh|python3?|py|node|perl)\b",
     "dekodowanie base64 i uruchomienie w powłoce (typowe dla ClickFix)"),
    (r"\bmshta(\.exe)?\s+\S", "mshta (typowe dla ClickFix)"),
    (r"(^|[;&|]\s*)(printenv|env|export(\s+-p)?|declare\s+-[a-zA-Z]*[px][a-zA-Z]*|Get-ChildItem\s+env:|gci\s+env:)\s*($|[;&|>])",
     "wypisanie wszystkich zmiennych środowiskowych (mogą zawierać sekrety)"),
    (r"\b(cat|less|more|head|tail|bat|strings|xxd|od|hexdump|base64|source|type|gc|Get-Content|"
     r"vi|vim|nvim|view|nano|emacs|micro|code|subl|notepad|gedit)\s+[^;&|]*"
     + SECRET_FILE_ARG, "odczyt pliku z sekretami"),
    (r"(^|[;&|(]\s*)\.\s+[^;&|]*" + SECRET_FILE_ARG, "wczytanie pliku z sekretami do powłoki (. .env)"),
    (r"\bgit\s+(show|cat-file|log|blame|grep|archive)\b[^;&|]*[\s:/]" + SECRET_FILE_ARG,
     "odczyt pliku z sekretami z historii gita"),
    (r"\b(cp|scp|rsync|copy|Copy-Item)\s+(?:[^;&|]*\s)?" + SECRET_FILE_ARG + r"\s+[^\s;&|]",
     "kopia pliku z sekretami"),
    (r"\b(grep|egrep|fgrep|rg|ag|awk|gawk|sed|tac|nl|sort|cut|diff|jq)\s+[^;&|]*(^|[\s/\"'=])" + SECRET_FILE_ARG,
     "odczyt pliku z sekretami"),
    (r"\b(python3?|py|node|ruby|perl|php|deno|bun)\b[^;&|]*(^|[\s/\"'=(])" + SECRET_FILE_ARG,
     "odczyt pliku z sekretami przez interpreter"),
    (r"169\.254\.169\.254|metadata\.google\.internal|100\.100\.100\.200", "dostęp do metadanych chmury (poświadczenia maszyny)"),
    (r"\bhistory\s+-c\b|\bunset\s+HISTFILE\b|HISTFILE=/dev/null", "czyszczenie historii powłoki (zacieranie śladów)"),
    (r"\bchattr\s+(-R\s+)?\+[a-zA-Z]*i", "chattr +i (technika utrwalania)"),
    (r"\bmkfs(\.\w+)?\b|\bdd\s+[^;&|]*of=/dev/", "operacje na urządzeniach blokowych"),
    (r"\bchmod\s+(-R\s+)?0?777\b", "chmod 777"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "fork bomb"),
    (r"(^|[;&|(]\s*)(\$\(|`)\s*(echo|printf)\b", "nazwa polecenia składana podstawieniem (ukrywa prawdziwe polecenie)"),
    (r"\bgit\s+(commit|push|merge|rebase|am|cherry-pick)\b[^;&|]*\s--no-v(e(r(i(fy?)?)?)?)?\b|"
     r"\bgit\s+commit\b[^;&|]*\s-[a-zA-Z]*n[a-zA-Z]*\b|\b(HUSKY|LEFTHOOK)=0\b",
     "pominięcie hooków gita (--no-verify): hook to bramka, napraw przyczynę"),
    (r"core\.hooksPath|\bgit\s+config\b[^;&|]*\bhooksPath\b", "zmiana katalogu hooków gita (wyłącza skan sekretów)"),
    (r"\b(rm|mv|cp|tee|truncate|chmod|ln|install)\b[^;&|]*\.git/hooks\b|>\s*\S*\.git/hooks/", "zmiana hooków gita"),
    (r"\bgit\s+config\s+(--global|--system)\b(?!\s+(--get|--list|-l)\b)", "zmiana globalnej konfiguracji gita"),
    (r"\bgit\b[^;&|]*\s--(upload-pack|receive-pack|exec)\b", "opcja gita uruchamiająca dowolny program"),
    (r"\bterraform\s+(destroy|apply\b.*-auto-approve)", "terraform destroy / apply -auto-approve"),
]
# Ryzykowne: decyduje `safety.guards.bash` (allow, ask, deny).
RISKY = [
    (r"(?:^|[;&|(`]|\$\(|\bxargs\s|\s-c\s)\s*(?:sudo|doas)\b", "sudo"),
    (r"\bgit\s+push\b", "git push (wysyła commity do zdalnego repo)"),
    (r"\bgit\s+reset\s+--hard\b", "git reset --hard (odrzuca niezatwierdzone zmiany)"),
    (r"\bgit\s+clean\s+(?:-[a-zA-Z]+\s+)*(?:-[a-zA-Z]*f|--force\b)", "git clean -f (usuwa nieśledzone pliki)"),
    (r"\bgit\s+(branch\s+(?-i:-D)|branch\s+.*--delete\s+.*--force|push\s+\S+\s+--delete|push\s+\S+\s+:)",
     "usunięcie gałęzi"),
    (r"\bterraform\s+(apply|import|state\s+(rm|mv))\b", "zmiana stanu infrastruktury"),
    (r"\b(kubectl\s+(delete|apply|scale|rollout|patch|edit)|helm\s+(install|upgrade|uninstall|rollback))\b",
     "zmiana w klastrze Kubernetes"),
    (r"\b(npm|pnpm|yarn)\s+publish\b|\bdocker\s+push\b|\btwine\s+upload\b|\buv\s+publish\b|\bcargo\s+publish\b",
     "publikacja pakietu albo obrazu"),
    (r"\b(DROP\s+(DATABASE|TABLE|SCHEMA)|TRUNCATE\s+TABLE?)\b", "niszczący SQL"),
    (r"\b(curl|wget)\b.*(\s-d\s*@|--data(-binary)?\s*@|\s-T\s|--upload-file|-F\s+\S+=@|--post-file)", "wysłanie pliku na zewnątrz"),
    (r"\bcrontab\b(?!\s+-l\b)|\bsystemctl\s+(--user\s+)?(enable|link)\b|\blaunchctl\s+(load|bootstrap)\b|"
     r"\bschtasks\s+/create\b|(LaunchAgents|LaunchDaemons|/etc/cron\.|/etc/systemd/|\.config/systemd/)",
     "utrwalanie: cron, usługa systemd, LaunchAgent, zadanie Windows"),
    (r"\b(kubectl|helm|terraform|aws|gcloud|az)\b.*\b(prod|production|prd)\b", "polecenie dotyczące produkcji"),
]
_DANGEROUS = [(re.compile(p, re.I), r) for p, r in DANGEROUS]
_RISKY = [(re.compile(p, re.I), r) for p, r in RISKY]

GIT_GLOBAL_OPTS = re.compile(
    r"\bgit((?:\s+(?:-C\s+\S+|-c\s+\S+|--(?:git-dir|work-tree|namespace|exec-path|config-env)(?:=\S+|\s+\S+)|"
    r"--no-pager|--paginate|-p|-P|--bare|--no-replace-objects|--literal-pathspecs|--no-optional-locks))+)(?=\s)")
TERRAFORM_GLOBAL_OPTS = re.compile(r"\bterraform((?:\s+-(?:chdir=\S+|help|version))+)(?=\s)")


def normalize(cmd: str) -> str:
    """`git -C dir push -f` to ta sama operacja co `git push -f`: wzorce widzą podkomendę zaraz po `git`.
    Opcje `-c` z `core.hooksPath` zostają w oryginale, który też jest sprawdzany."""
    return TERRAFORM_GLOBAL_OPTS.sub("terraform", GIT_GLOBAL_OPTS.sub("git", cmd))


def dequote(cmd: str) -> str:
    """Bez cudzysłowów i ukośników: `r''m -rf /`, `\\rm`, `bash -c "rm -rf /"` czytane tak, jak wykona je powłoka."""
    return re.sub(r"[\"'\\]", "", cmd)


REDIRECT = re.compile(r"[();|]*(&?>>?\|?)")
NO_TARGET = re.compile(r"^(/dev/(null|std(out|err)|tty|fd/\d+)|&?\d*|\$null|NUL)$", re.I)
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")
PREFIX = {"sudo", "env", "nohup", "time", "command", "exec", "nice", "doas", "!"}
INLINE_WRITES = [
    re.compile(r"\bopen\(\s*[rfbu]?['\"]([^'\"]+)['\"]\s*,\s*['\"][rbt]*[wax+]"),
    re.compile(r"Path\(\s*[rf]?['\"]([^'\"]+)['\"]\s*\)\s*\.\s*write_(?:text|bytes)\b"),
    re.compile(r"\b(?:writeFileSync|appendFileSync|writeFile|appendFile)\(\s*['\"`]([^'\"`]+)['\"`]"),
    re.compile(r"\b(?:shutil\.(?:rmtree|move|copy\w*)|os\.(?:remove|unlink|rmdir|removedirs|rename|replace|makedirs|mkdir))"
               r"\(\s*[rfbu]?['\"]([^'\"]+)['\"]"),
    re.compile(r"(?:\bfs(?:\.promises)?\.(?:rm|unlink|rmdir|rename|mkdir|cp)|\.(?:rmSync|unlinkSync|rmdirSync|renameSync|"
               r"mkdirSync|copyFileSync|cpSync))\(\s*['\"`]([^'\"`]+)['\"`]"),
    re.compile(r"\b(?:Set-Content|Add-Content|Out-File)\b[^;|]*?\s-(?:Path|FilePath|LiteralPath)\s+['\"]?([^'\"\s;|]+)", re.I),
]


# Zapis w katalogu domowym z kodu: Path.home() / os.path.expanduser("~") razem z operacją zapisu albo usunięcia.
HOME_WRITE = re.compile(
    r"(?:Path\.home\(\)|expanduser\(\s*['\"]~['\"]?|os\.homedir\(\))[^;\n]*?"
    r"(?:(?:/|joinpath\(|join\([^,]*,)\s*['\"]([^'\"]*)['\"])?[^;\n]*?"
    r"\b(?:write_text|write_bytes|unlink|rmtree|mkdir|touch|rename|replace|writeFileSync|appendFileSync|rmSync|open)\b")


def _strip_heredocs(cmd: str) -> str:
    out, end = [], None
    for line in cmd.split("\n"):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        out.append(line)
        m = HEREDOC.search(line)
        if m:
            end = m.group(2)
    return "\n".join(out)


def _tokens(cmd: str) -> list[str]:
    text = _strip_heredocs(cmd.replace("\\\n", " ")).replace("\n", " ; ")
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split, lex.commenters = True, ""
    try:
        return list(lex)
    except ValueError:
        return text.split()


def write_targets(cmd: str) -> list[str]:
    """Ścieżki, które polecenie może zapisać (bez wykonywania): przekierowania, tee, sed/perl -i, cp/mv/install,
    zapis w kodzie podanym w poleceniu. `\\` bywa ucieczką (bash) albo separatorem ścieżki (Windows,
    `C:\\Users\\x`): sprawdzamy obie interpretacje, więc guard może tylko więcej zatrzymać, nie mniej."""
    found = _write_targets(cmd)
    if "\\" in cmd:
        found += _write_targets(re.sub(r"\\(?=[^\s])", "/", cmd))
    return list(dict.fromkeys(found))


SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
PWSH = {"pwsh", "powershell"}


def inner_script(name: str, args: list[str]) -> str | None:
    """Polecenie dla innej powłoki: `bash -c "…"`, `eval …`, `pwsh -Command …`, `cmd /c …`."""
    if name == "eval":
        return " ".join(args)
    if name in SHELLS:
        for i, a in enumerate(args[:-1]):
            if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", a):
                return args[i + 1]
    if name in PWSH:
        for i, a in enumerate(args[:-1]):
            if a.lower() in ("-c", "-command", "-encodedcommand") or a.lower().startswith("-com"):
                return " ".join(args[i + 1:])
    if name == "cmd":
        for i, a in enumerate(args):
            if a.lower() in ("/c", "/k"):
                return " ".join(args[i + 1:])
    return None


def _write_targets(cmd: str, depth: int = 0) -> list[str]:
    found = [m for r in INLINE_WRITES for m in r.findall(cmd)]
    found += ["~/" + m.lstrip("/") if m else "~" for m in HOME_WRITE.findall(cmd)]
    segments, cur, redirect_next = [], [], False
    for t in _tokens(cmd):
        if redirect_next:
            redirect_next = False
            if not NO_TARGET.match(t):
                cur.append("\x01" + t)         # cel przekierowania należy do bieżącej części polecenia
            continue
        if REDIRECT.fullmatch(t):
            redirect_next = True
            continue
        if t in ("<", "<<", "<<<", "<<-", ">&", "<&") or re.fullmatch(r"\d*[<>]&?\d*-?", t):
            redirect_next = t.startswith(">")
            if not redirect_next:
                cur.append("\0")
            continue
        if t and all(c in ";&|()" for c in t):
            segments.append(cur)
            cur = []
            continue
        if cur and cur[-1] == "\0":
            cur.pop()
            continue
        cur.append(t)
    segments.append(cur)
    base = None                          # katalog po `cd`/`pushd` we wcześniejszej części polecenia
    for seg in segments:
        redirects = [a[1:] for a in seg if a.startswith("\x01")]
        seg = [a for a in seg if not a.startswith("\x01")]
        while seg and (seg[0] in PREFIX or re.fullmatch(r"[A-Za-z_]\w*=.*", seg[0])):
            seg = seg[1:]
        if not seg and not redirects:
            continue
        if not seg:
            seg = [":"]
        name, args = os.path.basename(seg[0]).lower().removesuffix(".exe"), seg[1:]
        if name in ("cd", "pushd", "chdir", "set-location", "sl"):
            dest = next((a for a in args if not a.startswith("-") or a == "-"), "~")
            if dest == "-" or "$(" in dest or "`" in dest:
                base = None
            elif re.match(r"^(~|\$\{?HOME\}?|\$env:|%)", dest, re.I) or _is_abs(dest):
                base = dest
            else:
                base = os.path.join(base, dest) if base else dest
            continue
        before = len(found)
        found += redirects
        script = inner_script(name, args) if depth < 3 else None
        if script:
            found += _write_targets(script, depth + 1)       # zapisy w poleceniu dla innej powłoki
        _segment_targets(name, args, found)
        if base:
            found[before:] = [t if re.match(r"^(~|\$\{?HOME\}?|\$env:|%)", t, re.I) or _is_abs(t)
                              else os.path.join(base, t) for t in found[before:]]
    return [f.rstrip("\\") for f in found if f]


def _is_abs(p: str) -> bool:
    return p.startswith(("/", "\\")) or bool(re.match(r"^[A-Za-z]:[\\/]", p))


CMD_SWITCH = re.compile(r"^/[A-Za-z?]$")      # przełączniki cmd.exe (del /s /q), nie ścieżki


def _segment_targets(name: str, args: list[str], found: list[str]) -> None:
    if name in ("remove-item", "ri", "del", "erase", "rd", "new-item", "ni", "clear-content", "clc"):
        found += [a for a in args if not a.startswith("-") and not CMD_SWITCH.match(a)]
    elif name in ("copy-item", "cpi", "copy", "move-item", "mi", "move", "robocopy", "xcopy"):
        plain = [a for a in args if not a.startswith("-") and not CMD_SWITCH.match(a)]
        dest = next((args[i + 1] for i, a in enumerate(args[:-1]) if a.lower() == "-destination"), None)
        if dest:
            found.append(dest)
        elif len(plain) >= 2:
            found.append(plain[1] if name == "robocopy" else plain[-1])
    elif name in ("curl", "wget"):
        for i, a in enumerate(args):
            if a in ("-o", "--output", "-O", "--output-document") and i + 1 < len(args) \
                    and not (name == "curl" and a == "-O"):
                found.append(args[i + 1])
            elif a.startswith(("--output=", "--output-document=")):
                found.append(a.split("=", 1)[1])
            elif a in ("-P", "--directory-prefix") and name == "wget" and i + 1 < len(args):
                found.append(args[i + 1])
    elif name in ("tar", "bsdtar"):
        for i, a in enumerate(args):
            if a in ("-C", "--directory") and i + 1 < len(args):
                found.append(args[i + 1])
            elif a.startswith("--directory="):
                found.append(a.split("=", 1)[1])
    elif name == "unzip":
        found += [args[i + 1] for i, a in enumerate(args[:-1]) if a == "-d"]
    elif name == "rsync":
        plain = [a for a in args if not a.startswith("-")]
        if len(plain) >= 2 and ":" not in plain[-1]:
            found.append(plain[-1])
    elif name == "find" and any(a in ("-delete", "-exec", "-execdir") for a in args):
        found += [a for a in args[:next((i for i, a in enumerate(args) if a.startswith(("-", "(", "!"))),
                                        len(args))]]
    elif name == "tee":
        found += [a for a in args if not a.startswith("-")]
    elif name in PATH_WRITERS:
        # usuwanie, tworzenie i zmiana uprawnień: każdy argument niebędący opcją to ścieżka, którą polecenie zmienia
        # (dla chmod, chown, chgrp pierwszy argument to tryb albo właściciel)
        plain, opts_done = [], False
        for a in args:
            if opts_done or a == "-" or not a.startswith("-"):
                plain.append(a)
            elif a == "--":
                opts_done = True
        if name in ("chmod", "chown", "chgrp") and plain:
            plain = plain[1:]
        found += plain
    elif name == "ln":
        plain = [a for a in args if not a.startswith("-")]
        if len(plain) >= 2:
            found.append(plain[-1])
    elif name == "dd":
        found += [a[3:] for a in args if a.startswith("of=")]
    elif name in ("sed", "gsed", "perl"):
        if not any(a.startswith("--in-place") or re.match(r"-[a-zA-Z]*i", a) for a in args):
            return
        script, skip, files = False, False, []
        for a in args:
            if skip:
                skip = False
            elif a in ("-e", "-f", "--expression", "--file") or (name == "perl" and a in ("-E", "-M")):
                script = skip = True
            elif a.startswith("-") and len(a) > 1:
                script = script or (name == "perl" and "e" in a.lstrip("-").split(".")[0])
            elif not script:
                script = True
            else:
                files.append(a)
        found += files
    elif name in ("cp", "mv", "install"):
        plain, skip, target_dir = [], False, None
        for i, a in enumerate(args):
            if skip:
                skip = False
            elif a in ("-t", "--target-directory"):
                target_dir = args[i + 1] if i + 1 < len(args) else None
                skip = True
            elif a.startswith("--target-directory="):
                target_dir = a.split("=", 1)[1]
            elif a in ("-S", "--suffix", "-m", "-o", "-g", "--mode", "--owner", "--group"):
                skip = True
            elif not a.startswith("-") or a == "-":
                plain.append(a)
        if target_dir:
            found += [os.path.join(target_dir, os.path.basename(a.rstrip("/"))) for a in plain]
        elif len(plain) >= 2:
            dest = plain[-1]
            if dest.endswith("/") or len(plain) > 2:
                found += [os.path.join(dest, os.path.basename(a.rstrip("/"))) for a in plain[:-1]]
            else:
                found.append(dest)


GIT_COMMIT = re.compile(r"\bgit\b(?:\s+-[cC]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+commit\b")
# Polecenia, których argumenty to zmieniane ścieżki (bez cp, mv, install: tam liczy się cel).
PATH_WRITERS = ("rm", "rmdir", "unlink", "shred", "touch", "mkdir", "truncate", "chmod", "chown", "chgrp")


# ---------------------------------------------------------------- ścieżki

# Pliki z sekretami: po nazwie pliku (cała nazwa, nie fragment: `credentials.ts` to kod) albo w katalogach
# poświadczeń w domu (`~/.ssh/`, `~/.aws/`).
SECRET_NAMES = re.compile(
    r"\.env(\.[\w.-]+)?|id_(rsa|dsa|ecdsa|ed25519)|credentials(\.json)?|\.npmrc|\.pypirc|\.netrc|\.git-credentials|"
    r"secrets\.(json|env)|.+\.(pem|key|p12|pfx|jks|keystore|tfstate|tfstate\.backup)", re.I)
SECRET_DIRS = re.compile(r"(^|/)(\.ssh|\.aws|\.azure|\.config/gcloud)/|(^|/)(\.kube/config|\.docker/config\.json|"
                         r"\.config/gh/hosts\.yml)$", re.I)
SAFE_ENV = re.compile(r"\.env\.(example|sample|template|dist)$", re.I)


def secret_path(raw: str) -> bool:
    norm = raw.replace("\\", "/").rstrip("/")
    name = norm.rsplit("/", 1)[-1]
    return not SAFE_ENV.search(name) and bool(SECRET_NAMES.fullmatch(name) or SECRET_DIRS.search(norm))
# Konfiguracja zabezpieczeń i harnessu w repo: zmiana tylko za zgodą człowieka.
GUARDRAILS = re.compile(
    r"^(\.git/|\.ck-adlc/|adlc\.config\.json$|adlc\.lock\.json$|\.claude/settings(\.local)?\.json$|\.claude/hooks/|"
    r"\.codex/(hooks\.json|config\.toml|rules/)|\.gemini/settings\.json$|\.github/hooks/|\.github/copilot/settings\.json$|"
    r"\.husky/|lefthook(-local)?\.ya?ml$|\.pre-commit-config\.yaml$|\.github/CODEOWNERS$|CODEOWNERS$)", re.I)
# Pliki ustawień narzędzi w katalogu domowym (hooki, uprawnienia).
HOME_GUARDRAILS = (".claude/settings.json", ".claude/settings.local.json", ".codex/config.toml", ".codex/hooks.json",
                   ".gemini/settings.json", ".copilot/config.json", ".gitconfig", ".ck-adlc/")
# Katalogi narzędzi w domu (pamięć, notatki agenta): zapis poza repo dozwolony, poza plikami ustawień.
TOOL_HOMES = (".claude", ".codex", ".gemini", ".copilot")


@dataclass
class Context:
    root: Path | None
    cwd: Path
    bash_level: str = ASK
    paths_level: str = "deny-outside-repo"
    allow: list[str] = field(default_factory=list)
    extends_file: str | None = None


HOME_VAR = re.compile(r"^(?:\$\{?HOME\}?|\$env:(?:HOME|USERPROFILE)|%USERPROFILE%|%HOMEPATH%)(?=/|\\|$)", re.I)


def _abs(p: str, ctx: Context) -> Path:
    p = HOME_VAR.sub(lambda _m: str(Path.home()).replace("\\", "/"), p.strip())
    p = os.path.expanduser(p)
    if os.name != "nt" and re.match(r"^[A-Za-z]:[\\/]", p):
        return Path("/") / f"{p[0].upper()}:" / p[3:].replace("\\", "/")    # ścieżka Windows: na pewno nie w repo
    path = Path(p)
    return path if path.is_absolute() else ctx.cwd / path


def _norm(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except OSError:
        return Path(os.path.abspath(path))


def _within(child: Path, parent: Path) -> str | None:
    try:
        return child.relative_to(parent).as_posix()
    except ValueError:
        return None


def check_path(raw: str, ctx: Context, write: bool) -> tuple[str, str] | None:
    """Decyzja dla jednej ścieżki: odczyt chroni tylko pliki z sekretami; zapis także konfigurację zabezpieczeń
    i (przy `deny-outside-repo`) wszystko poza repo, katalogiem tymczasowym i katalogami narzędzi."""
    if secret_path(raw):
        return DENY, f"dostęp do pliku z sekretami ({raw}); używaj zmiennych środowiskowych i plików *.example"
    if not write:
        return None
    path = _norm(_abs(raw, ctx))
    rel = _within(path, _norm(ctx.root)) if ctx.root else None
    if rel is not None:
        if rel == "" or rel == ".":
            return None
        if GUARDRAILS.search(rel) or (ctx.extends_file and rel.lower() == ctx.extends_file.lower()):
            return ASK, f"zmiana konfiguracji zabezpieczeń albo harnessu ({rel}) wymaga zgody człowieka"
        return None
    home = _norm(Path.home())
    hrel = _within(path, home)
    low = hrel.lower() if hrel is not None else None    # macOS i Windows: wielkość liter nie odróżnia plików
    if low is not None and any((low.startswith(g) or low == g.rstrip("/")) if g.endswith("/") else low == g
                               for g in HOME_GUARDRAILS):
        return ASK, f"zmiana ustawień narzędzia albo gita w katalogu domowym (~/{hrel}) wymaga zgody człowieka"
    if ctx.paths_level == "allow":
        return None
    if _within(path, _norm(Path(tempfile.gettempdir()))) is not None:
        return None
    if hrel is not None and hrel.split("/")[0] in TOOL_HOMES:
        return None
    where = "poza repozytorium" if ctx.root else "bez repozytorium"
    return DENY, f"zapis {where} ({raw}); safety.guards.paths = deny-outside-repo"


def check_content(raw: str, text: str, ctx: Context) -> tuple[str, str] | None:
    path = _norm(_abs(raw, ctx))
    rel = (_within(path, _norm(ctx.root)) if ctx.root else None) or raw.replace("\\", "/")
    found = secrets.scan_text(rel, text, ctx.allow)
    if found:
        return DENY, ("zapisywana treść zawiera sekret: " + "; ".join(f.text() for f in found[:3])
                      + ". Czytaj wartość ze zmiennej środowiskowej; fałszywe trafienie: odcisk do safety.secretAllow")
    return None


# Sam odczyt katalogu hooków (`git config --get core.hooksPath`, `git config core.hooksPath` bez wartości)
# niczego nie zmienia, więc nie podpada pod regułę o hooksPath. Zapis, `--unset` i `-c` dalej tak.
GIT_CONFIG_READ = re.compile(
    r"\bgit\s+config\s+(?:(?:--(?:local|global|system|worktree|show-origin|show-scope|null|includes|no-includes)"
    r"|-z)\s+)*(?:--get(?:-all|-regexp)?\s+|get\s+(?:--all\s+|--regexp\s+)*)?[\w.-]*hooksPath\s*(?=$|[;&|)])",
    re.I)


# Komendy `ck`, które zmieniają harness albo jego ustawienia: to ta sama zmiana co zapis `adlc.config.json`
# czy `.ck-adlc/`, więc zawsze pytanie człowieka (bez człowieka odmowa), niezależnie od safety.guards.bash.
# Odczyty (`info`, `init`, `module list|available|check`, `config` bez set) i `--dry-run` przechodzą.
CK_CHANGE = re.compile(
    r"(?:^|[;&|(]|\$\()\s*(?:(?:sudo|env|exec|command|nohup|time|uv\s+run|uvx)\s+)*"
    r"(?:(?:python3?|py)(?:\.exe)?\s+-m\s+|\S*[/\\])?ck(?:\.exe)?\s+(?:--?[\w-]+\s+)*"
    r"(install|update|uninstall|module\s+(?:add|remove|update)|config\s+(?:set|unset))\b([^;&|]*)", re.I)


def ck_change(variants) -> str | None:
    for v in variants:
        for m in CK_CHANGE.finditer(v):
            if "--dry-run" not in m.group(2):
                return " ".join(m.group(1).split())
    return None


# Wczytanie pliku .env do zmiennych uruchamianego programu (node --env-file, dotenv run) nie pokazuje jego treści.
ENV_FILE_FLAG = re.compile(r"--env-file(?:=|\s+)\S+|\bdotenv\s+(?:-f|--file)(?:=|\s+)\S+")
ENV_FROM_TEMPLATE = re.compile(r"(cp|copy|Copy-Item)\s+(-\w+\s+)*[\w./-]*\.env\.(example|sample|template|dist)\s+"
                               r"(?!/|~|\.\.)[\w./-]*\.env(\.[\w-]+)?", re.I)
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
SHELL_IN_SHELL = re.compile(r"\b(sh|bash|zsh|eval|pwsh|powershell|cmd)\b", re.I)


def check_bash(cmd: str, ctx: Context) -> tuple[str, str] | None:
    n = normalize(cmd)
    variants = tuple(ENV_FILE_FLAG.sub("--env-file=ENVFILE", GIT_CONFIG_READ.sub("git config-read", v))
                     for v in (cmd, n, normalize(dequote(cmd))))
    # Ryzykowne wzorce nie patrzą w treść napisów (komunikat commita, tytuł PR), chyba że napis to polecenie
    # dla innej powłoki (bash -c "…", eval).
    risky_variants = tuple(QUOTED.sub("''", v) for v in variants[:2])
    if SHELL_IN_SHELL.search(cmd):
        risky_variants += variants[2:]
    for rx, reason in _DANGEROUS:
        if any(rx.search(v) for v in variants):
            return DENY, f"{reason}. Jeśli to konieczne, niech człowiek uruchomi to sam"
    if ENV_FROM_TEMPLATE.fullmatch(cmd.strip()):
        return None                      # cp .env.example .env: plik z wzoru, bez żadnego sekretu
    worst = None
    for target in write_targets(n):
        d = check_path(target, ctx, write=True)
        if d and (worst is None or _RANK[d[0]] > _RANK[worst[0]]):
            worst = d
    if worst and worst[0] == DENY:
        return worst
    if ctx.root and GIT_COMMIT.search(n):
        # Skan sekretów przed commitem także tutaj: Gemini CLI wyłącza hooki gita (core.hooksPath=""),
        # więc pre-commit nie zadziała dla commitów robionych przez agenta. Skanujemy to, co wejdzie do commita:
        # indeks; z -a także zmiany w plikach śledzonych; z `git add` w tym samym poleceniu także nowe pliki.
        scope = "all" if re.search(r"\bgit\s+add\b", n) else \
            "tracked" if re.search(r"\bcommit\b[^;&|]*\s(-[a-zA-Z]*a[a-zA-Z]*|--all)\b", n) else "index"
        try:
            found = secrets.scan_commit_candidates(ctx.root, ctx.allow, scope)
        except (OSError, RuntimeError):
            found = []
        if found:
            return DENY, ("commit zawierałby sekret: " + "; ".join(f.text() for f in found[:3]) + ". "
                          + " ".join(secrets.advice(found)))
    change = ck_change(variants)
    if change:
        return ASK, (f"`ck {change}` zmienia harness albo jego ustawienia: wymaga zgody człowieka "
                     "(podgląd bez zmian: --dry-run)")
    hits = [reason for rx, reason in _RISKY if any(rx.search(v) for v in risky_variants)]
    if hits and ctx.bash_level != ALLOW:
        reason = "; ".join(dict.fromkeys(hits))
        if ctx.bash_level == DENY:
            return DENY, f"{reason}: safety.guards.bash = deny; niech człowiek uruchomi to sam"
        return ASK, f"wymaga Twojej zgody: {reason}"
    return worst


# ---------------------------------------------------------------- wejście narzędzi

BASH_TOOLS = {"bash", "run_shell_command", "powershell", "shell", "local_shell", "exec_command"}
WRITE_TOOLS = {"write", "edit", "multiedit", "notebookedit", "write_file", "replace", "create", "edit_file",
               "str_replace_editor", "str_replace_based_edit_tool", "apply_patch"}
READ_TOOLS = {"read", "view", "read_file", "read_many_files", "grep", "glob", "search_file_content", "notebookread"}
PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$")


@dataclass
class Event:
    host: str
    tool: str
    kind: str                   # bash, write, read, other
    command: str = ""
    paths: list[str] = field(default_factory=list)
    contents: list[tuple[str, str]] = field(default_factory=list)
    cwd: str | None = None


def parse_patch(text: str) -> tuple[list[str], list[tuple[str, str]]]:
    paths, added, cur = [], {}, None
    for line in text.splitlines():
        m = PATCH_FILE.match(line)
        if m:
            cur = m.group(1) or m.group(2)
            paths.append(cur)
            added.setdefault(cur, [])
        elif cur and line.startswith("+") and not line.startswith("+++"):
            added[cur].append(line[1:])
    return paths, [(p, "\n".join(lines)) for p, lines in added.items() if lines]


def parse_event(data: dict, host: str | None = None) -> Event:
    if not isinstance(data, dict):
        raise ValueError("wejście hooka: oczekiwany obiekt JSON")
    if "toolName" in data:
        host = host or "copilot"
        tool, ti = data.get("toolName"), data.get("toolArgs")
    else:
        if not host:
            host = "gemini" if data.get("hook_event_name") == "BeforeTool" else "claude"
        tool, ti = data.get("tool_name"), data.get("tool_input")
    if isinstance(ti, str):
        try:
            ti = json.loads(ti)
        except ValueError:
            ti = {"command": ti}
    ti = ti if isinstance(ti, dict) else {}
    tool = str(tool or "")
    name = tool.lower()
    ev = Event(host, tool, "other", cwd=data.get("cwd") if isinstance(data.get("cwd"), str) else None)
    if name in BASH_TOOLS:
        ev.kind = "bash"
        ev.command = str(ti.get("command") or ti.get("cmd") or "")
        if isinstance(ti.get("command"), list):
            ev.command = " ".join(map(str, ti["command"]))
        return ev
    if name == "apply_patch":
        ev.kind = "write"
        text = next((ti[k] for k in ("command", "input", "patch") if isinstance(ti.get(k), str)), "")
        ev.paths, ev.contents = parse_patch(text)
        return ev
    for key in ("file_path", "notebook_path", "path", "absolute_path", "file"):
        if isinstance(ti.get(key), str) and ti[key]:
            ev.paths.append(ti[key])
    for key in ("paths", "file_paths"):
        if isinstance(ti.get(key), list):
            ev.paths += [p for p in ti[key] if isinstance(p, str)]
    if name in WRITE_TOOLS:
        ev.kind = "write"
        target = ev.paths[0] if ev.paths else ""
        for key in ("content", "new_string", "file_text", "new_str", "new_source", "text"):
            if isinstance(ti.get(key), str):
                ev.contents.append((target, ti[key]))
        for e in ti.get("edits") if isinstance(ti.get("edits"), list) else []:
            if isinstance(e, dict) and isinstance(e.get("new_string"), str):
                ev.contents.append((target, e["new_string"]))
    elif name in READ_TOOLS:
        ev.kind = "read"
        for key in ("glob", "pattern"):
            if isinstance(ti.get(key), str) and ti[key] and (name in ("glob",) or key == "glob"):
                ev.paths.append(ti[key])
    return ev


def context_for(ev: Event) -> Context:
    cwd = Path(ev.cwd) if ev.cwd else Path.cwd()
    env_root = next((os.environ[k] for k in ("CLAUDE_PROJECT_DIR", "GEMINI_PROJECT_DIR", "COPILOT_PROJECT_DIR")
                     if os.environ.get(k)), None)
    root = repo.git_root(Path(env_root) if env_root else cwd)
    ctx = Context(root, cwd)
    try:
        r = config.load(root)
        ctx.allow = list(r.value("safety.secretAllow") or [])
        org = r.org or {}
        ctx.extends_file = org.get("path")
        if any(i.kind == "org" for i in r.issues):
            # Polityki organizacji nie da się wczytać: nie wiemy, co wymusza, więc nie luzujemy niczego.
            ctx.bash_level = DENY
        else:
            ctx.bash_level = r.value("safety.guards.bash")
            ctx.paths_level = r.value("safety.guards.paths")
    except Exception:
        ctx.bash_level = DENY   # uszkodzone ustawienia: ryzykowne polecenia odrzucane, ścieżki deny-outside-repo
    return ctx


def decide(ev: Event, ctx: Context, which: str) -> tuple[str, str]:
    """`which`: bash albo paths (który hook wołano). Zwraca (decyzja, powód)."""
    found: list[tuple[str, str]] = []
    if ev.kind == "bash" and which in ("bash", "any"):
        d = check_bash(ev.command, ctx)
        if d:
            found.append(d)
    if ev.kind in ("write", "read") and which in ("paths", "any"):
        for p in ev.paths:
            d = check_path(p, ctx, write=ev.kind == "write")
            if d:
                found.append(d)
        for p, text in ev.contents:
            d = check_content(p, text, ctx)
            if d:
                found.append(d)
    if not found:
        return ALLOW, ""
    return max(found, key=lambda d: _RANK[d[0]])


def headless(flag: bool) -> bool:
    ci = os.environ.get("CI", "").strip().lower()
    return flag or os.environ.get("CK_GUARD_HEADLESS") == "1" or ci not in ("", "0", "false", "no")


def respond(host: str, decision: str, reason: str, no_human: bool) -> tuple[int, str, str]:
    """(kod, stdout, stderr) w formacie narzędzia."""
    if decision == ASK and no_human:
        decision, reason = DENY, f"{reason} (brak człowieka do zatwierdzenia, więc odmowa)"
    msg = f"ck guard: {reason}"
    if decision == DENY:
        return 2, "", msg + "\n"
    if decision == ASK:
        if host == "gemini":
            out = {"decision": "ask", "systemMessage": msg}
        elif host == "copilot":
            out = {"permissionDecision": "ask", "permissionDecisionReason": msg}
        else:
            out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                          "permissionDecisionReason": msg}}
        return 0, json.dumps(out, ensure_ascii=False) + "\n", ""
    return 0, "", ""


def run_hook(which: str, raw: str, host: str | None, no_human: bool) -> tuple[int, str, str]:
    """Cały przebieg hooka; każdy błąd to odmowa (kod 2)."""
    try:
        data = json.loads(raw) if raw.strip() else None
        if data is None:
            return 2, "", "ck guard: puste wejście hooka; odmowa\n"
        ev = parse_event(data, host)
        ctx = context_for(ev)
        decision, reason = decide(ev, ctx, which)
        return respond(ev.host, decision, reason, headless(no_human))
    except Exception as e:      # noqa: BLE001 - guard zamyka się przy błędzie
        return 2, "", f"ck guard: błąd guarda ({type(e).__name__}: {e}); odmowa dla bezpieczeństwa\n"


def main_hook(which: str, host: str | None, no_human: bool) -> int:
    if sys.stdin is None or sys.stdin.isatty():
        sys.stderr.write("ck guard: brak wejścia hooka na stdin (komendę wołają hooki narzędzi); odmowa\n")
        return 2
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    code, out, err = run_hook(which, raw, host, no_human)
    if out:
        sys.stdout.write(out)
        sys.stdout.flush()
    if err:
        sys.stderr.write(err)
        sys.stderr.flush()
    return code
