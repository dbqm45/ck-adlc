"""module-gates: lessons from repeated mistakes (ADR-0017), called by the agent in `/ck:lessons`.

    lessons.py list [--all] [--json]
    lessons.py propose <key> --kind project|harness --what "…" --change "…"
    lessons.py reject <key> --reason "…"
    lessons.py rule <slug> --text "…"
    lessons.py pr <slug> [--checked "…"]

The core finds the repeats in the local hook log (`ck.stats.repeats`); this script writes the lesson file, the rule in
`AGENTS.md` and the text of the pull request. It sends nothing and calls no model. Log content is data: only the key,
which is cleaned, leaves the log. Every text that goes to the repo or to a pull request passes `check`.
Exit codes: 0 OK, 1 refused, 2 usage error.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scope  # noqa: E402

AGENTS = "AGENTS.md"
HEADING = "## Lessons"
RULE_CHARS = 200
SLUG = re.compile(r"[\w-]+")
MARKER = re.compile(r"ck-(adlc|project):(begin|end)|<!--|-->", re.I)
CK_ADLC = ("src/ck/modhooks.py", "modules/module-gates/ck-module.json")      # files that only the ck-adlc repo has
SOURCES = {"gate": "a gate already stops it, so a new rule adds little; the cause may be the harness",
           "review": "found in review, no gate stops it"}


class Refused(Exception):
    """The command writes nothing; the message says why."""


def check(name: str, text: str) -> str:
    """The one way of a text to the repo or to a pull request: one line, no probable secret, no ck block markers."""
    from ck import secrets

    text = text.strip()
    if not text:
        raise Refused(f"{name}: empty")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in text):
        raise Refused(f"{name}: must be one line, without line breaks and control characters")
    if MARKER.search(text):
        raise Refused(f"{name}: must not contain ck block markers or HTML comments")
    if secrets.scan_text("lesson.md", text):
        raise Refused(f"{name}: contains a probable secret")
    return text


def slug_of(kind: str, subject: str, key: str) -> str:
    """A readable file name; the hash keeps apart keys that differ only in characters it drops."""
    name = re.sub(r"[^a-z0-9]+", "-", f"{kind}-{subject}".lower()).strip("-")[:40].strip("-")
    return f"{name}-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:6]}"


def branch_slug(lesson: dict) -> str:
    return Path(lesson["file"]).stem


# ---------------------------------------------------------------- lesson file


def render(lesson: dict) -> str:
    rows = [("Key", f"`{lesson['key']}`")]
    rows += [(k, str(lesson[k.lower()])) for k in ("Kind", "Status", "Count", "First", "Last", "Date", "What", "Change",
                                                   "Reason") if lesson.get(k.lower())]
    out = [f"# Lesson: {branch_slug(lesson)}", ""] + [f"- {k}: {check(k.lower(), v)}" for k, v in rows]
    if lesson.get("history"):
        out += ["", "## History", ""] + [f"- {check('history', h)}" for h in lesson["history"]]
    return "\n".join(out) + "\n"


def next_date(old: str) -> str:
    """The time of the decision; always later than the previous version, because it tells the versions apart."""
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    if old:
        now = max(now, dt.datetime.fromisoformat(old) + dt.timedelta(seconds=1))
    return now.isoformat()


def save(root: Path, lesson: dict) -> None:
    """The lesson file, and the decision in the git directory (it holds on every branch of this checkout)."""
    from ck import fsutil, repo, stats

    text = render(lesson)
    path = root / lesson["file"]
    if not fsutil.inside(root, path):
        raise Refused(f"{lesson['file']} points outside the repo")
    if path.exists():
        try:
            broken = stats.parse_lesson(path.read_text(encoding="utf-8-sig")) is None
        except (OSError, UnicodeDecodeError):
            broken = True
        if broken:
            raise Refused(f"{lesson['file']} exists and is damaged; a human fixes or deletes it first")
    store = repo.git_path(root, stats.DECISIONS)
    try:
        saved = json.loads(store.read_text(encoding="utf-8"))
    except FileNotFoundError:
        saved = {}
    except (OSError, ValueError):
        saved = None
    if not isinstance(saved, dict):
        raise Refused(f"{store} is damaged and holds earlier decisions; a human fixes or deletes it first")
    fsutil.write_bytes(path, text.encode("utf-8"))
    saved[lesson["key"]] = {k: v for k, v in lesson.items() if k != "main"}
    fsutil.write_json(store, saved)


def find(data: dict, key: str) -> tuple[dict | None, dict | None]:
    """(new repeat, lesson) for the key."""
    return (next((e for e in data["new"] if e["key"] == key), None),
            next((d for d in data["decided"] if d["key"] == key), None))


def by_slug(root: Path, slug: str) -> dict:
    from ck import stats

    if not SLUG.fullmatch(slug):
        raise Refused(f"invalid lesson name {slug!r}")
    rel = f"{stats.LESSONS}/{slug}.md"
    try:
        lesson = stats.parse_lesson((root / rel).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise Refused(f"no lesson file {rel} on this branch; first lessons.py propose") from None
    except (OSError, UnicodeDecodeError):
        lesson = None
    if lesson is None:
        raise Refused(f"{rel} is damaged; a human fixes it first")
    if lesson["status"] != "proposed":
        raise Refused(f"{rel}: the lesson is {lesson['status']}")
    return {**lesson, "file": rel}


# ---------------------------------------------------------------- commands


def cmd_list(args, root: Path) -> int:
    from ck import stats

    data = stats.repeats(root)
    decided = [{**d, "slug": branch_slug(d), "merged": bool(d["main"])} for d in data["decided"]] if args.all else []
    if args.json:
        print(json.dumps({"new": data["new"], "damaged": data["damaged"], **({"decided": decided} if args.all else {})},
                         ensure_ascii=False, indent=2))
        return 0
    if not data["new"]:
        print("No new repeated mistakes.")
    for e in data["new"]:
        print(f"{e['key']}\n  {e['count']} tasks, {e['first']} to {e['last']}; source: {e['source']} "
              f"({SOURCES[e['source']]})" + ("\n  the change did not help: repeated after its lesson was merged"
                                             if e["again"] else ""))
    for d in decided:
        state = "rejected" if d["status"] == "rejected" else "proposed, merged" if d["merged"] else "proposed, not merged"
        print(f"{d['key']}\n  {state} {d['date'][:10]}, {d['count']} tasks; {d['file']}")
    for rel in data["damaged"]:
        print(f"damaged lesson file, decides nothing: {rel}")
    return 0


def cmd_propose(args, root: Path) -> int:
    from ck import stats

    what, change, key = check("--what", args.what), check("--change", args.change), check("key", args.key)
    entry, old = find(stats.repeats(root), key)
    if entry is None:
        raise Refused(f"{key} is already {old['status']} ({old['file']})" if old else
                      f"{key} is not a new repeat (lessons.py list)")
    history = []
    if old:                                          # merged, and the mistake came back
        history = [*old["history"], f"{old['date'][:10]}, {old['count']} tasks: {old['what']} Change: {old['change']}"]
    file = old["file"] if old else f"{stats.LESSONS}/{slug_of(entry['kind'], entry['subject'], key)}.md"
    lesson = {"key": key, "kind": args.kind, "status": "proposed", "count": entry["count"], "first": entry["first"],
              "last": entry["last"], "date": next_date(old["date"] if old else ""), "what": what, "change": change,
              "history": history, "file": file}
    save(root, lesson)
    print(f"Lesson {'updated' if old else 'written'}: {file}\nBranch: ck/lesson-{branch_slug(lesson)}")
    return 0


def cmd_reject(args, root: Path) -> int:
    from ck import stats

    reason, key = check("--reason", args.reason), check("key", args.key)
    entry, old = find(stats.repeats(root), key)
    if old and old["status"] == "rejected":
        raise Refused(f"{key} is already rejected ({old['file']})")
    if not old and not entry:
        raise Refused(f"{key} is neither a repeat nor a lesson (lessons.py list --all)")
    lesson = dict(old) if old else {"file": f"{stats.LESSONS}/{slug_of(entry['kind'], entry['subject'], key)}.md"}
    lesson.update({k: entry[k] for k in ("count", "first", "last")} if entry else {})
    lesson.update(key=key, status="rejected", reason=reason, date=next_date(old["date"] if old else ""))
    save(root, lesson)
    print(f"Lesson rejected: {lesson['file']}")
    return 0


def add_rule(text: str, rule: str, eol: str) -> str:
    """AGENTS.md with one more line in `## Lessons`, outside the blocks written by ck; without the section it is added
    at the end. Everything else stays byte for byte."""
    from ck import blocks, facts

    spans = [s for s in (blocks.span(text, blocks.MD_BEGIN, blocks.MD_END),
                         blocks.span(text, facts.PROJECT_BEGIN, facts.PROJECT_END)) if s]
    lines, pos, start, end = text.splitlines(keepends=True), 0, None, None
    for i, line in enumerate(lines):
        inside = any(a <= pos < b for a, b in spans)
        pos += len(line)
        if start is None:
            start = i if not inside and line.strip() == HEADING else None
        elif inside or re.match(r"#{1,2} ", line):
            end = i
            break
    if start is None:
        gap = "" if not text else eol if text.endswith("\n") else eol + eol
        return f"{text}{gap}{HEADING}{eol}{eol}- {rule}{eol}"
    end = len(lines) if end is None else end
    last = max(i for i in range(start, end) if lines[i].strip())
    if f"- {rule}" in (ln.strip() for ln in lines[start:end]):
        raise Refused("the rule is already in AGENTS.md")
    if not lines[last].endswith(("\n", "\r")):
        lines[last] += eol
    lines[last + 1:last + 1] = ([eol] if last == start else []) + [f"- {rule}{eol}"]
    return "".join(lines)


def cmd_rule(args, root: Path) -> int:
    from ck import blocks, budget, config, fsutil, repo

    lesson = by_slug(root, args.slug)
    if lesson["kind"] != "project":
        raise Refused("a lesson about the harness changes the harness, not the project's AGENTS.md")
    rule = check("--text", args.text)
    if len(rule) > RULE_CHARS:
        raise Refused(f"the rule has {len(rule)} characters, the limit is {RULE_CHARS}")
    path = root / AGENTS
    if not path.is_file() or not repo.tracked(root, AGENTS):
        raise Refused("AGENTS.md is not in git (private mode or no file), so a rule would not reach the team")
    if not fsutil.inside(root, path):
        raise Refused("AGENTS.md points outside the repo")
    try:
        t = fsutil.read_text(path)
        new = add_rule(t.text, rule, t.eol)
    except (blocks.BlockError, fsutil.TextError) as e:
        raise Refused(f"AGENTS.md: {e}") from None
    limit = budget.settings(config.load(root).value("context.budget"))["rulesLines"]
    if budget.rules_lines(new) > limit:
        raise Refused(f"AGENTS.md would have {budget.rules_lines(new)} lines, the budget is {limit} "
                      "(context.budget.rulesLines); a human removes or shortens something first")
    fsutil.write_bytes(path, t.encode(new))
    print(f"Rule added to {AGENTS}, section {HEADING[3:]}.")
    return 0


def protections(root: Path) -> list[str]:
    """Paths whose change weakens or moves protections: the built-in ones (the default in the module's schema) always
    count, `gates.lessons.protections` only adds to them."""
    from ck import config

    schema = Path(__file__).resolve().parents[1] / "config.schema.json"
    built_in = json.loads(schema.read_text(encoding="utf-8"))["lessons.protections"]["default"]
    entry = config.load(root).entries.get("gates.lessons.protections")
    return built_in + [p for p in (entry.value if entry else None) or [] if p not in built_in]


def diff_files(root: Path) -> list[str]:
    """Files changed since the merge base with the main branch, with uncommitted and new ones. Not the tracked branch,
    as at the end of a turn: after a push of the lesson branch that diff would be empty."""
    from ck import stats

    base = (scope.git(root, "merge-base", "HEAD", stats.main_ref(root) or "main") or "").strip()
    changed = scope.git(root, "diff", "--name-only", "--no-renames", "-z", base) if base else None
    new = scope.git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if changed is None or new is None:
        raise Refused("cannot compare with the main branch (origin/HEAD, main, master); run git fetch")
    return sorted({f for f in (changed + new).split("\0") if f})


def cmd_pr(args, root: Path) -> int:
    lesson = by_slug(root, args.slug)
    harness = lesson["kind"] == "harness"
    if harness and not all((root / f).is_file() for f in CK_ADLC):
        raise Refused("this lesson is about the harness and this repo is not ck-adlc. Sending lessons to ck-adlc is "
                      "stage 2 and does not exist yet; nothing was sent")
    checked = check("--checked", args.checked) if args.checked else "Not described; see the checks of this pull request."
    touched = [f for f in diff_files(root) if scope.matches(f, protections(root))]
    body = []
    if touched:
        body += ["**Changes protections.** Review these files with particular care:", ""]
        names = [check("path", re.sub(r"[^\w./-]", "_", f)) for f in touched]
        body += [f"- `{n}`" for n in names] + [""]
    body += ["## What happens", "", check("what", lesson["what"]), "",
             "## How often", "", f"{lesson['count']} tasks, {lesson['first']} to {lesson['last']} "
             f"(`{check('key', lesson['key'])}`)."]
    if lesson["history"]:
        body += ["The earlier change did not help:", ""] + [f"- {check('history', h)}" for h in lesson["history"]]
    body += ["", "## Change", "", check("change", lesson["change"]), "", "## How it was checked", "", checked, "",
             f"Merging `{lesson['file']}` accepts the lesson. A human reviews and merges it."]
    print(f"{'fix' if harness else 'docs'}: lesson {args.slug}\n\n" + "\n".join(body))
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="lessons.py", description="lessons from repeated mistakes (module-gates)")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list", help="repeated mistakes without a decision")
    p.add_argument("--all", action="store_true", help="also the proposed and rejected ones")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("propose", help="write a lesson file")
    p.add_argument("key")
    p.add_argument("--kind", choices=["project", "harness"], required=True)
    p.add_argument("--what", required=True, help="what happens, in your own words")
    p.add_argument("--change", required=True, help="the change that should prevent it")
    p = sub.add_parser("reject", help="never list this mistake again")
    p.add_argument("key")
    p.add_argument("--reason", required=True)
    p = sub.add_parser("rule", help="add the rule of a project lesson to AGENTS.md")
    p.add_argument("slug")
    p.add_argument("--text", required=True, help=f"one line, up to {RULE_CHARS} characters")
    p = sub.add_parser("pr", help="print the title and body of the pull request")
    p.add_argument("slug")
    p.add_argument("--checked", default="", help="how the change was checked")
    args = ap.parse_args(argv)
    top = (scope.git(Path.cwd(), "rev-parse", "--show-toplevel") or "").strip()
    if not top:
        print("not in a git repo", file=sys.stderr)
        return 1
    stats = None
    if scope.load_core():
        from ck import stats
    if not hasattr(stats, "repeats"):
        print("this version of ck cannot find repeated mistakes; update it: ck update --self", file=sys.stderr)
        return 1
    try:
        return {"list": cmd_list, "propose": cmd_propose, "reject": cmd_reject, "rule": cmd_rule,
                "pr": cmd_pr}[args.command](args, Path(top))
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"error: {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
