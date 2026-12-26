"""module-paths: the feature path (action plan 4.1–4.3, ADR-0015, ADR-0018, ADR-0021).

Intent (Problem / Outcome / Affected / Constraints / Open questions) → one specification file (SPEC) with
requirements, Unchanged rules with references to code or domain documents, and a plan → spec review by a fresh
agent → one spec+plan gate approved by the human (a message `approve <hash>` in the conversation, or `approve` in their
terminal) → a new session with the handoff file → implementation.

The approval applies to the content: a hash of the sections from Intent to Plan. Changing the spec after approval
invalidates it. In the conversation the `pre-tool` hook reads the session record: when the latest message of the human is
exactly the approval of the current spec, the hook saves a permission for one `approve`. `resume` restores a task from its
committed spec file on another machine; nothing in that file counts as an approval.

After the approval `test` saves for every requirement a test that failed before its code, and `finish` runs these tests.
The records are in the spec file after the approval, their fingerprints in the local state: an edited record does not run.

This file is a library of the `paths.py` script; it has no entry point of its own.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shlex
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P  # noqa: E402
import proof as R  # noqa: E402

SPEC_SECTIONS = ("Intent", "Requirements", "Unchanged", "Plan")
INTENT = ("Problem", "Outcome", "Affected", "Consumers", "Constraints", "Terms", "Open questions")
REQUIRED = ("Problem", "Outcome", "Affected", "Requirements", "Unchanged", "Plan")
FORMAT = "2"
OLD_FORMAT = ("The spec is in the old format (no `Format: 2` in the header), so this is not checked: its consumers and "
              "terms, the section Contract, a test of every requirement, repeated headings.")
HEADING = re.compile(r"(#{2,3}) +(\S.*?)\s*")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
CONTRACT = ("Compatibility", "Retries", "Order", "Errors")
NUMBERED = re.compile(r"([0-9]{1,9})[.)]\s+\S")
STRAY = re.compile(r" {0,2}(?:[-*+\u2022]\s+\S|#{1,6}\s|\(?[A-Za-z]\)\s+\S|\(\d+\)\s+\S|(?:requirement|req)[ -]?\d+\b|"
                   r"[*_]*(?:[A-Za-z]{1,8}-?)?\d+(?:\.\d+)*[*_]*[.):][*_]*\s+\S).*", re.I)
FIELD = r"\s*(?:[-*]\s+)?(?:\*\*)?%s:(?:\*\*)?\s*(.*?)\s*"               # `Name: value`, also in a list or in bold
TEST_FORM = re.compile(r"(`[^`,]+`|[^`,\s]+)(?:\s*,\s*(passes before the change|tests inside the code))?", re.I)
TEST_FORMS = ("`<test file>`, `<test file>, passes before the change`, `<code file>, tests inside the code` or "
              "`manual, <how the human checks it>`")
FORMS = {"fails": "fails on the old version", "passes": "passes before the change",
         "inside": "tests inside the code, no run on the old version", "manual": "by hand"}
NO_FILE = re.compile(r"::|:\d|#\w|[*\\]")          # a name of a test, a line number or a pattern next to the path
STATUS_LINE = re.compile(r"^[ \t>*+-]*[*_`]*Status[*_`]*[ \t]*:(.*)$", re.M | re.I)
# statuses that do not say that the work is finished: from before a proof, or written by a human who stops the task
BEFORE_PROOF = ("spec", "reviewed", "conflict", "approved", "open", "reproduced", "escalated", "draft", "paused", "blocked", "abandoned",
                "cancelled", "canceled", "rejected")
CONTRACT_NOTE = "Contract note:"
CHECKED = "Checked by hand"                # section with the confirmation of the human
OLD_TESTS = "Old tests"                    # section with the result of the old tests on the new code (ADR-0023)
CHANGED = "Changed tests"                  # section of the spec: old tests that the change may alter
CHANGED_LINE = re.compile(r"[-*+]\s+(`[^`]+`|[^`,:]+?)(?:\s*,\s*(deleted|new|moved to\s+(`[^`]+`|[^`,:]+?)))?\s*(?::(?!:|\d+:)\s*(.*))?", re.I)
CHANGED_FORMS = ("`- <old test>: <reason>`, `- <old test>, deleted: <reason>`, `- <old test>, moved to <new file>: <reason>` or "
                 "`- <new file>, new: <reason>`")
OLD_NOT_RUN = "The old tests did not run on the new code, so a change of an old test was not checked."
# What the text of a task covers besides the title: the confirmation of the human ends when it changes
TASK_TEXT = {"bug": re.compile(r"^## Current\n(.*?)(?=^## Repro\n|\Z)", re.S | re.M),
             "quick": re.compile(r"^## DoD\n(.*?)(?=^## (?:Old tests|Tests)\n|\Z)", re.S | re.M)}
HOW_RECORD = (f"A test: `python {P.SELF} test --requirement N --cmd \"<command>\" --expect \"<message fragment>\"` (without "
              "--expect for a test that passes before the change or tests inside the code). It runs on the old version, so "
              f"the code may already exist. A break: `python {P.SELF} break --requirement N --patch <file with a diff> --expect "
              "\"<message fragment>\"`.")
PLACEHOLDER = "(fill in"
REF = re.compile(r"`([^`\s]+?)(?::\d+(?:-\d+)?|#[\w.-]+)?`")
ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+\S", re.M)
OPEN_Q = re.compile(r"^\s*[-*]\s+\[ \]\s+(.+)$", re.M)
FILLED = re.compile(r"[$%]|(?=.*[*?\[{]).*(?:/|\.py)")     # a word the shell fills in: variable, substitution, path pattern
HUMAN_CALL = re.compile(r"paths\.py['\"]?\s+(approve|checked)\b")       # commands that belong to the human
HEREDOC = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*\n)(?:.*?\n)??[ \t]*\3[ \t]*(?=\n|$)", re.S)
REDIRECTION = re.compile(r"\d?&?[<>]{1,3}&?\s*[^\s;&|]+")
SEPARATOR = re.compile(r"(\|\||&&|[;|&\n])")
LAUNCHER = re.compile(r"[;|&\n]+|\w+=.*|then|do|else|if|while|!|\{|\(|env|sudo|exec|command|nohup|time|timeout|xargs|run|uv|"
                      r"(?:ba|da|z)?sh|eval|\.|source", re.I)     # after such a word comes a command
BACKGROUND = ("<task-notification", "<agent-message")          # queued by the tool, not by the human
SHELL_SYNTAX = re.compile(r"[;&|<>$`(){}*?#!%^\r\n]")
PYTHON = re.compile(r"(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?", re.I)
REMINDER = re.compile(r"\s*<system-reminder>(?:(?!</?system-reminder).)*</system-reminder>\s*", re.S)
PERMISSION_SEC = 120
IN_CHAT = "by the human in the conversation"
COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
REVIEW = re.compile(r"^## Spec review\n\n(\S+), verdict \*\*(ok|conflict)\*\*, hash `([0-9a-f]{16})`\n\n(.*?)"
                    r"(?=^## Approval$|\Z)", re.S | re.M)
REVIEW_BODY = re.compile(r"(\S+), verdict \*\*(ok|conflict)\*\*, hash `([0-9a-f]{16})`\n\n(.*)", re.S)
NO_COMMENTS = "(no comments)"
DOMAIN_DEFAULT = ["DOMAIN.md", "DOMENA.md", "CONTEXT.md", "GLOSSARY.md", "docs/domena*.md", "docs/domain*.md",
                  "docs/domena/**/*.md", "docs/domain/**/*.md", "docs/glossary*.md", "docs/slownik*.md",
                  "docs/business-rules*.md", "docs/reguly*.md"]
EFFORT_DEFAULT = {"quick": "low", "bug": "medium", "feature.spec": "high", "feature.impl": "medium",
                  "review": "medium"}
HOSTS = ("claude", "codex", "gemini", "copilot")


# ---------------------------------------------------------------- specification file


def template(title: str, problem: str, outcome: str, affected: str, consumers: str, constraints: str, terms: str,
             questions: str, base: str) -> str:
    qs = "\n".join(f"- [ ] {q.strip()}" for q in questions.split(";") if q.strip()) or "none"
    return (f"# Feature: {title}\n\nPath: feature\nStatus: spec\nFormat: {FORMAT}\nBase: {base}\nStart: {P.now()}\n\n"
            f"## Intent\n\n### Problem\n\n{problem.strip()}\n\n### Outcome\n\n{outcome.strip()}\n\n"
            f"### Affected\n\n{affected.strip() or '(fill in: modules, files, users)'}\n\n"
            "### Consumers\n\n"
            f"{consumers.strip() or '(fill in: who uses what changes: services, clients, jobs, people; or none)'}\n\n"
            f"### Constraints\n\n{constraints.strip() or 'none'}\n\n"
            "### Terms\n\n"
            f"{terms.strip() or '(fill in: words that could be understood in two ways, with the meaning here; or none)'}\n\n"
            f"### Open questions\n\n{qs}\n\n"
            "## Requirements\n\n(fill in: requirements numbered at the start of the line; each with an acceptance criterion "
            f"and one line `Test:` with {TEST_FORMS})\n\n"
            "## Unchanged\n\n(fill in: behaviors that must stay; each with a reference to code or a domain "
            "document in backticks, e.g. `src/prices.py:40` or `docs/domain.md#discounts`)\n\n"
            "## Plan\n\n(fill in: steps, files, tests; a small change per step)\n\n"
            "## Spec review\n\n(written by `paths.py spec-review` after a review by a fresh agent)\n\n"
            "## Approval\n\n(given by the human: the message `approve <hash>` in the conversation, or `paths.py approve` in "
            "their terminal)\n")


def header(text: str) -> dict[str, str]:
    """Header of a task file: `Path`, `Status`, `Format`, `Base`, `Start` and the title with its kind."""
    head = re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
    out = {m.group(1): m.group(2).strip() for m in re.finditer(r"^(Path|Status|Format|Base|Start):[ \t]*(.*)$", head, re.M)}
    title = re.match(r"# (Feature|Bug|Quick change): (.+)", head)
    if title:
        out["kind"], out["title"] = title.group(1), title.group(2).strip()
    return out


def head_of(text: str) -> tuple[str, str]:
    """(header, the rest from the first section)."""
    m = re.search(r"^## ", text, flags=re.M)
    return (text[:m.start()], text[m.start():]) if m else (text, "")


def claimed(text: str, status) -> str:
    """A status in the header that is neither the one in the state nor one from before a proof, in any spelling."""
    for m in STATUS_LINE.finditer(head_of(text)[0]):
        value = m.group(1).strip()
        if value.strip("*_`. \t").lower() not in (str(status).lower(), *BEFORE_PROOF):
            return value
    return ""


def old_format(text: str) -> bool:
    return "Format" not in header(text)


def unknown_format(text: str) -> str:
    """Why this module cannot work with the spec, or an empty text."""
    value = header(text).get("Format", FORMAT)
    return "" if value == FORMAT else (f"the spec has `Format: {value}`, which this version of module-paths does not know. "
                                       "Update the module (`ck module update module-paths`)")


def lines(text: str) -> list[tuple[int, str, bool]]:
    """(position, line, is it in a code block)."""
    out, at, fence = [], 0, ""
    for ln in text.split("\n"):
        m, inside = FENCE.fullmatch(ln), bool(fence)
        if fence:
            if m and m.group(1).startswith(fence) and not m.group(2).strip():
                fence = ""
        elif m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence, inside = m.group(1), True
        out.append((at, ln, inside))
        at += len(ln) + 1
    return out


def headings(text: str) -> list[tuple[int, str, int, int]]:
    """(level, title, start of the line, start of the next line) of the `##` and `###` headings: whole lines outside code
    blocks. The only search of headings for `Format: 2`."""
    found = [(at, ln, HEADING.fullmatch(ln)) for at, ln, code in lines(text) if not code]
    return [(len(m.group(1)), m.group(2), at, min(at + len(ln) + 1, len(text))) for at, ln, m in found if m]


def section_at(text: str, title: str) -> tuple[int, int] | None:
    """Where the content of the first `## title` starts and ends."""
    found = [h for h in headings(text) if h[0] == 2]
    for i, h in enumerate(found):
        if h[1] == title:
            return h[3], found[i + 1][2] if i + 1 < len(found) else len(text)
    return None


def put(text: str, title: str, body: str) -> str:
    """The spec with this content of the section; a missing section is added at the end."""
    if old_format(text):
        return P.replace_section(text, title, body)
    text = text.rstrip("\n") + "\n"
    at = section_at(text, title)
    if not at:
        return text + "\n" + P.section(title, body)
    rest = text[at[1]:]
    return f"{text[:at[0]]}\n{body.strip()}\n" + ("\n" + rest if rest else "")


def saved_review(text: str) -> dict:
    """The review written in the spec file, when it covers the current content."""
    if old_format(text):
        m = REVIEW.search(text)
    else:
        at = section_at(text, "Spec review")
        m = REVIEW_BODY.fullmatch(text[at[0]:at[1]].strip()) if at else None
    if not m or m.group(3) != spec_hash(text):
        return {}
    notes = m.group(4).strip()
    return {"verdict": m.group(2), "hash": m.group(3), "notes": "" if notes == NO_COMMENTS else notes, "at": m.group(1)}


def sections(text: str) -> dict[str, str]:
    """`##` sections and `###` subsections (key: the title alone) with the content without the heading."""
    if not old_format(text):
        return hashed_sections(text)
    out: dict[str, str] = {}
    for m in re.finditer(r"^(#{2,3}) (.+?)\n(.*?)(?=^#{2,3} |\Z)", text, re.S | re.M):
        out.setdefault(m.group(2).strip(), m.group(3).strip())
    return out


def hashed_sections(text: str) -> dict[str, str]:
    """`Format: 2`: only what the hash covers. The `##` sections with their subsections, and the `###` parts of Intent."""
    text = hashed(text)
    found, out, parent = headings(text), {}, ""
    for i, (level, title, _, start) in enumerate(found):
        parent = title if level == 2 else parent
        if (title in INTENT) != (level == 3) or level == 3 and parent != "Intent":
            continue
        end = next((h[2] for h in found[i + 1:] if h[0] <= level), len(text))
        out.setdefault(title, text[start:end].strip())
    return out


def hashed(text: str) -> str:
    """`Format: 2`: the text from the heading `## Intent` to the heading `## Spec review`."""
    two = [h for h in headings(text) if h[0] == 2]
    start = next((h[2] for h in two if h[1] == "Intent"), 0)
    return text[start:next((h[2] for h in two if h[1] == "Spec review" and h[2] > start), len(text))]


def old_hashed(text: str) -> str:
    """The same for a spec without `Format:`: up to the first place with the name, also inside a sentence."""
    start, end = text.find("## Intent"), text.find("## Spec review")
    return text[start if start >= 0 else 0:end if end > start else len(text)]


def spec_hash(text: str) -> str:
    """Hash of the spec content: from `## Intent` to the review section, without trailing whitespace on lines."""
    if old_format(text):
        body = old_hashed(text).strip().splitlines()
    else:
        body = [f"Format: {header(text)['Format']}", *hashed(text).strip().split("\n")]
    return hashlib.sha256("\n".join(ln.rstrip() for ln in body).encode("utf-8")).hexdigest()[:16]


def named_earlier(text: str) -> bool:
    """Old format: the first place with the name of the review heading, where the hash ends, is not the only such heading."""
    first = text.find("## Spec review")
    return first >= 0 and [m.start() for m in re.finditer(r"^##[ \t]+Spec review[ \t]*$", text, re.M)] != [first]


def heading_problems(text: str) -> list[str]:
    found = headings(text)
    two = [h[1] for h in found if h[0] == 2]
    intent = section_at(text, "Intent") or (0, 0)
    parts = [h[1] for h in found if h[0] == 3 and intent[0] <= h[2] < intent[1]]
    fixed = ["Intent", "Spec review", "Approval"]
    out = [f"missing heading `## {name}` (a whole line outside a code block)" for name in fixed if name not in two]
    out += [f"repeated heading `{mark} {name}`" for mark, names in (("##", two), ("###", parts))
            for name in dict.fromkeys(names) if names.count(name) > 1]
    if not out and [name for name in two if name in fixed] != fixed:
        out.append("the order of the headings has to be: `## Intent`, `## Spec review`, `## Approval`")
    if "Tests" in two and "Approval" in two and two.index("Tests") < two.index("Approval"):
        out.append("the section `## Tests` belongs after the section Approval (written by `paths.py test`)")
    if "Report" in two and "Spec review" in two and two.index("Report") < two.index("Spec review"):
        out.append("the heading `## Report` before `## Spec review`: this is the name of the report that the harness writes at the end, "
                   "so use another one")
    if CHANGED in two and "Spec review" in two and two.index(CHANGED) > two.index("Spec review"):
        out.append(f"the section `## {CHANGED}` after `## Spec review` is outside the approval: put it before")
    return out


# ---------------------------------------------------------------- requirements, contract


def requirements(text: str) -> list[dict]:
    """The numbered requirements of the spec: number, text, its hash and the values of the lines `Test:`."""
    out: list[dict] = []
    item: list[str] | None = None
    for _, ln, code in lines(sections(text).get("Requirements", "")):
        number, field = (None, None) if code else (NUMBERED.match(ln), re.fullmatch(FIELD % "Test", ln))
        if number:
            item = []
            out.append({"n": int(number.group(1)), "lines": item, "tests": []})
        elif not code and HEADING.fullmatch(ln):
            item = None                              # a group of requirements
        if item is not None:
            item.append(ln.rstrip())
            if field and field.group(1):
                out[-1]["tests"].append(field.group(1))
    for r in out:
        r["body"] = "\n".join(r.pop("lines")).strip()
        r["text"] = hashlib.sha256(r["body"].encode("utf-8")).hexdigest()[:16]
    return out


def stray(text: str) -> list[str]:
    """Lines of Requirements that look like a requirement (a list, a number, a heading) but belong to none: without a
    test and outside the list for the human."""
    out, in_group = [], False
    for _, ln, code in lines(sections(text).get("Requirements", "")):
        if code or not ln.strip() or re.fullmatch(FIELD % "Test", ln):
            continue
        if NUMBERED.match(ln):
            in_group = False
        elif HEADING.fullmatch(ln):
            in_group = True
        elif in_group or STRAY.fullmatch(ln):
            out.append(ln.strip())
    return out


def test_form(value: str) -> tuple[str, str]:
    """A line `Test:` as (form, test file or what the human does), with the forms from FORMS; an empty one is unclear."""
    whole = re.fullmatch(r"`([^`]+)`", value)
    bare = whole.group(1).strip() if whole else value
    manual = re.fullmatch(r"manual(?![\w./-])\s*(,?)\s*(.*)", bare, re.I)
    if manual:
        how = manual.group(2) if manual.group(1) else ""
        return "manual", "" if how.startswith(PLACEHOLDER) else how
    m = TEST_FORM.fullmatch(value.rstrip(".")) or TEST_FORM.fullmatch(bare.rstrip("."))
    file = m.group(1).strip("`") if m else ""
    if not re.search(r"[/.]", file):
        return "", ""
    return {"p": "passes", "t": "inside"}.get((m.group(2) or " ")[0].lower(), "fails"), plain(file)


def requirement_problems(text: str) -> list[str]:
    found = requirements(text)
    if not found:
        return ["Requirements: number the requirements at the start of the line (`1. …`), each with an acceptance "
                f"criterion and one line `Test:` with {TEST_FORMS}"]
    numbers = [r["n"] for r in found]
    forms = {id(r): test_form(r["tests"][0]) for r in found if len(r["tests"]) == 1}
    out = []
    for why, bad in (
            ("a repeated number", [n for n in dict.fromkeys(numbers) if numbers.count(n) > 1]),
            ("without a line `Test:`", [r["n"] for r in found if not r["tests"]]),
            ("more than one line `Test:`", [r["n"] for r in found if len(r["tests"]) > 1]),
            ("`manual` without a description of how the human checks it",
             [r["n"] for r in found if forms.get(id(r)) == ("manual", "")]),
            ("unclear line `Test:`", [r["n"] for r in found if forms.get(id(r), "x")[0] == ""])):
        if bad:
            out.append(f"Requirements, {why}: {numbered(bad)}")
    bad = [r["n"] for r in found if forms.get(id(r), ("",))[0] not in ("", "manual") and NO_FILE.search(r["tests"][0])]
    if bad:
        out.append(f"Requirements, the line `Test:` needs the path of one file with `/`, without `::`, `#`, `*` or a line number (the "
                   f"name of the test belongs in the command of `paths.py test`): {numbered(bad)}")
    if any("`Test:`" in p for p in out):
        out.append(f"the line `Test:` has one of the forms {TEST_FORMS}")
    out += [f"Requirements, a line that belongs to no numbered requirement: {shown(ln[:120])}. Number it at the start of the "
            "line, indent it by three spaces under its requirement, or put it before the first heading of a group" for ln in stray(text)[:5]]
    return out


def base_of(root: Path, text: str) -> str:
    base = header(text).get("Base") or "HEAD"
    return "HEAD" if base.startswith("-") or P.git(root, "cat-file", "-e", f"{base}^{{commit}}") is None else base


def code_files_as_tests(root: Path, text: str) -> list[str]:
    """A file that existed before and has no test name is code: it cannot be added to the old version."""
    base = base_of(root, text)
    out = []
    for r in requirements(text):
        form, file = test_form(r["tests"][0]) if len(r["tests"]) == 1 else ("", "")
        if form in ("fails", "passes") and not P.TEST_FILE.search(file) \
                and P.git(root, "cat-file", "-e", f"{base}:{file.rstrip('/')}") is not None:
            out.append(f"Requirements, {r['n']}: `{file}` existed before the change and has no test name, so it is code. "
                       f"When the tests are in this file: `Test: {file}, tests inside the code`")
    return out


def changed_tests(text: str) -> tuple[list[dict], list[str]]:
    """The section `Changed tests`: ({file, form, new file, reason} of each line, lines that cannot be understood). An indented
    line continues the reason of the one above."""
    found, unclear = [], []
    for _, ln, code in lines(sections(text).get(CHANGED, "")):
        m = None if code else CHANGED_LINE.fullmatch(ln.rstrip())
        if m:
            form = (m.group(2) or "changed").split()[0].lower()
            found.append({"file": plain(m.group(1).strip("`")), "form": form, "new": plain((m.group(3) or "").strip("`")),
                          "reason": (m.group(4) or "").strip()})
        elif found and not code and re.match(r"\s+\S", ln):
            found[-1]["reason"] += " " + ln.strip()
        elif ln.strip():
            unclear.append(ln.strip())
    return found, unclear


def changed_problems(root: Path, text: str) -> list[str]:
    """What the human could not approve: a line that names no single old test, or gives no reason."""
    found, unclear = changed_tests(text)
    out = [f"{CHANGED}, unclear line: {shown(ln[:120])}. The forms: {CHANGED_FORMS}" for ln in unclear[:5]]
    if not found:
        return out
    base = base_of(root, text)
    start = R.Start(root, base)
    files = R.base_files(root, base, start.settings)
    old = {f for f in files if start.is_test(f)}

    def wrong(file: str, new: bool) -> str:
        if file in old:
            return "existed before as an old test, so it is not a new file" if new else ""
        if file.endswith("/") or (root / file).is_dir() or any(f.startswith(file + "/") for f in files):
            return "is a folder: name each file"
        if re.search(r"[*?\\]|::|:\d", file):
            return "is not the path of one file with `/`: a pattern, a line number and the name of a test do not count"
        return "" if new else "is not a test file of the version from the start of the task"

    named = [f for a in found for f in (a["file"], a["new"]) if f]
    out += [f"{CHANGED}: `{f}` is named more than once" for f in dict.fromkeys(named) if named.count(f) > 1]
    for a in found:
        out += [f"{CHANGED}: `{f}` {why}" for f, why in ((a["file"], wrong(a["file"], a["form"] == "new")),
                                                         (a["new"], wrong(a["new"], True) if a["new"] else "")) if why]
        if not re.search(r"\w", a["reason"]) or a["reason"].startswith(PLACEHOLDER):
            out.append(f"{CHANGED}: `{a['file']}` has no reason after the colon")
    return out


def changed_line(a: dict) -> str:
    how = {"changed": "", "new": ", new", "deleted": ", deleted", "moved": f", moved to {a['new']}"}[a["form"]]
    return f"{shown(a['file'] + how)}: {shown(a['reason'])}"


def shared(root: Path, base: str, a: dict) -> bool:
    """A file that other tests load: known by its name, or an old one in which no test is found."""
    if R.SWITCH_FILE.search(a["file"]) or R.TEST_DATA.search(a["file"]):
        return True
    old = P.git(root, "show", f"{base}:{a['file']}") if a["form"] != "new" else None
    return old is not None and not any(map(R.TEST_DEF.search, old.splitlines()))


def changed_for_the_human(root: Path, text: str) -> str:
    base = base_of(root, text)
    out = [f"- {changed_line(a)}" + (". Other tests load such a file, so this changes all of them" if shared(root, base, a) else "")
           for a in changed_tests(text)[0]]
    return "Old tests that you approve to change; the others run with their old content on the new code:\n" + "\n".join(out) \
        if out else ""


def numbered(numbers) -> str:
    return ", ".join(map(str, numbers))


def contract_gaps(s: dict[str, str]) -> tuple[list[str], list[str]]:
    """(missing, empty) points of the section Contract."""
    missing, empty = [], []
    for name in CONTRACT:
        found = [m.group(1) for m in (re.fullmatch(FIELD % name, ln) for ln in s.get("Contract", "").split("\n")) if m]
        if not found:
            missing.append(name)
        elif not any(v and not v.startswith(PLACEHOLDER) for v in found):
            empty.append(name)
    return missing, empty


def contract_problems(s: dict[str, str], settings: dict) -> list[str]:
    refs = [f.split("#")[0] for f in REF.findall(s.get("Affected", "") + "\n" + s.get("Plan", ""))]
    files = [f for f in dict.fromkeys(refs) if "*" not in f and P.contract_file(f, settings)]
    missing, empty = contract_gaps(s)
    if not files or not missing and not empty:
        return []
    what = "; ".join(f"{k}: {', '.join(v)}" for k, v in (("missing", missing), ("empty", empty)) if v)
    return [f"the change touches a contract ({', '.join(files[:5])}): the section `## Contract` before `## Spec review` needs "
            f"a line for each of its four points (`does not apply` is an answer); {what}"]


def for_the_human(text: str) -> str:
    """What the human should know before the approval: requirements without a test that fails first, or the old format."""
    if old_format(text):
        return OLD_FORMAT
    out = []
    for r in requirements(text):
        form, what = test_form(r["tests"][0]) if r["tests"] else ("", "")
        if form == "manual":
            out.append(f"- {r['n']}: by hand: {what}")
        elif form in ("passes", "inside"):
            out.append(f"- {r['n']}: {FORMS[form].split(',')[0]} ({what})")
    return "Requirements without a test that fails first:\n" + "\n".join(out) if out else ""


def before_approval(root: Path, text: str) -> str:
    """The same with the old tests that may change."""
    return "\n\n".join(filter(None, (for_the_human(text), "" if old_format(text) else changed_for_the_human(root, text))))


# ---------------------------------------------------------------- records of the tests


def fingerprint(rec: dict) -> str:
    """Everything that `test` and `break` wrote: `finish` adds its result later."""
    kept = {k: v for k, v in rec.items() if k != "result"}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode("utf-8")).hexdigest()


def read_records(text: str) -> tuple[dict[int, dict], list[str]]:
    """({requirement: record}, lines that cannot be read) from the section Tests after the approval."""
    at, approval = section_at(text, "Tests"), section_at(text, "Approval")
    records: dict[int, dict] = {}
    bad: list[str] = []
    if not at or not approval or at[0] < approval[0]:
        return records, bad
    for ln in text[at[0]:at[1]].split("\n"):
        if not ln.strip() or ln.startswith(("```", CONTRACT_NOTE)):
            continue
        try:
            rec = json.loads(ln)
        except (ValueError, RecursionError):
            rec = None
        if isinstance(rec, dict) and "manual" in rec and "cmd" not in rec:
            continue
        if not isinstance(rec, dict) or type(rec.get("requirement")) is not int or not isinstance(rec.get("cmd"), str) \
                or not isinstance(rec.get("expect"), (str, type(None))) or rec["requirement"] in records \
                or not isinstance(rec.get("with", []), list) or not whole_break(rec.get("break")):
            bad.append(ln)
        else:
            records[rec["requirement"]] = rec
    return records, bad


def whole_break(value) -> bool:
    return value is None or isinstance(value, dict) and all(isinstance(value.get(k), str) for k in ("patch", "expect"))


def with_records(text: str, records: list[dict], note: str = "") -> str:
    """The spec with the section Tests: one line of JSON for each record."""
    body = "\n".join(line if line.isprintable() else json.dumps(r) for r in records
                     for line in [json.dumps(r, ensure_ascii=False)])
    return put(text, "Tests", f"```json\n{body}\n```" + (f"\n\n{note}" if note else ""))


def shown(text: str) -> str:
    """Text from the file for the terminal: every line indented, control characters visible."""
    return "".join("\n      " if c == "\n" else c if unicodedata.category(c)[0] != "C"
                   else c.encode("unicode_escape").decode() for c in text)


def record_lines(rec: dict) -> str:
    """Everything of a record that `finish` runs or applies, in full, for the human and the reviewer."""
    out = f"\n    command: {shown(rec['cmd'])}"
    if rec["expect"]:
        out += f"\n    expected reason on the old version: {shown(rec['expect'])}"
    if rec.get("with"):
        out += f"\n    added to the old version with --with: {shown(', '.join(map(str, rec['with'])))}"
    if rec.get("break"):
        out += (f"\n    break, after which the test has to fail with: {shown(rec['break']['expect'])}"
                + ("\n    --load: with this break the code may fail to load" if rec["break"].get("load") else "")
                + f"\n      {shown(rec['break']['patch'].rstrip())}")
    return out


def side_by_side(text: str, records: list[dict]) -> str:
    """Requirement, test, command and break next to each other: what a program cannot judge."""
    saved = {rec["requirement"]: rec for rec in records}
    out = ["For the human and the reviewer. A program cannot judge whether each test checks its requirement and whether "
           "each break hits its behavior:"]
    for r in requirements(text):
        rec, (form, what) = saved[r["n"]], test_form(r["tests"][0])
        out.append(f"\n  requirement {shown(r['body'])}\n    test: {shown(what)} ({FORMS[form]})"
                   + (record_lines(rec) if "cmd" in rec else ""))
        notes = [n for n in (rec.get("note"), "no run on the old version: only the break shows that the tests can fail"
                             if form == "inside" else "") if n]
        out += [f"    note: {n}" for n in notes]
    return "\n".join(out)


def restore_records(text: str) -> tuple[dict[str, str], str]:
    """`resume`: (fingerprints of the records that count, what the human should see)."""
    records, bad = read_records(text)
    now = {r["n"]: r for r in requirements(text)}
    prints, out = {}, []
    for n, rec in records.items():
        out.append(f"\n  - requirement {n}: {shown(rec['cmd'])}{record_lines(rec)}")
        if n in now and rec.get("text") == now[n]["text"]:
            form = test_form(now[n]["tests"][0])[0] if now[n]["tests"] else ""
            if form in (("fails",) if rec["expect"] and rec.get("code") else ("passes", "inside") if rec["expect"] is None
                        else ()):
                prints[str(n)] = fingerprint(rec)
            else:
                out.append(f"\n    the record does not show the form of the test from the spec (requirement {n}): a new record is "
                           "needed")
        else:
            out.append(f"\n    requirement {n} changed after its test was saved: a new record is needed")
    out += [f"\n  - a line that cannot be read, a new record is needed: {shown(ln)}" for ln in bad]
    return prints, "".join(out) + (f"\n  {HOW_RECORD}" if len(prints) < len(records) or bad else "")


# ---------------------------------------------------------------- spec-check


def domain_docs(root: Path, settings: dict) -> list[str]:
    pats = settings.get("domainDocs") or DOMAIN_DEFAULT
    found: set[str] = set()
    for pat in pats:
        if not isinstance(pat, str) or not pat.strip():
            continue
        try:
            found.update(p.relative_to(root).as_posix() for p in root.glob(pat) if p.is_file())
        except (OSError, ValueError):
            continue
    return sorted(found)


def plain(ref: str) -> str:
    """A reference without a leading `./` or `/`; the dot of `.github/x.yml` is part of the name."""
    return re.sub(r"^(?:\./|/)+", "", ref.strip())


def exists(root: Path, ref: str) -> bool:
    ref = plain(ref)
    if not ref or ref.startswith(("http:", "https:")) or ".." in Path(ref).parts:
        return False
    return (root / ref).exists()


def check(root: Path, text: str, settings: dict) -> tuple[list[str], list[str]]:
    """(problems, domain documents). Problems block the review and the approval."""
    s, old = sections(text), old_format(text)
    problems = [] if old else heading_problems(text)
    if old and named_earlier(text):
        problems.append("the name of the heading `## Spec review` stands in the text before the heading itself: the hash "
                        "ends there, so the approval would not cover what follows. Write it in another way")
    elif old:
        covered = sections(old_hashed(text))
        problems += [f"section {name} is outside the hash, so the approval would not cover it: put it before the heading "
                     "`## Spec review`" for name in REQUIRED if s.get(name) and covered.get(name) != s[name]]
    for name in REQUIRED if old else (*REQUIRED[:3], "Consumers", "Terms", *REQUIRED[3:]):
        body = s.get(name, "")
        if not body or body.startswith(PLACEHOLDER):
            problems.append(f"section {name} to fill in")
    if s.get("Requirements") and not s["Requirements"].startswith(PLACEHOLDER):
        if not old:
            problems += requirement_problems(text) + code_files_as_tests(root, text)
        elif not ITEM.search(s["Requirements"]):
            problems.append("Requirements: a list of requirements (bullets or numbers), each with an acceptance criterion")
    if not old:
        problems += contract_problems(s, settings) + changed_problems(root, text)
    open_q = OPEN_Q.findall(s.get("Open questions", ""))
    if open_q:
        problems.append("open questions (settled by the human, then `- [x] question: answer`): "
                        + "; ".join(q.strip() for q in open_q[:5]))
    unchanged = s.get("Unchanged", "")
    refs_all: list[str] = []
    if unchanged and not unchanged.startswith(PLACEHOLDER):
        items = [ln for ln in unchanged.splitlines() if ITEM.match(ln)]
        if not items:
            problems.append("Unchanged: a list of rules (bullets), each with a reference to code or a domain document")
        for ln in items:
            refs = REF.findall(ln)
            refs_all += refs
            if not refs:
                problems.append(f"Unchanged without a reference to code or a domain document: {ln.strip()[:100]}")
            elif not any(exists(root, r) for r in refs):
                problems.append(f"Unchanged: reference to a file that is not in the repo: {', '.join(refs)}")
    docs = domain_docs(root, settings)
    if docs:
        cited = {plain(r) for r in refs_all + REF.findall(s.get("Constraints", ""))}
        if not cited & set(docs):
            problems.append("the project has domain documents (" + ", ".join(docs[:5]) + "): refer in Unchanged "
                            "or Constraints to the rules the change concerns")
    return problems, docs


# ---------------------------------------------------------------- effort and handoff


def effort(settings: dict, phase: str) -> str:
    raw = settings.get("effort") if isinstance(settings.get("effort"), dict) else {}
    level = raw.get(phase, EFFORT_DEFAULT.get(phase, "medium"))
    return level if level in ("low", "medium", "high", "max") else "medium"


def hints(level: str) -> list[str]:
    try:
        from ck import adapters
        return [f"- {h}: `{adapters.session_hint(h, level)}`" for h in HOSTS]
    except Exception:          # noqa: BLE001 - without the core: level names only
        return [f"- set effort `{level}` when starting the session, if the tool supports it"]


def handoff_file(state: dict) -> str:
    return re.sub(r"\.md$", "", state["file"]) + ".handoff.md"


def handoff_text(root: Path, state: dict, settings: dict, note: str, said=()) -> tuple[str, str]:
    """(handoff file path, content) for the finished phase of the active task. `said`: the answers of other modules."""
    import report
    rel = handoff_file(state)
    counts, _ = P.changes(root, state["base"])
    changed = sorted(f for f in counts if not P.is_task_file(f, settings))
    phase, nxt = phases(state)
    level = effort(settings, f"feature.{nxt}" if state["path"] == "feature" and nxt in ("spec", "impl")
                   else ("review" if nxt == "review" else state["path"]))
    lines = [f"# Handoff: {state.get('title', '')}", "",
             f"Task: `{state['file']}` (path {state['path']}, status {state.get('status')})",
             f"Finished phase: {phase}. Next: {nxt}.",
             f"Change base: `{state['base'][:12]}`; saved {P.now()}", "",
             "## How to start the next phase", "",
             "New session (fresh context), phase effort: " + level + ". Start command:", "", *hints(level), "",
             *first_message(root, state, settings, rel),
             "## State", "",
             "- approved spec: " + (state.get("approved", {}).get("hash") or "none"),
             "- changed files other than task files: " + (", ".join(changed[:20]) or "none"), "",
             *(["## From other modules", "", *(f"- {a['module']}: {report.flat(x)}" for a in said for x in a["lines"] + a["open"]), ""]
               if said else []),
             "## Note from the finished phase", "", note.strip() or "(none)", ""]
    return rel, "\n".join(lines)


def first_message(root: Path, state: dict, settings: dict, rel: str) -> list[str]:
    """What the human sends in the new session; for a feature also `resume` and, separately, the approval message."""
    read = f"read {rel} and {state['file']}, then do the next phase"
    if state["path"] != "feature" or state.get("status") in P.DONE:
        return [f"First message in the new session: `{read}`.", ""]
    out = ["First message in the new session (on another machine: commit and push the spec and this file first):", "",
           "```", f"run `{resume_command(state['file'])}`, {read}", "```", ""]
    text = read_spec(root / state["file"]) or ""
    review = state.get("review") or {}
    if text and review.get("hash") == spec_hash(text):
        out += ["## Approval on another machine", "",
                "An approval does not move between machines. When `resume` in the new session says that the spec waits "
                "for approval, look at what it restored, then approve:", ""]
        if in_chat(settings):
            out += ["```", approve_message(review), "```", "",
                    "This message is an approval of the spec: only the human sends it, after the first message, as a "
                    f"message of its own. The other way: `{approve_command(review)}` in the human's terminal.", ""]
        else:
            out += [f"`{approve_command(review)}` in the human's terminal.", ""]
    return out


def phases(state: dict) -> tuple[str, str]:
    """(finished phase, next phase) as seen from the status."""
    status = state.get("status")
    if state.get("path") != "feature":
        return "implementation", "review"
    if status in ("spec", "reviewed", "conflict"):
        return "spec", "spec"
    if status == "approved":
        return "spec", "impl"
    return "impl", "review"


def context_tokens(transcript: str) -> int | None:
    """Context size from the session transcript: the last `usage` (Claude: input + cache), `last_token_usage`
    (Codex); otherwise an estimate from the transcript size (4 characters per token, overestimates)."""
    if not transcript:
        return None
    try:
        size = os.path.getsize(transcript)
        with open(transcript, "rb") as f:
            f.seek(max(0, size - 400_000))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    claude = list(re.finditer(r'"input_tokens"\s*:\s*(\d+)[^{}]*?"cache_creation_input_tokens"\s*:\s*(\d+)'
                              r'[^{}]*?"cache_read_input_tokens"\s*:\s*(\d+)', tail))
    if claude:
        m = claude[-1]
        return int(m.group(1)) + int(m.group(2)) + int(m.group(3))
    codex = list(re.finditer(r'"last_token_usage"\s*:\s*\{[^{}]*?"input_tokens"\s*:\s*(\d+)', tail))
    if codex:
        return int(codex[-1].group(1))
    return size // 4


# ---------------------------------------------------------------- approval in the conversation


def in_chat(settings: dict) -> bool:
    return settings.get("approve.inChat") == "allow"


def approve_message(review: dict) -> str:
    """The message with which the human approves this version of the spec."""
    return f"approve {review.get('hash', '')}" + (" despite conflict" if review.get("verdict") == "conflict" else "")


def approve_command(review: dict) -> str:
    return f"python {P.SELF} approve" + (" --despite-conflict" if review.get("verdict") == "conflict" else "")


def how_to_approve(review: dict, settings: dict, host: str = "claude") -> str:
    """Both ways for the human, ready to copy."""
    command = f"`{approve_command(review)}` in the human's own terminal"
    if not in_chat(settings) or host != "claude":
        return f"To approve: {command}."
    return ("To approve, the human sends this as a message of its own in the conversation (Claude Code):\n\n"
            f"{approve_message(review)}\n\nThe other way: {command}.")


def approval_file(root: Path) -> Path:
    """The permission from the hook and the ids of used messages; next to the state, `clear` does not touch it."""
    return P.state_file(root).with_name("approval.json")


def load_approvals(root: Path) -> dict | None:
    """None when the file is damaged: then it is not known which messages were used."""
    try:
        data = json.loads(approval_file(root).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"used": []}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("used"), list) else None


def save_approvals(root: Path, data: dict) -> None:
    p = approval_file(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    P.write_text(p, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def permission(root: Path, command: str, file: str, h: str, despite: bool = False) -> dict:
    """The fresh permission from the hook for exactly this command (`approve` or `checked`) and content, or {}."""
    p = (load_approvals(root) or {}).get("permission")
    if not isinstance(p, dict) or not isinstance(p.get("at"), (int, float)) \
            or not 0 <= time.time() - p["at"] <= PERMISSION_SEC:
        return {}
    return p if [p.get(k) for k in ("command", "file", "hash", "despite_conflict")] == [command, file, h, despite] else {}


def use_permission(root: Path, chat: dict) -> tuple[str, dict]:
    """(who decided and where, fields for the state). A permission is used up; without one it is the human's terminal."""
    if not chat:
        who = (P.git(root, "config", "user.name") or "").strip() or "human"
        return who, {"by": who}
    data = load_approvals(root) or {"used": []}
    save_approvals(root, {"used": [*data["used"], chat["message"]]})
    return f"{IN_CHAT} (session {chat['session']})", {"by": IN_CHAT, "session": chat["session"], "message": chat["message"]}


