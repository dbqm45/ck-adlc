"""module-paths: the feature path (action plan 4.1–4.3, ADR-0015, ADR-0018).

Intent (Problem / Outcome / Affected / Constraints / Open questions) → one specification file (SPEC) with
requirements, Unchanged rules with references to code or domain documents, and a plan → spec review by a fresh
agent → one spec+plan gate approved by the human (a message `approve <hash>` in the conversation, or `approve` in their
terminal) → a new session with the handoff file → implementation.

The approval applies to the content: a hash of the sections from Intent to Plan. Changing the spec after approval
invalidates it. In the conversation the `pre-tool` hook reads the session record: when the latest message of the human is
exactly the approval of the current spec, the hook saves a permission for one `approve`. `resume` restores a task from its
committed spec file on another machine; nothing in that file counts as an approval.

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
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P  # noqa: E402

SPEC_SECTIONS = ("Intent", "Requirements", "Unchanged", "Plan")
INTENT = ("Problem", "Outcome", "Affected", "Constraints", "Open questions")
REQUIRED = {"Problem", "Outcome", "Affected", "Requirements", "Unchanged", "Plan"}
PLACEHOLDER = "(fill in"
REF = re.compile(r"`([^`\s]+?)(?::\d+(?:-\d+)?|#[\w.-]+)?`")
ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+\S", re.M)
OPEN_Q = re.compile(r"^\s*[-*]\s+\[ \]\s+(.+)$", re.M)
FILLED = re.compile(r"[$%]|(?=.*[*?\[{]).*(?:/|\.py)")     # a word the shell fills in: variable, substitution, path pattern
APPROVE_CALL = re.compile(r"paths\.py['\"]?\s+approve\b")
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
NO_COMMENTS = "(no comments)"
DOMAIN_DEFAULT = ["DOMAIN.md", "DOMENA.md", "CONTEXT.md", "GLOSSARY.md", "docs/domena*.md", "docs/domain*.md",
                  "docs/domena/**/*.md", "docs/domain/**/*.md", "docs/glossary*.md", "docs/slownik*.md",
                  "docs/business-rules*.md", "docs/reguly*.md"]
EFFORT_DEFAULT = {"quick": "low", "bug": "medium", "feature.spec": "high", "feature.impl": "medium",
                  "review": "medium"}
HOSTS = ("claude", "codex", "gemini", "copilot")


# ---------------------------------------------------------------- specification file


def template(title: str, problem: str, outcome: str, affected: str, constraints: str, questions: str,
             base: str) -> str:
    qs = "\n".join(f"- [ ] {q.strip()}" for q in questions.split(";") if q.strip()) or "none"
    return (f"# Feature: {title}\n\nPath: feature\nStatus: spec\nBase: {base}\nStart: {P.now()}\n\n## Intent\n\n"
            f"### Problem\n\n{problem.strip()}\n\n### Outcome\n\n{outcome.strip()}\n\n"
            f"### Affected\n\n{affected.strip() or '(fill in: modules, files, users)'}\n\n"
            f"### Constraints\n\n{constraints.strip() or 'none'}\n\n### Open questions\n\n{qs}\n\n"
            "## Requirements\n\n(fill in: numbered requirements; each with an acceptance criterion that a test "
            "will check)\n\n"
            "## Unchanged\n\n(fill in: behaviors that must stay; each with a reference to code or a domain "
            "document in backticks, e.g. `src/prices.py:40` or `docs/domain.md#discounts`)\n\n"
            "## Plan\n\n(fill in: steps, files, tests; a small change per step)\n\n"
            "## Spec review\n\n(written by `paths.py spec-review` after a review by a fresh agent)\n\n"
            "## Approval\n\n(given by the human: the message `approve <hash>` in the conversation, or `paths.py approve` in "
            "their terminal)\n")


def header(text: str) -> dict[str, str]:
    """Header of a task file: `Path`, `Status`, `Base`, `Start` and the title with its kind (`Feature`, `Bug`, …)."""
    head = re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
    out = {m.group(1): m.group(2).strip() for m in re.finditer(r"^(Path|Status|Base|Start):[ \t]*(.*)$", head, re.M)}
    title = re.match(r"# (Feature|Bug|Quick change): (.+)", head)
    if title:
        out["kind"], out["title"] = title.group(1), title.group(2).strip()
    return out


def saved_review(text: str) -> dict:
    """The review written in the spec file, when it covers the current content."""
    m = REVIEW.search(text)
    if not m or m.group(3) != spec_hash(text):
        return {}
    notes = m.group(4).strip()
    return {"verdict": m.group(2), "hash": m.group(3), "notes": "" if notes == NO_COMMENTS else notes, "at": m.group(1)}


def sections(text: str) -> dict[str, str]:
    """`##` sections and `###` subsections (key: the title alone) with the content without the heading."""
    out: dict[str, str] = {}
    for m in re.finditer(r"^(#{2,3}) (.+?)\n(.*?)(?=^#{2,3} |\Z)", text, re.S | re.M):
        out.setdefault(m.group(2).strip(), m.group(3).strip())
    return out


def spec_hash(text: str) -> str:
    """Hash of the spec content: from `## Intent` to the review section, without trailing whitespace on lines."""
    start = text.find("## Intent")
    end = text.find("## Spec review")
    body = text[start if start >= 0 else 0:end if end > start else len(text)]
    norm = "\n".join(ln.rstrip() for ln in body.strip().splitlines())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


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
    s = sections(text)
    problems = []
    for name in ("Problem", "Outcome", "Affected", "Requirements", "Unchanged", "Plan"):
        body = s.get(name, "")
        if not body or body.startswith(PLACEHOLDER):
            problems.append(f"section {name} to fill in")
    if s.get("Requirements") and not s["Requirements"].startswith(PLACEHOLDER) and not ITEM.search(s["Requirements"]):
        problems.append("Requirements: a list of requirements (bullets or numbers), each with an acceptance criterion")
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


def handoff_text(root: Path, state: dict, settings: dict, note: str) -> tuple[str, str]:
    """(handoff file path, content) for the finished phase of the active task."""
    rel = re.sub(r"\.md$", "", state["file"]) + ".handoff.md"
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
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def permission(root: Path, file: str, h: str, despite: bool) -> dict:
    """The fresh permission from the hook for exactly this approval, or {}."""
    p = (load_approvals(root) or {}).get("permission")
    if not isinstance(p, dict) or not isinstance(p.get("at"), (int, float)) \
            or not 0 <= time.time() - p["at"] <= PERMISSION_SEC:
        return {}
    return p if (p.get("file"), p.get("hash"), p.get("despite_conflict")) == (file, h, despite) else {}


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
              "--affected, --constraints, --questions (questions separated by semicolons)", file=sys.stderr)
        return 2
    return "spec", template(args.title, args.problem, args.outcome, args.affected or "", args.constraints or "",
                            args.questions or "", head)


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
        if head.get("kind") == "Feature" and head.get("Path") == "feature" and head.get("Status") != "done":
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
    old = P.load_state(root)
    active = bool(old) and old.get("status") not in P.DONE
    if active and old.get("file") == rel and not args.replace:
        print(f"This task is already active here ({rel}, status {old.get('status')}); nothing to restore.")
        return 0
    if active and not args.replace:
        return refuse(f"active task {old['file']} ({old['path']}, status {old.get('status')}). Finish it or pass --replace")
    if head.get("Status") == "done":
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
    P.save_state(root, state)
    P.event(root, "resume", labels={"path": "feature", "task": rel}, status=status)
    counts, _ = P.changes(root, base)
    changed = sorted(f for f in counts if not P.is_task_file(f, settings))
    print(json.dumps({"path": "feature", "file": rel, "base": base[:12], "status": status}, ensure_ascii=False))
    print("Restored from the file, which anyone could have edited. Show the human what could not be checked:\n"
          "- review: " + (f"verdict {review['verdict']} for this version ({review['hash']})"
                          + (f", {review['notes']}" if review["notes"] else "") if review
                          else "none for this version of the spec") + "\n"
          f"- base: {base}\n"
          "- files other than task files changed since the base: "
          + ("".join(f"\n  - {f}" for f in changed) or "none"))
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
    return state, p.read_text(encoding="utf-8")


def cmd_check(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    problems, docs = check(root, text, P.settings_from_ck(root))
    if problems:
        print("Spec not ready:\n" + "\n".join(f"- {x}" for x in problems), file=sys.stderr)
        return 1
    print(f"Spec complete (hash {spec_hash(text)}). Domain documents: {', '.join(docs) or 'none'}. "
          "Next step: a review by the fresh agent ck-paths-spec-reviewer, then `spec-review`.")
    return 0


def cmd_review(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    if state.get("approved"):
        print("the spec is already approved; a change requires `start feature --replace`", file=sys.stderr)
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
    body = f"{at}, verdict **{args.verdict}**, hash `{h}`\n\n{notes or NO_COMMENTS}"
    text = P.set_status(P.replace_section(text, "Spec review", body), status)
    (root / state["file"]).write_text(text, encoding="utf-8")
    P.event(root, "spec-review", labels={"path": "feature", "task": state["file"]}, verdict=args.verdict)
    if status == "conflict":
        print("Saved a conflict between the spec and the domain. End the turn: the human decides (fix the spec, or "
              "approve it despite the conflict).")
    else:
        print("Review saved. End the turn: the spec and the plan are approved by the human.")
    print(how_to_approve(review, P.settings_from_ck(root)))
    return 0


def cmd_approve(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    h = spec_hash(text)
    chat = permission(root, state["file"], h, bool(args.despite_conflict))
    if not chat and "CLAUDECODE" in os.environ:
        review = state.get("review") or {}
        off = P.hooks_off(root)
        if "gates" in (off.get("off") or []):
            print("The approval is refused because the ck gates do not run in this session, so nothing here read the "
                  f"message of the human. Sending it again now does not help. First: {off['message']}. When the hooks "
                  "run, the human sends the approval again as the latest message.", file=sys.stderr)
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
    if chat:
        data = load_approvals(root) or {"used": []}
        save_approvals(root, {"used": [*data["used"], chat["message"]]})        # the permission is used up
        who = f"{IN_CHAT} (session {chat['session']})"
        approved.update({"by": IN_CHAT, "session": chat["session"], "message": chat["message"]})
    else:
        approved["by"] = who = (P.git(root, "config", "user.name") or "").strip() or "human"
    state.update({"status": "approved", "approved": approved})
    P.save_state(root, state)
    body = (f"{approved['at']}, {who}, hash `{h}`"
            + (" (despite the conflict with the domain)" if args.despite_conflict else "")
            + "\n\nChanging the spec after approval requires a new review and approval.")
    text = P.set_status(P.replace_section(text, "Approval", body), "approved")
    (root / state["file"]).write_text(text, encoding="utf-8")
    P.event(root, "approve", labels={"path": "feature", "task": state["file"]},
            despite_conflict=bool(args.despite_conflict), where="conversation" if chat else "terminal")
    print(f"Approved ({h}). The agent will now write the handoff file (`handoff`); start the implementation in a new "
          "session.")
    return 0


def cmd_finish(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    if state.get("status") != "approved" or (state.get("approved") or {}).get("hash") != spec_hash(text):
        print("the spec is not approved in this version", file=sys.stderr)
        return 1
    settings = P.settings_from_ck(root)
    counts, _ = P.changes(root, state["base"])
    if not P.code_files(counts, settings):
        print("no code changes against the base", file=sys.stderr)
        return 1
    state.update({"status": "done", "done": P.now()})
    P.save_state(root, state)
    (root / state["file"]).write_text(P.set_status(text, "done"), encoding="utf-8")
    P.event(root, "finish", labels={"path": "feature", "task": state["file"]})
    print(f"Implementation finished. Add {state['file']} to the commit; then /ck:review.")
    return 0


# ---------------------------------------------------------------- hooks


def is_approve(command: str) -> bool:
    """Does the command call `approve`: also with quotes, with the script in a variable (`$S approve`) or with the
    argument in one (`paths.py $A`, when the command has the word `approve`)."""
    if APPROVE_CALL.search(command):
        return True
    if not re.search(r"\b(?:ssh|(?:ba|da|z)?sh|pwsh|powershell)\b[^\n|;&]*<<", command):
        command = HEREDOC.sub(r"\1", command)         # text for another program, e.g. a commit message
    bare = re.sub(r"[\"'\\]", "", command.replace("\\\n", " ")).replace("`", "$(")
    bare = REDIRECTION.sub(" ", bare)
    mentioned = re.search(r"\bapprove\b", bare, re.I)
    # a substitution counts as one word: `python $(cat name) approve`; the first form keeps what is inside it
    return bool(mentioned) and any(_calls(re.findall(r"\n|\S+", SEPARATOR.sub(r" \1 ", form)))
                                   for form in (bare, re.sub(r"\$\([^()]*\)", "$_", bare)))


def _calls(words: list[str]) -> bool:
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
        if re.match(r"approve(?![\w-])", word, re.I):
            if script or FILLED.search(words[before]) and runs(before):
                return True
        elif script and word[0] in "$%{" and runs(before):
            return True
    return False


def single_approve(command: str, cwd: str) -> list[str] | None:
    """Options of `approve` when the whole command is only `python <this script> approve [--despite-conflict]`."""
    if SHELL_SYNTAX.search(command.strip()):
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if len(words) < 3 or words[2] != "approve" or words[3:] not in ([], ["--despite-conflict"]) \
            or not PYTHON.fullmatch(re.split(r"[/\\]", words[0])[-1]):
        return None
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paths.py")
    same = os.path.normcase(os.path.realpath(os.path.join(cwd, words[1]))) == os.path.normcase(os.path.realpath(script))
    return words[3:] if same else None


def policy_unknown(root: Path) -> bool:
    """The organization's policy cannot be loaded, so it is not known whether it enforces `deny`."""
    try:
        from ck import config
        return any(i.kind == "org" for i in config.load(root).issues)
    except Exception:          # noqa: BLE001 - without the core: only the settings from `ck hook`
        return False


def approve_blocked(data: dict, root: Path) -> dict:
    """Approval belongs to the human: the agent may run `approve` only right after the human's message `approve <hash>`."""
    command = data.get("command") or ""
    if data.get("tool") != "shell" or not is_approve(command):
        return {}
    settings, host = data.get("settings") or {}, data.get("host") or ""     # no settings: they are damaged, so no approval
    state = P.load_state(root)
    text = (read_spec(root / state["file"]) if state.get("path") == "feature" else None) or ""
    review = state.get("review") or {}
    if review.get("hash") != spec_hash(text):
        review = {}
    why = chat_refusal(data, root, state, review, settings, host, command)
    if not why:
        return {}
    how = " " + how_to_approve(review, settings, host) if review else ""
    return {"block": True, "kind": "feature-approve", "reason": "the spec is approved by the human, not by the agent: "
                                     f"{why}. End the turn and ask for approval.{how}"}


def chat_refusal(data: dict, root: Path, state: dict, review: dict, settings: dict, host: str, command: str) -> str:
    """Why the agent may not run `approve`; an empty text means that it may, and the permission is saved."""
    if host != "claude":
        return "this tool does not mark who wrote a message, so the approval stays in the human's terminal"
    if not in_chat(settings) or policy_unknown(root):
        return "the settings (paths.approve.inChat) leave the approval in the human's terminal"
    if not review:
        return "there is no review of the current version of a feature spec"
    options = single_approve(command, data.get("cwd") or str(root))
    if options is None:
        return f"after the human's message run only `{approve_command(review)}`, not a chain or another form"
    if bool(options) != (review.get("verdict") == "conflict"):
        return f"for the verdict {review.get('verdict')} the command is `{approve_command(review)}`"
    rec, why = latest_message(data.get("transcript") or "")
    if why:
        return why
    if (typed_text(rec) or "").strip().lower() != approve_message(review):
        return "the latest message of the human is not exactly the approval of the current spec"
    sent = moment(rec.get("timestamp"))
    since = [moment(review.get("at")), *([moment(state["resumed"])] if state.get("resumed") else [])]
    if not sent or not all(since) or sent <= max(since):
        return "the message of the human is not newer than the saved review (or than `resume`)"
    message = rec.get("uuid")
    approvals = load_approvals(root)
    if not isinstance(message, str) or not message or approvals is None:
        return "it cannot be checked whether this message was already used"
    if message in approvals["used"]:
        return "this message was already used for an approval"
    session = re.sub(r"[^\w.-]", "_", data.get("session_id") or "")[:120] or "unknown"
    save_approvals(root, {**approvals, "permission": {
        "file": state["file"], "hash": review["hash"], "despite_conflict": bool(options), "message": message,
        "session": session, "at": time.time()}})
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
    if status in ("reviewed", "conflict") and spec_hash(read_spec(root / state["file"]) or "") != review["hash"]:
        how = "The spec changed after the review, so before the approval it needs a new one (`spec-review`)."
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