def without_permission(root: Path) -> bool:
    """The shell of an agent tool, where only a permission from the hook counts."""
    if "CLAUDECODE" not in os.environ:
        return False
    off = P.hooks_off(root)
    if "gates" in (off.get("off") or []):
        print("The approval is refused because the ck gates do not run in this session, so nothing here read the "
              f"message of the human. Sending it again now does not help. First: {off['message']}. When the hooks "
              "run, the human sends the approval again as the latest message.", file=sys.stderr)
    return True


def latest_message(transcript: str) -> tuple[dict, str]:
    """(latest message of the human in the session record, reason when it cannot be relied on). Claude Code marks what the
    human typed with `origin.kind` = `human`. A newer message without a known author (also an interruption or a waiting
    one) may be the human's change of mind, so it counts against the approval."""
    try:
        raw = Path(transcript).read_bytes() if transcript else b""
    except (OSError, ValueError):
        raw = b""
    if not raw.strip():
        return {}, "there is no session record to read"
    found, unsure, queue = {}, "", []                  # queue: [text, whether the agent got it during its turn]
    for line in raw.split(b"\n"):
        if not line.strip():
            continue
        try:
            rec = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            rec = None
        if not isinstance(rec, dict):
            return {}, "the session record is damaged"
        queued = str(rec.get("content") or "").strip() if rec.get("type") == "queue-operation" else ""
        if queued and rec.get("operation") == "remove":
            for q in [q for q in queue if q[0] == queued][:1]:
                q[1] = True
        elif queued and not queued.startswith(BACKGROUND):
            queue.append([queued, False])
        if rec.get("type") == "attachment" and isinstance(rec.get("attachment"), dict) \
                and rec["attachment"].get("type") == "queued_command" and author(rec["attachment"]) == "human":
            unsure = ("a newer message of the human came while the agent was working (an approval sent then has to be sent "
                      "again after the turn ends)")
        if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isSidechain") or rec.get("isCompactSummary"):
            continue                                 # the summary of a shortened conversation is not a new message
        kind = author(rec)
        if kind == "human":
            found, unsure = rec, ""
            own = [i for i, q in enumerate(queue) if not q[1] and q[0] in texts(rec)]
            queue = [q for q in queue[own[0] + 1:] if not q[1]] if own else []     # what was sent after this message
        elif not kind and not tool_result(rec):
            unsure = "the session record does not say who wrote the latest message"
    if unsure or queue:
        return {}, unsure or "a newer message is waiting in the queue"
    return found, "" if found else "the session record has no message marked as written by the human"


def author(rec: dict) -> str | None:
    return rec["origin"].get("kind") if isinstance(rec.get("origin"), dict) else None


def texts(rec: dict) -> list[str]:
    content = rec["message"].get("content") if isinstance(rec.get("message"), dict) else None
    blocks = content if isinstance(content, list) else [{"text": content}]
    return [b["text"].strip() for b in blocks if isinstance(b, dict) and isinstance(b.get("text"), str)]


def tool_result(rec: dict) -> bool:
    content = rec["message"].get("content") if isinstance(rec.get("message"), dict) else None
    return "toolUseResult" in rec or (isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content))


def typed_text(rec: dict) -> str | None:
    """Text of a message made only of text; None for anything else. The app may add blocks that are entirely a
    `<system-reminder>`: only those are left out."""
    message = rec.get("message")
    if "toolUseResult" in rec or not isinstance(message, dict) or message.get("role") != "user":
        return None
    content = message.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list) or not all(
            isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str) for b in content):
        return None
    typed = [b["text"] for b in content if not REMINDER.fullmatch(b["text"])]
    return typed[0] if len(typed) == 1 else None


def moment(text) -> dt.datetime | None:
    """A time with a zone (`Z` too, which Python 3.10 does not read), to the second like the times in the state."""
    try:
        t = dt.datetime.fromisoformat(re.sub(r"Z$", "+00:00", text))
    except (TypeError, ValueError):
        return None
    return t.replace(microsecond=0) if t.tzinfo else None


# ---------------------------------------------------------------- commands


def cmd_start(args, root: Path, settings: dict, head: str) -> tuple[str, str] | int:
    missing = [n for n in ("problem", "outcome") if not (getattr(args, n) or "").strip()]
    if missing:
        print("feature requires an intent: --problem and --outcome (missing: " + ", ".join(missing) + "); also "
              "--affected, --consumers, --constraints, --terms, --questions (questions separated by semicolons)",
              file=sys.stderr)
        return 2
    return "spec", template(args.title, args.problem, args.outcome, args.affected or "", args.consumers or "",
                            args.constraints or "", args.terms or "", args.questions or "", head)


def read_spec(p: Path) -> str | None:
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def resume_command(rel: str) -> str:
    return f"python {P.SELF} resume " + (f'"{rel}"' if " " in rel else rel)


def unfinished(root: Path, settings: dict) -> list[dict]:
    """Feature specs in `paths.dir` that are not done, for `status` without a task."""
    out = []
    for p in sorted((root / P.task_dir(settings)).glob("*.md")):
        head = header(read_spec(p) or "")
        if head.get("kind") == "Feature" and head.get("Path") == "feature" and head.get("Status") not in P.DONE:
            rel = p.relative_to(root).as_posix()
            out.append({"file": rel, "title": head["title"], "status": head.get("Status", ""),
                        "resume": resume_command(rel)})
    return out


def find_base(root: Path, rel: str, given: str, written: str | None) -> tuple[str, str]:
    """(full commit id of the change base, "") or ("", reason of the refusal)."""
    written = written or None                        # an empty `Base:` is the same as none
    if written is not None and given:
        return "", "the file has its own `Base:`; --base is only for a file without it"
    if written is not None and not COMMIT.fullmatch(written):
        return "", f"`Base: {written}` in the file is not a full commit id"
    if not written and not given:
        return "", "the file has no `Base:` (written by an older version); pass --base <commit the task started from>"
    shallow = (P.git(root, "rev-parse", "--is-shallow-repository") or "").strip() == "true"
    history = " This is a shallow clone: fetch the whole history with `git fetch --unshallow`, then run resume again." \
        if shallow else ""
    ref = written or given
    base = "" if ref.startswith("-") else (P.git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}") or "").strip()
    if not base:
        return "", f"the base {ref} is not in this repo." + (history or " Fetch the branch it is on (`git fetch --all`).")
    if P.git(root, "merge-base", "--is-ancestor", base, "HEAD") is None:
        return "", f"the base {base[:12]} is not an ancestor of HEAD: check out the branch of the task." + history
    if P.git(root, "cat-file", "-e", f"{base}:{rel}") is not None:
        return "", (f"the base {base[:12]} already contains the spec, so it is later than the start of the task; "
                    "the changes since the start would not be visible")
    return base, ""


def cmd_resume(args, root: Path) -> int:
    """Restores a feature from its committed spec file. The file can be edited by the agent, so the status is `reviewed`
    at most, and everything that could not be checked is printed for the human."""
    settings = P.settings_from_ck(root)

    def refuse(why: str) -> int:
        print(f"resume refused: {why}", file=sys.stderr)
        return 1

    rel = P.relative(root, args.file, str(Path.cwd()))
    text = read_spec(root / rel) if rel else None
    if text is None:
        return refuse(f"cannot read {args.file} in this repo")
    head = header(text)
    if head.get("Path") in ("quick", "bug"):
        return refuse("a quick change or a bug has no phase boundary, and the proof of a repro test belongs to the "
                      "machine where it ran. Start the task again (`start " + head["Path"] + "`)")
    if head.get("kind") != "Feature" or head.get("Path") != "feature" or not P.is_task_file(rel, settings):
        return refuse(f"{rel} is not a feature spec from {P.task_dir(settings)}/")
    if unknown_format(text):
        return refuse(unknown_format(text))
    old = P.load_state(root)
    active = bool(old) and old.get("status") not in P.DONE
    if active and old.get("file") == rel and not args.replace:
        print(f"This task is already active here ({rel}, status {old.get('status')}); nothing to restore.")
        import report
        report.Clock.more = {"restored": False}                             # not a beginning for the count of the time
        return 0
    if active and not args.replace:
        return refuse(f"active task {old['file']} ({old['path']}, status {old.get('status')}). Finish it or pass --replace")
    if head.get("Status") in P.DONE:
        return refuse(f"{rel} is done")
    commit = (P.git(root, "rev-parse", "HEAD") or "").strip()
    if not commit or P.git(root, "cat-file", "-e", f"HEAD:{rel}") is None \
            or P.git(root, "diff", "--quiet", "HEAD", "--", f":(top,literal){rel}") is None:
        return refuse(f"{rel} is not committed in its current version. Commit it first")
    base, why = find_base(root, rel, args.base or "", head.get("Base"))
    if why:
        return refuse(why)
    review = saved_review(text)
    status = {"ok": "reviewed", "conflict": "conflict"}.get(review.get("verdict", ""), "spec")
    if active:
        P.abandon(root, old, "replace")
    state = {"path": "feature", "file": rel, "title": head["title"], "base": base, "status": status,
             "started": head.get("Start") or P.now(), "acked": [], "gate": commit, "resumed": P.now()}
    if review:
        state["review"] = review
    tests = ""
    if not old_format(text):
        state["tests"], tests = restore_records(text)
    P.save_state(root, state)
    P.event(root, "resume", labels={"path": "feature", "task": rel}, status=status)
    counts, _ = P.changes(root, base)
    changed = sorted(f for f in counts if not P.is_task_file(f, settings))
    print(json.dumps({"path": "feature", "file": rel, "base": base[:12], "status": status}, ensure_ascii=False))
    print("Restored from the file, which anyone could have edited. Show the human what could not be checked:\n"
          "- review: " + (f"verdict {review['verdict']} for this version ({review['hash']})"
                          + (f", {shown(review['notes'])}" if review["notes"] else "") if review
                          else "none for this version of the spec") + "\n"
          f"- base: {base}\n"
          "- files other than task files changed since the base: "
          + ("".join(f"\n  - {f}" for f in changed) or "none")
          + (f"\n- saved tests, whose commands `finish` will run:{tests}" if tests else ""))
    if review:
        print("An approval written in the file does not count here. " + how_to_approve(review, settings)
              + f"\nAfter the message run `{approve_command(review)}` as a command of its own.")
    else:
        print("Next step: `spec-check`, a review by the fresh agent ck-paths-spec-reviewer, then `spec-review`.")
    P.warn_hooks_off(root)
    return 0


def _feature(root: Path) -> tuple[dict, str] | None:
    state = P.load_state(root)
    if state.get("path") != "feature":
        print("no active feature task (run `start feature` first)", file=sys.stderr)
        return None
    p = root / state["file"]
    if not p.exists():
        print(f"spec file {state['file']} is missing", file=sys.stderr)
        return None
    text = p.read_text(encoding="utf-8")
    if unknown_format(text):
        print(unknown_format(text), file=sys.stderr)
        return None
    return state, text


def cmd_check(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    problems, docs = check(root, text, P.settings_from_ck(root))
    if problems:
        print("Spec not ready:\n" + "\n".join(f"- {x}" for x in problems) + (f"\n{OLD_FORMAT}" if old_format(text) else ""),
              file=sys.stderr)
        return 1
    print(f"Spec complete (hash {spec_hash(text)}). Domain documents: {', '.join(docs) or 'none'}. "
          "Next step: a review by the fresh agent ck-paths-spec-reviewer, then `spec-review`."
          + (f"\n{OLD_FORMAT}" if old_format(text) else ""))
    return 0


def cmd_review(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    if state.get("approved"):
        print("the spec is already approved; after a change commit it and run "
              f"`{resume_command(state['file'])} --replace`, then ask for a review and an approval", file=sys.stderr)
        return 1
    problems, _ = check(root, text, P.settings_from_ck(root))
    if problems:
        print("First `spec-check`: " + "; ".join(problems[:3]), file=sys.stderr)
        return 1
    notes = (args.notes or "").strip()
    if args.verdict == "conflict" and not notes:
        print("with conflict pass --notes: which rule and which document", file=sys.stderr)
        return 2
    h, at = spec_hash(text), P.now()
    conflicts = set(state.get("conflicts") or [])
    if (state.get("review") or {}).get("verdict") == "conflict":
        conflicts.add(state["review"]["hash"])               # also a review restored by `resume`
    if args.verdict == "ok" and h in conflicts:
        print("the review of this version reported a conflict with the domain; `ok` for the same content does not take it "
              "back. Fix the spec and ask for a new review, or leave the decision to the human.", file=sys.stderr)
        return 1
    status = "reviewed" if args.verdict == "ok" else "conflict"
    review = {"verdict": args.verdict, "hash": h, "notes": notes, "at": at}
    state.update({"status": status, "review": review,
                  "conflicts": sorted(conflicts | ({h} if status == "conflict" else set()))})
    P.save_state(root, state)
    if not old_format(text):
        notes = re.sub(r"^(?= {0,3}(?:#|```|~~~))", "    ", notes, flags=re.M)      # not a heading or a block of the spec
    body = f"{at}, verdict **{args.verdict}**, hash `{h}`\n\n{notes or NO_COMMENTS}"
    text = P.set_status(put(text, "Spec review", body), status)
    P.write_text(root / state["file"], text)
    P.event(root, "spec-review", labels={"path": "feature", "task": state["file"]}, verdict=args.verdict)
    if status == "conflict":
        print("Saved a conflict between the spec and the domain. End the turn: the human decides (fix the spec, or "
              "approve it despite the conflict).")
    else:
        print("Review saved. End the turn: the spec and the plan are approved by the human.")
    if before_approval(root, text):
        print(before_approval(root, text) + "\n")
    print(how_to_approve(review, P.settings_from_ck(root)))
    return 0


def cmd_approve(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    h = spec_hash(text)
    chat = permission(root, "approve", state["file"], h, bool(args.despite_conflict))
    if not chat and without_permission(root):
        review = state.get("review") or {}
        print("the spec is approved by the human, not by the agent: this is the shell of an agent tool and there is no "
              "fresh permission from a message of the human. "
              + (how_to_approve(review, P.settings_from_ck(root)) if review.get("hash") == h
                 else "This version of the spec has no review yet."), file=sys.stderr)
        return 1
    problems, _ = check(root, text, P.settings_from_ck(root))
    if problems:
        print("Spec not ready:\n" + "\n".join(f"- {x}" for x in problems), file=sys.stderr)
        return 1
    review = state.get("review") or {}
    if review.get("hash") != h:
        print("no review of this version of the spec (the review covers other content or there was none)",
              file=sys.stderr)
        return 1
    if review.get("verdict") == "conflict" and not args.despite_conflict:
        print("the review reported a conflict with the domain: " + review.get("notes", "") + "\nFix the spec or "
              "approve it deliberately with --despite-conflict.", file=sys.stderr)
        return 1
    approved = {"hash": h, "at": P.now(), "despite_conflict": bool(args.despite_conflict)}
    who, fields = use_permission(root, chat)
    approved.update(fields)
    state.update({"status": "approved", "approved": approved})
    P.save_state(root, state)
    body = (f"{approved['at']}, {who}, hash `{h}`"
            + (" (despite the conflict with the domain)" if args.despite_conflict else "")
            + "\n\nChanging the spec after approval requires a new review and approval.")
    text = P.set_status(put(text, "Approval", body), "approved")
    P.write_text(root / state["file"], text)
    P.event(root, "approve", labels={"path": "feature", "task": state["file"]},
            despite_conflict=bool(args.despite_conflict), where="conversation" if chat else "terminal")
    print(f"Approved ({h}). The agent will now write the handoff file (`handoff`); start the implementation in a new "
          "session.")
    return 0


def is_approved(state: dict, text: str) -> bool:
    """The approval covers the spec, also when the task was already finished."""
    return bool(state.get("approved")) and state["approved"].get("hash") == spec_hash(text)


def reread(root: Path, text: str) -> dict:
    """The state after commands that took a while, or {} when the spec or the task changed meanwhile."""
    state = P.load_state(root)
    same = state.get("path") == "feature" and read_spec(root / state["file"]) == text and is_approved(state, text)
    if not same:
        print("the spec file or the task changed while the tests were running: run the command again", file=sys.stderr)
    return state if same else {}


def versions(root: Path, state: dict, text: str, settings: dict) -> R.Versions:
    forms = [test_form(r["tests"][0]) for r in requirements(text)]
    return R.Versions(root, state["base"], settings, named=[f for form, f in forms if form in ("fails", "passes")],
                      inside=[f for form, f in forms if form == "inside"])


def refuse(why: str, code: int = 1) -> int:
    print(why, file=sys.stderr)
    return code


def for_requirement(root: Path, n: int, what: str) -> tuple[dict, str, dict] | int:
    """(state, spec, requirement) for `test` and `break`, or the exit code of a refusal."""
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    if old_format(text):
        return refuse(f"{OLD_FORMAT} No {what} has to be saved: implement the spec, then `finish`.")
    if not is_approved(state, text):
        return refuse(f"the spec is not approved in this version: a {what} is saved only after the approval")
    found = {r["n"]: r for r in requirements(text)}
    if n not in found:
        return refuse(f"no requirement {n} in the spec (there are: {numbered(found)})")
    form, how = test_form(found[n]["tests"][0])
    if form == "manual":
        return refuse(f"requirement {n} is checked by the human ({how}): there is no {what} to save")
    return state, text, found[n]


def save_record(root: Path, text: str, rec: dict) -> bool:
    """Writes the record and its fingerprint. A finished task is open again, because its proof is another one now."""
    state = reread(root, text)
    if not state:
        return False
    n = rec["requirement"]
    records = {**read_records(text)[0], n: rec}
    new = with_records(text, [records[k] for k in sorted(records)])
    if read_records(new)[0].get(n) != rec:
        refuse("the record cannot be saved: the section `## Tests` has to be after the section Approval and outside a "
               "code block. Correct the end of the spec file and run the command again")
        return False
    P.write_text(root / state["file"], new)
    state["tests"] = {**(state.get("tests") or {}), str(n): fingerprint(rec)}
    P.save_state(root, state)
    if state["status"] in P.FINISHED:
        P.reopen(root, state)
    return True


def missing_file(v: R.Versions, file: str) -> str:
    """The proof is about the file that the human saw in the spec."""
    return "" if any(R.named(f, [file]) for f in v.files) else \
        f"the file `{file}` from the line `Test:` is not in the final version"


def record_problem(rec: dict | None, r: dict, prints: dict) -> str:
    """Why the saved record of this requirement does not count."""
    if not rec:
        return "no saved test"
    if rec.get("text") != r["text"]:
        return "the test was saved for another text of the requirement: save it again"
    if prints.get(str(r["n"])) != fingerprint(rec):
        return "the record was edited after it was saved: save the test and the break again"
    return ""


def not_final(code: int, out: str) -> str:
    """Why the run on the final version is not a pass, or an empty text."""
    wrong = P.failing_run(code, out, "")
    if wrong == "passes":
        return ""
    return (P.why_wrong(wrong) if wrong else f"the test does not pass on the final version (exit code {code}). When it "
                                             f"passes outside the copy: {R.OUTSIDE}") + f"\n{P.excerpt(out)}"


def not_old(form: str, expect: str | None, wrong: str, out: str) -> str:
    """Why the run on the old version is not the expected one, or an empty text."""
    if not wrong:
        return ""
    if wrong == "passes":
        why = (f"the test passes on the old version, so it does not show the change. Fix the test. {R.OUTSIDE} If the "
               "behavior was there before the change, the spec is wrong: tell the human")
    elif wrong == "fails":
        why = ("the spec says that the test passes before the change, so it has to pass on the old version. Fix the test, "
               "or tell the human that the spec is wrong")
    else:
        why = "on the old version: " + P.why_wrong(wrong, expect or "")
    return f"{why}\n{P.excerpt(out)}"


def not_broken(brk: dict, wrong: str, out: str) -> str:
    """Why the run with the break is not a noticed break, or an empty text."""
    if not wrong:
        return ""
    if wrong == "passes":
        why = ("the break was not noticed: this test does not check its requirement, or the break is beside the point. "
               f"{R.OUTSIDE}")
    else:
        why = "with the break: " + P.why_wrong(wrong, brk["expect"])
    if wrong == "load":
        why += (". Use a break after which the code still loads and gives a wrong result; `--load` is only for a "
                "requirement about loading itself")
    return f"{why}\n{P.excerpt(out)}"


def with_files(records: dict[int, dict]) -> list[str]:
    """Files given with `--with` for any requirement: no break may touch them."""
    return [f for rec in records.values() for f in rec.get("with", [])]


def run_broken(v: R.Versions, tree: str, cmd: str, brk: dict, passing: str) -> tuple[int, str]:
    """(exit code, why the break does not count)."""
    code, out = v.run(tree, cmd)
    return code, not_broken(brk, P.failing_run(code, out, brk["expect"], passing, bool(brk.get("load"))), out)


def cmd_test(args, root: Path) -> int:
    """Saves the test of a requirement. On the old version it fails for the given reason, or passes when the spec says so;
    tests inside a code file have no old version, so they only have to pass on the final one."""
    got = for_requirement(root, args.requirement, "test")
    if isinstance(got, int):
        return got
    state, text, r = got
    n, (form, file) = r["n"], test_form(r["tests"][0])
    if not args.cmd.strip():
        return refuse("pass --cmd: the command that runs the test", 2)
    if form != "fails" and args.expect is not None:
        return refuse(f"the test of requirement {n} has the form `{FORMS[form]}`: leave --expect out", 2)
    if form == "fails" and not (args.expect or "").strip():
        return refuse("pass --expect: a message fragment that shows the test fails for the right reason", 2)
    if form == "inside" and args.extra:
        return refuse("--with adds a file to the old version, and tests inside the code have no run there", 2)
    at = P.now()
    v = versions(root, state, text, P.settings_from_ck(root))
    extra = [P.relative(root, f, str(Path.cwd())) for f in args.extra]
    unknown = [f for f, rel in zip(args.extra, extra) if rel not in v.files]
    if unknown:
        return refuse(f"--with: not a file of the final version: {', '.join(unknown)}")
    if missing_file(v, file):
        return refuse(missing_file(v, file))
    if form == "inside":
        (code, out), files = v.run(v.final, args.cmd), ""
        why = not_final(code, out)
    else:
        code, out, wrong, files = v.on_old(args.cmd, args.expect, [file], extra)
        why = not_old(form, args.expect, wrong, out)
    if why:
        return refuse(f"The test of requirement {n} is not saved: {why}")
    name = re.split(r"[/\\]", file)[-1]
    name = name.rsplit(".", 1)[0] or name
    note = "" if name in args.cmd else f"the command does not contain `{name}`, the name of the test file"
    rec = {"requirement": n, "text": r["text"], "cmd": args.cmd, "expect": args.expect, "code": code, "files": files,
           "with": sorted(set(extra)), "note": note, "at": at}
    if not save_record(root, text, rec):
        return 1
    P.event(root, "test", labels={"path": "feature", "task": state["file"]}, requirement=n)
    print(f"Saved in {state['file']}: the test of requirement {n} " + {
        "fails": "fails on the old version for the given reason.", "passes": "passes on the old version.",
        "inside": "passes on the final version; it has no run on the old one."}[form]
        + (" Only its own test file was added to the old version: with all test files the run ended in another way."
           if files == "only its own" else "")
        + " Next: the code of this requirement, then `break`." + (f"\nNote: {note}." if note else ""))
    return 0


def read_patch(root: Path, name: str) -> tuple[bytes, str]:
    """(the diff, the file it came from relative to the repo or an empty text)."""
    if name == "-":
        return sys.stdin.buffer.read(), ""
    return Path(name).read_bytes(), P.relative(root, name, str(Path.cwd())) or ""


def cmd_break(args, root: Path) -> int:
    """Saves a small change of the code after which the test of the requirement fails, checked in a copy."""
    got = for_requirement(root, args.requirement, "break")
    if isinstance(got, int):
        return got
    state, text, r = got
    records = read_records(text)[0]
    n, rec = r["n"], records.get(r["n"])
    why = record_problem(rec, r, state.get("tests") or {})
    if why:
        return refuse(f"requirement {n}: {why}. {HOW_RECORD}")
    if not args.expect.strip():
        return refuse("pass --expect: a message fragment that shows that the test notices the break", 2)
    try:
        data, file = read_patch(root, args.patch)
    except OSError as e:
        return refuse(f"cannot read the diff: {e}")
    v = versions(root, state, text, P.settings_from_ck(root))
    if file in v.files:
        return refuse(f"{file} is inside the repo, so it would be a part of the change. Keep the diff outside the repo or "
                      "give it on the input (`--patch -`)")
    brk = {"patch": data.decode("utf-8", "surrogateescape"), "expect": args.expect, "at": P.now(),
           **({"load": True} if args.load else {})}
    tree = v.broken(brk["patch"], with_files(records))       # what is wrong with the diff itself, before any run
    code, out = v.run(v.final, rec["cmd"])
    why = not_final(code, out)
    if not why:
        brk["code"], why = run_broken(v, tree, rec["cmd"], brk, out)
    if why:
        return refuse(f"The break of requirement {n} is not saved: {why}")
    if not save_record(root, text, {**{k: x for k, x in rec.items() if k != "result"}, "break": brk}):
        return 1
    P.event(root, "break", labels={"path": "feature", "task": state["file"]}, requirement=n)
    print(f"Saved in {state['file']}: the test of requirement {n} notices the break.")
    return 0


def prove(v: R.Versions, text: str, prints: dict) -> list[dict] | None:
    """The whole proof of every requirement, made now: the records for the section Tests, or None after a refusal."""
    records, bad = read_records(text)
    out, wrong, commands = [], {}, {}
    todo = []
    for r in requirements(text):
        n, (form, what) = r["n"], test_form(r["tests"][0])
        rec = records.get(n)
        if form == "manual":
            out.append({"requirement": n, "manual": what})
            continue
        why = record_problem(rec, r, prints) or missing_file(v, what)
        if not why and not rec.get("break"):
            why = "no break, so nothing shows that the test checks this requirement"
        if not why:
            try:
                tree = v.broken(rec["break"]["patch"], with_files(records))
            except R.ProofError as e:
                why = f"{e}. After a change of the code save a new one with `break`"
        if why:
            wrong[n] = why
        else:
            todo.append((n, form, what, rec, tree))
            commands.setdefault(rec["cmd"], []).append(n)
    if not wrong:
        for cmd, ns in commands.items():
            print(f"Running the test of requirement{'s' if len(ns) > 1 else ''} {numbered(ns)}: {shown(cmd)}", flush=True)
        for n, form, what, rec, tree in todo:
            result: dict = {}
            result["final"], passing = v.run(v.final, rec["cmd"])
            why = not_final(result["final"], passing)
            if not why and form != "inside":
                result["old"], output, bad_run, result["files"] = v.on_old(rec["cmd"], rec["expect"], [what], rec["with"],
                                                                           passing)
                why = not_old(form, rec["expect"], bad_run, output)
            if not why:
                result["break"], why = run_broken(v, tree, rec["cmd"], rec["break"], passing)
            if why:
                wrong[n] = why
            out.append({**rec, "result": result})
    if wrong:
        refuse("The feature is not finished. Requirements without a proof:\n"
               + "\n".join(f"- {n}: {why}" for n, why in sorted(wrong.items()))
               + (f"\n- lines of the section Tests that cannot be read: {len(bad)}" if bad else "") + f"\n{HOW_RECORD}")
        return None
    return [{**rec, "result": {**rec.get("result", {}), "tree": v.final, "at": P.now()}} for rec in
            sorted(out, key=lambda rec: rec["requirement"])]


def cmd_finish(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    if any(x is not None for x in (args.cmd, args.expect, args.unproven)):
        return refuse("--cmd, --expect and --unproven are for a quick change: a feature is proven by `test` and `break`", 2)
    if not is_approved(state, text):
        return refuse("the spec is not approved in this version")
    import report
    settings = P.settings_from_ck(root)
    counts, _ = P.changes(root, state["base"])
    if not P.code_files(counts, settings):
        return refuse("no code changes against the base")
    if state["status"] in P.FINISHED:
        P.reopen(root, state)                        # until the new proof is made, the old one does not count
        text = read_spec(root / state["file"]) or ""
    contracts, note = contract_files(counts, settings), ""
    if contracts and any(contract_gaps(sections(text))):
        names = ", ".join(f"`{f}`" for f in contracts)
        note = (f"{CONTRACT_NOTE} the implementation changed a contract ({names}), but the approved spec "
                "has no section Contract with all its points, so it does not say how the change behaves for its consumers.")
    parts, more = [], [report.flat(note)] if note else []
    if old_format(text):
        tree, status, manual, records = R.final_tree(root, state["base"], settings), P.UNPROVEN, [], None
        why = "the spec is in the old format, so no test was saved and nothing was run"
        text = put(text, "Proof", f"{P.UNPROVEN[0].upper()}{P.UNPROVEN[1:]}, because {why}. {OLD_NOT_RUN}")
        message = f"Implementation finished, but not proven. Tell the human: {P.UNPROVEN}, because {why}. {OLD_NOT_RUN}"
        old = {"result": R.NOT_RUN, "reason": "the spec is in the old format"}
        said = ask_at_the_end(root, state, settings, status, old)
        if R.final_tree(root, state["base"], settings) != tree:
            return refuse("the files changed while the other modules answered: run `finish` again")
        more += [*report.not_proven(why), OLD_FORMAT]
    else:
        v = versions(root, state, text, settings)
        records = prove(v, text, state.get("tests") or {})
        old = old_tests(root, state, changed_tests(text)[0]) if records is not None else {}
        manual = [rec for rec in records or [] if "manual" in rec]
        said = ask_at_the_end(root, state, settings, "done", old, manual) if records is not None else []
        state = reread(root, text) if records is not None else {}
        if not state:
            return 1
        tree = v.final
        if R.final_tree(root, state["base"], settings) != tree:
            return refuse("the files changed while the tests were running: run `finish` again")
        if note:
            print(f"Tell the human. {note}")
        print(side_by_side(text, records) + "\n")
        print(old_report(old) + "\n")
        text = with_old_tests(with_records(text, records, note), old)
        saved = {rec["requirement"]: rec for rec in records}
        parts = [report.requirement(r, test_form(r["tests"][0])[0], saved[r["n"]]) for r in requirements(text)]
        status = "done"
        message = "Implementation finished: every requirement has its proof."
    text, ask = close(root, state, text, settings, status, tree, old, manual, parts, more, said)
    P.event(root, "finish", labels={"path": "feature", "task": state["file"]}, status=state["status"])
    print(report.printed(root, state))
    print(f"{ask or message} Add {state['file']} to the commit; then /ck:review.")
    return 0


# ---------------------------------------------------------------- old tests, the end of a proof


def old_tests(root: Path, state: dict, approved=()) -> dict:
    """The run of the old tests on the new code: its result, and the three lists for the review."""
    v = R.OldTests(root, state["base"], [state["file"], handoff_file(state)], approved)
    old = v.result()
    if old["result"] == R.NOT_RUN:
        return old
    removed = v.removed()
    names = {f for a in v.approved for f in (a["file"], a["new"])}
    lists = {"tests": [f for f in v.changed if f not in names and (old["result"] != R.HOLD or removed.get(f, 0) != 0 or f not in v.files)],
             "switches": sorted({*v.switches, *filter(v.is_switch, v.changed)})}
    out = {k: [f + counted(removed.get(f, 0)) for f in fs] for k, fs in lists.items()}
    out["approved"] = [changed_line(a) + (counted(v.gone(a, removed)) if a["form"] != "new" else "") for a in v.approved]
    out["not approved"] = [changed_line(a) for a in v.not_approved]
    return {**old, "lists": out}


def counted(n: int | None) -> str:
    return "" if n is None else f" ({n} removed line{'' if n == 1 else 's'})"


LISTS = {"switches": "Files that a test runner loads by itself, so they can switch old tests off in the final version",
         "approved": "Files approved in the spec: the human approved the reason, not the content",
         "not approved": "Lines of `Changed tests` that do not count, because the final state of the file is another one"}


def contract_files(counts: dict[str, int], settings: dict) -> list[str]:
    return sorted(f for f in counts if P.contract_file(f, settings) and not P.is_task_file(f, settings))


def judged(old: dict) -> list[tuple[str, list[str]]]:
    """The files that the human or the reviewer has to judge: (what they are, files)."""
    titles = {"tests": "Changed old tests whose old content still passes: the change was not needed, or the test got weaker"
              if old["result"] == R.HOLD else "Changed old tests", **LISTS}
    return [(titles[k], old["lists"][k]) for k in titles if (old.get("lists") or {}).get(k)]


def old_lists(old: dict) -> str:
    return "".join(f"\n  {title}:" + "".join(f"\n    - {shown(f)}" for f in files) for title, files in judged(old))


def old_report(old: dict) -> str:
    """What ran, how it ended and what a program cannot judge."""
    if old["result"] == R.NOT_RUN:
        return f"Old tests on the new code: {old['result']}, because {old['reason']}."
    out = f"Old tests on the new code: {old['result']}, because {old['reason']}."
    if old["command"]:
        out += f"\n  command: {shown(old['command'])}"
    if old["output"]:
        out += "\n  output: " + shown("\n" + old["output"].expandtabs(4).strip("\n"))
    if old["result"] == R.CANNOT_TELL:
        out += f"\n  The command and the limit are the settings `paths.proof.oldTests` and `{R.OldTests.LIMIT}`; {R.NEXT_TASK}."
    lists = old_lists(old)
    return out + ("\n  For the human and the reviewer, each of these files has to be judged:" + lists.replace("\n", "\n  ")
                  if lists else "")


def with_old_tests(text: str, old: dict) -> str:
    """The task file with one line of JSON about the old tests, in a section of its own before the records of the proof."""
    rec = {k: old[k] for k in ("files", "command", "result", "reason")}
    line = json.dumps(rec, ensure_ascii=False)
    body = f"```json\n{line if line.isprintable() else json.dumps(rec)}\n```"
    two = [h for h in headings(text) if h[0] == 2]
    at = max((i for i, h in enumerate(two) if h[1] == "Tests"), default=None)
    if at is None:
        return put(text, OLD_TESTS, body)
    start = two[at - 1][2] if at and two[at - 1][1] == OLD_TESTS else two[at][2]
    return f"{text[:start]}{P.section(OLD_TESTS, body)}\n{text[two[at][2]:]}"


def in_doubt(old: dict) -> bool:
    return old["result"] not in (R.HOLD, R.NOT_RUN)


def ask_at_the_end(root: Path, state: dict, settings: dict, status: str, old: dict, manual=()) -> list[dict]:
    """What other modules say in the phase `finish`, with the status that `close` will give. Called before the last comparison
    of the files, so a script that changes one makes the proof invalid."""
    files = sorted(f for f in P.changes(root, state["base"])[0] if not P.is_task_file(f, settings))
    return P.ask(root, "finish", {**state, "status": P.TO_CHECK if in_doubt(old) or manual else status}, files=files)


def close(root: Path, state: dict, text: str | None, settings: dict, status: str, tree: str, old: dict, manual=(),
          parts=(), more=(), said=()) -> tuple[str, str]:
    """Saves the task with the status that the proof gave. When the human has something to confirm, the status is `to check`
    until then: (the text of the task file, what the human has to do or an empty text). `text` None: there is no task file. `parts` and `more`
    are what the report says about the proof (report.py), `said` the answers of other modules."""
    import report
    at, ask = P.now(), ""
    approvals = load_approvals(root) or {}
    if approvals.pop("permission", None):
        save_approvals(root, approvals)                                      # it was given before this proof
    state.pop("check", None)
    state.update({"status": status, "verified" if state["path"] == "bug" else "done": at, "proof": {"tree": tree, "at": at}})
    doubt = in_doubt(old)
    if doubt or manual:
        state["status"] = P.TO_CHECK
        state["check"] = {"status": status, "result": old["result"], "files": old["files"]}
        state["check"]["hash"] = check_hash(state, text, tree)
        if text is not None:
            state["check"]["records"] = report.records_hash(text)
        ask = ("The proof of the task itself is made. " if status != P.UNPROVEN else "") + "The human has to check:\n" + "\n".join(
            [f"- {rec['requirement']}: {shown(rec['manual'])}" for rec in manual]
            + ([f"- the old tests on the new code: {old['result']}, because {old['reason']}."
                + (f"\n  Command: {shown(old['command'])}" if old["command"] else "") + old_lists(old)] if doubt else []))
        ask += f"\nUntil then the status is `{P.TO_CHECK}`, not `{status}`. {how_to_confirm(state, settings)}\n"
        text = put(text, CHECKED, waiting(state))
    elif text and section_at(text, CHECKED):
        text = put(text, CHECKED, "(nothing to confirm in this version)")
    report.save(state, text, list(parts), old, list(more), list(said))
    P.save_state(root, state)
    if text is not None:
        P.write_text(root / state["file"], report.with_section(P.set_status(text, state["status"]), state))
    return text, ask


def task_text(path: str, text: str) -> str:
    """The hash of what the task says: a feature spec as in the approval, else the title and the text before the records."""
    if path == "feature":
        return spec_hash(text)
    body = TASK_TEXT[path].search(text)
    said = [header(text).get("title", ""), *(ln.rstrip() for ln in (body.group(1) if body else "").strip().split("\n"))]
    return hashlib.sha256(json.dumps(said).encode("utf-8")).hexdigest()


def check_hash(state: dict, text: str, tree: str) -> str:
    """What the human confirms: this task, this final version and this result of the old tests."""
    what = [task_text(state["path"], text), tree, state["check"].get("result"), state["check"].get("files")]
    return hashlib.sha256(json.dumps(what).encode("utf-8")).hexdigest()[:16]


def checked_message(state: dict) -> str:
    return f"checked {state['check']['hash']}"


def waiting(state: dict) -> str:
    return f"(waits for the human: `{checked_message(state)}`)"


def how_to_confirm(state: dict, settings: dict, host: str = "claude") -> str:
    command = f"`python {P.SELF} checked` in the human's own terminal"
    if not in_chat(settings) or host != "claude":
        return f"After checking: {command}."
    return ("After checking, the human sends this as a message of its own in the conversation (Claude Code):\n\n"
            f"{checked_message(state)}\n\nThe other way: {command}.")


def cmd_checked(args, root: Path) -> int:
    """The human confirms the requirements that are checked by hand and a result of the old tests other than `hold`."""
    state = P.load_state(root)
    settings = P.settings_from_ck(root)
    again = "`verify`" if state.get("path") == "bug" else "`finish`"
    if state.get("status") != P.TO_CHECK or not state.get("check"):
        return refuse(f"nothing waits for a confirmation (status {state.get('status')}): first {again}")
    check, text = state["check"], read_spec(root / state["file"])
    if text is None or unknown_format(text):
        return refuse(unknown_format(text) if text else f"the task file {state['file']} cannot be read")
    if "result" not in check:
        return refuse(f"the proof was made by an older version of module-paths: run {again} again; the human then gets a new message")
    if state["path"] == "feature" and not is_approved(state, text) \
            or check_hash(state, text, R.final_tree(root, state["base"], settings)) != check["hash"]:
        return refuse(f"the text of the task or the files changed after {again}, so this confirmation would be for something else. "
                      f"Run {again} again; the human then gets a new message")
    waits = section_at(text, CHECKED)                             # written by the proof itself, with the hash of this proof
    import report
    if not waits or text[slice(*waits)].strip() != waiting(state) \
            or check.get("records", report.records_hash(text)) != report.records_hash(text):       # the end of a turn wrote only the line
        return refuse(f"the task file {state['file']} has no result of the last proof, for example because an older version was "
                      f"restored. Run {again} again: it makes the proof or says what is missing; the human then gets a new message")
    chat = permission(root, "checked", state["file"], check["hash"])
    if not chat and without_permission(root):
        return refuse("this check is confirmed by the human, not by the agent: this is the shell of an agent tool and "
                      f"there is no fresh permission from a message of the human. {how_to_confirm(state, settings)}")
    who, fields = use_permission(root, chat)
    at, status = P.now(), check["status"]
    check.update({"at": at, **fields})
    state.update({"status": status, "verified" if state["path"] == "bug" else "done": at})
    known = report.saved(state) is not None                        # False: the proof is of a version without the report
    P.save_state(root, state)
    by_hand = [r["n"] for r in requirements(text) if test_form(r["tests"][0])[0] == "manual"] if state["path"] == "feature" else []
    what = ([f"Requirements: {numbered(by_hand)}"] if by_hand else []) \
        + ([f"The old tests on the new code: {check['result']}"] if check["result"] not in (R.HOLD, R.NOT_RUN) else [])
    text = put(text, CHECKED, f"{at}, {who}, hash `{check['hash']}`\n\n" + "\n".join(what))
    text = P.set_status(text, status)
    P.write_text(root / state["file"], report.with_section(text, state) if known and report.has_records(text)
                 else report.without_section(text))
    P.event(root, "checked", labels={"path": state["path"], "task": state["file"]}, where="conversation" if chat else "terminal",
            status=P.UNPROVEN if status == P.UNPROVEN else "done")
    if known:
        print(report.printed(root, state))
    print(f"Confirmed by the human ({check['hash']}), the status is `{status}`. Add {state['file']} to the commit.")
    return 0


# ---------------------------------------------------------------- hooks


def human_command(command: str) -> str:
    """Does the command call `approve` or `checked`, and which one: also with quotes, with the script in a variable
    (`$S approve`) or with the argument in one (`paths.py $A`, when the command has the word)."""
    found = HUMAN_CALL.search(command)
    if found:
        return found.group(1)
    if not re.search(r"\b(?:ssh|(?:ba|da|z)?sh|pwsh|powershell)\b[^\n|;&]*<<", command):
        command = HEREDOC.sub(r"\1", command)         # text for another program, e.g. a commit message
    bare = re.sub(r"[\"'\\]", "", command.replace("\\\n", " ")).replace("`", "$(")
    bare = REDIRECTION.sub(" ", bare)
    # a substitution counts as one word: `python $(cat name) approve`; the first form keeps what is inside it
    forms = [re.findall(r"\n|\S+", SEPARATOR.sub(r" \1 ", form)) for form in (bare, re.sub(r"\$\([^()]*\)", "$_", bare))]
    return next((name for name in ("approve", "checked") if re.search(rf"\b{name}\b", bare, re.I)
                 and any(_calls(words, name) for words in forms)), "")


def _calls(words: list[str], name: str) -> bool:
    def runs(i: int) -> bool:
        """Is the word the program of a command or the script of an interpreter?"""
        while i and re.match("-.", words[i - 1]):
            i -= 1
        before = words[i - 1].lstrip("$({") if i else ""
        return not before or bool(LAUNCHER.fullmatch(before) or PYTHON.fullmatch(re.split(r"[/\\]", before)[-1]))

    for i, word in enumerate(words[1:], 1):
        before = i - 1
        while before and re.match("-.", words[before]):
            before -= 1
        script = "paths.py" in words[before].lower()
        if re.match(rf"{name}(?![\w-])", word, re.I):
            if script or FILLED.search(words[before]) and runs(before):
                return True
        elif script and word[0] in "$%{" and runs(before):
            return True
    return False


def single_command(command: str, cwd: str) -> list[str] | None:
    """`approve` or `checked` with its options, when the whole command is only `python <this script> <command>`."""
    if SHELL_SYNTAX.search(command.strip()):
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if len(words) < 3 or words[2:] not in (["approve"], ["approve", "--despite-conflict"], ["checked"]) \
            or not PYTHON.fullmatch(re.split(r"[/\\]", words[0])[-1]):
        return None
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paths.py")
    same = os.path.normcase(os.path.realpath(os.path.join(cwd, words[1]))) == os.path.normcase(os.path.realpath(script))
    return words[2:] if same else None


def policy_unknown(root: Path) -> bool:
    """The organization's policy cannot be loaded, so it is not known whether it enforces `deny`."""
    try:
        from ck import config
        return any(i.kind == "org" for i in config.load(root).issues)
    except Exception:          # noqa: BLE001 - without the core: only the settings from `ck hook`
        return False


def human_command_blocked(data: dict, root: Path) -> dict:
    """The approval and the confirmation of a check by hand belong to the human: the agent may run `approve` or `checked`
    only right after the human's message `approve <hash>` or `checked <hash>`."""
    command = data.get("command") or ""
    name = human_command(command) if data.get("tool") == "shell" else ""
    if not name:
        return {}
    settings, host = data.get("settings") or {}, data.get("host") or ""     # no settings: they are damaged, so no approval
    state = P.load_state(root)
    wait = waits_for(name, root, state, settings, host)
    why = chat_refusal(data, root, state, wait, settings, host, command)
    if not why:
        return {}
    how = f" {wait['how']}" if wait.get("how") else ""
    if name == "checked":
        return {"block": True, "kind": "feature-checked",
                "reason": "this check is confirmed by the human, not by the agent: "
                f"{why}. End the turn and ask the human to check.{how}"}
    return {"block": True, "kind": "feature-approve", "reason": "the spec is approved by the human, not by the agent: "
                                     f"{why}. End the turn and ask for approval.{how}"}


def waits_for(name: str, root: Path, state: dict, settings: dict, host: str) -> dict:
    """What the human can decide now with this command: hash, exact message, the only form of the command, the times that the
    message has to be newer than. Without `hash`: nothing, and `none` says why."""
    if name == "checked":
        if state.get("status") != P.TO_CHECK or not state.get("check") or not state.get("proof"):
            return {"none": "nothing waits for a confirmation"}
        return {"hash": state["check"]["hash"], "message": checked_message(state), "words": ["checked"],
                "command": f"python {P.SELF} checked", "since": state["proof"].get("at"),
                "after": "the last `verify`" if state["path"] == "bug" else "the last `finish`",
                "how": how_to_confirm(state, settings, host)}
    if state.get("path") != "feature":
        state = {}
    text = (read_spec(root / state["file"]) if state else None) or ""
    review = state.get("review") or {}
    if review.get("hash") != spec_hash(text):
        return {"none": "there is no review of the current version of a feature spec"}
    conflict = review.get("verdict") == "conflict"
    return {"hash": review["hash"], "message": approve_message(review), "command": approve_command(review),
            "words": ["approve", *(["--despite-conflict"] if conflict else [])], "since": review.get("at"),
            "after": "the saved review", "how": how_to_approve(review, settings, host)}


def chat_refusal(data: dict, root: Path, state: dict, wait: dict, settings: dict, host: str, command: str) -> str:
    """Why the agent may not run the command; an empty text means that it may, and the permission is saved."""
    if host != "claude":
        return "this tool does not mark who wrote a message, so this decision stays in the human's terminal"
    if not in_chat(settings) or policy_unknown(root):
        return "the settings (paths.approve.inChat) leave this decision in the human's terminal"
    if not wait.get("hash"):
        return wait["none"]
    words = single_command(command, data.get("cwd") or str(root))
    if words is None:
        return f"after the human's message run only `{wait['command']}`, not a chain or another form"
    if words != wait["words"]:
        return f"now the command is `{wait['command']}`"
    rec, why = latest_message(data.get("transcript") or "")
    if why:
        return why
    if (typed_text(rec) or "").strip().lower() != wait["message"]:
        return "the latest message of the human is not exactly " + (
            "the approval of the current spec" if words[0] == "approve" else "the confirmation of the current version")
    sent = moment(rec.get("timestamp"))
    since = [moment(wait["since"]), *([moment(state["resumed"])] if state.get("resumed") else [])]
    if not sent or not all(since) or sent <= max(since):
        return f"the message of the human is not newer than {wait['after']} (or than `resume`)"
    message = rec.get("uuid")
    approvals = load_approvals(root)
    if not isinstance(message, str) or not message or approvals is None:
        return "it cannot be checked whether this message was already used"
    if message in approvals["used"]:
        return "this message was already used"
    session = re.sub(r"[^\w.-]", "_", data.get("session_id") or "")[:120] or "unknown"
    save_approvals(root, {**approvals, "permission": {
        "command": words[0], "file": state["file"], "hash": wait["hash"], "despite_conflict": len(words) > 1,
        "message": message, "session": session, "at": time.time()}})
    return ""


def current(root: Path, state: dict) -> tuple[bool, str]:
    """(approved in the current version, the reason if not)."""
    p = root / state["file"]
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return False, f"spec file {state['file']} is missing"
    approved = (state.get("approved") or {}).get("hash")
    if not approved:
        return False, "the spec is not approved by the human"
    if approved != spec_hash(text):
        return False, "the spec changed after approval: it needs a review and a new approval"
    return True, ""


def gate_base(root: Path, state: dict) -> str:
    """The commit the gate compares with: until the approval of a resumed task the commit at `resume`, so that work
    already committed is not a change before approval."""
    gate = state.get("gate")
    if gate and not current(root, state)[0] and P.git(root, "cat-file", "-e", f"{gate}^{{commit}}") is not None:
        return gate
    return state.get("base") or ""


def hook_pre(data: dict, root: Path, state: dict, settings: dict) -> dict:
    ok, why = current(root, state)
    if ok:
        return {}
    cwd = data.get("cwd") or str(root)
    bad = []
    for raw in data.get("paths") or []:
        rel = P.relative(root, raw, cwd)
        if rel is None or rel.startswith(".git/") or P.is_task_file(rel, settings):
            continue
        bad.append(rel)
    if bad:
        return {"block": True, "kind": "feature-gate", "reason": f"write to {', '.join(bad[:5])} before approval: {why}. In the spec "
                                         f"phase you change only the spec file {state['file']}."}
    return {}


def hook_stop(data: dict, root: Path, state: dict, settings: dict, counts: dict) -> dict:
    code = sorted(f for f in counts if not P.is_task_file(f, settings))
    ok, why = current(root, state)
    if code and not ok:
        return {"block": True, "kind": "feature-gate", "reason": f"changes outside the spec ({', '.join(code[:5])}), but {why}. Revert "
                                         "them: the implementation starts after approval, in a new session."}
    status, review = state.get("status"), state.get("review") or {}
    how = how_to_approve(review, settings, data.get("host") or "")
    text = read_spec(root / state["file"]) or ""
    if status in ("reviewed", "conflict") and spec_hash(text) != review["hash"]:
        how = "The spec changed after the review, so before the approval it needs a new one (`spec-review`)."
    if before_approval(root, text):
        how += "\n\n" + before_approval(root, text)
    if status == "conflict" and not P.acked(root, state, "feature:conflict:" + state["review"]["hash"]):
        return {"escalate": True, "kind": "feature-conflict", "reason": "the spec review reported a contradiction with the domain "
                f"documents: {state['review'].get('notes', '')}. The decision belongs to the human: fix the spec or "
                f"approve it deliberately. {how}"}
    if status == "reviewed" and not P.acked(root, state, "feature:approve:" + state["review"]["hash"]):
        return {"escalate": True, "kind": "feature-wait", "reason": f"the spec {state['file']} is ready and reviewed. "
                f"Show the human how to approve it (or fix it and ask for a new review). {how}"}
    base = state["base"]
    committed = [f for f in (P.git(root, "diff", "--name-only", f"{base}..HEAD") or "").splitlines() if f]
    if ok and committed and any(not P.is_task_file(f, settings) for f in committed) \
            and state["file"] not in committed:
        return {"block": True, "kind": "feature-artifacts", "reason": f"the commit with the implementation does not contain "
                                         f"the spec {state['file']}. Add it to the commit (it stays in the repo as "
                                         "a description of the change)."}

    return {}
