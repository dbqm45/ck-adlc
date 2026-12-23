"""module-paths: the feature path (action plan 4.1–4.3, ADR-0015).

Intent (Problem / Outcome / Affected / Constraints / Open questions) → one specification file (SPEC) with
requirements, Unchanged rules with references to code or domain documents, and a plan → spec review by a fresh
agent → one spec+plan gate approved by the human (`approve`, outside the agent session) → a new session with
the handoff file → implementation.

The approval applies to the content: a hash of the sections from Intent to Plan. Changing the spec after approval
invalidates it. This file is a library of the `paths.py` script; it has no entry point of its own.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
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
APPROVE_CMD = re.compile(r"paths\.py['\"]?\s+approve\b")
DOMAIN_DEFAULT = ["DOMAIN.md", "DOMENA.md", "CONTEXT.md", "GLOSSARY.md", "docs/domena*.md", "docs/domain*.md",
                  "docs/domena/**/*.md", "docs/domain/**/*.md", "docs/glossary*.md", "docs/slownik*.md",
                  "docs/business-rules*.md", "docs/reguly*.md"]
EFFORT_DEFAULT = {"quick": "low", "bug": "medium", "feature.spec": "high", "feature.impl": "medium",
                  "review": "medium"}
HOSTS = ("claude", "codex", "gemini", "copilot")


# ---------------------------------------------------------------- specification file


def template(title: str, problem: str, outcome: str, affected: str, constraints: str, questions: str) -> str:
    qs = "\n".join(f"- [ ] {q.strip()}" for q in questions.split(";") if q.strip()) or "none"
    return (f"# Feature: {title}\n\nPath: feature\nStatus: spec\nStart: {P.now()}\n\n## Intent\n\n"
            f"### Problem\n\n{problem.strip()}\n\n### Outcome\n\n{outcome.strip()}\n\n"
            f"### Affected\n\n{affected.strip() or '(fill in: modules, files, users)'}\n\n"
            f"### Constraints\n\n{constraints.strip() or 'none'}\n\n### Open questions\n\n{qs}\n\n"
            "## Requirements\n\n(fill in: numbered requirements; each with an acceptance criterion that a test "
            "will check)\n\n"
            "## Unchanged\n\n(fill in: behaviors that must stay; each with a reference to code or a domain "
            "document in backticks, e.g. `src/prices.py:40` or `docs/domain.md#discounts`)\n\n"
            "## Plan\n\n(fill in: steps, files, tests; a small change per step)\n\n"
            "## Spec review\n\n(written by `paths.py spec-review` after a review by a fresh agent)\n\n"
            "## Approval\n\n(written by the human: `paths.py approve` in their terminal)\n")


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
             "First message in the new session: `read " + rel + " and " + state["file"]
             + ", then do the next phase`.", "",
             "## State", "",
             "- approved spec: " + (state.get("approved", {}).get("hash") or "none"),
             "- changed files other than task files: " + (", ".join(changed[:20]) or "none"), "",
             "## Note from the finished phase", "", note.strip() or "(none)", ""]
    return rel, "\n".join(lines)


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


# ---------------------------------------------------------------- commands


def cmd_start(args, root: Path, settings: dict, head: str) -> tuple[str, str] | int:
    missing = [n for n in ("problem", "outcome") if not (getattr(args, n) or "").strip()]
    if missing:
        print("feature requires an intent: --problem and --outcome (missing: " + ", ".join(missing) + "); also "
              "--affected, --constraints, --questions (questions separated by semicolons)", file=sys.stderr)
        return 2
    return "spec", template(args.title, args.problem, args.outcome, args.affected or "", args.constraints or "",
                            args.questions or "")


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
    h = spec_hash(text)
    status = "reviewed" if args.verdict == "ok" else "conflict"
    state.update({"status": status, "review": {"verdict": args.verdict, "hash": h, "notes": notes, "at": P.now()}})
    P.save_state(root, state)
    body = f"{P.now()}, verdict **{args.verdict}**, hash `{h}`\n\n{notes or '(no comments)'}"
    text = P.set_status(P.replace_section(text, "Spec review", body), status)
    (root / state["file"]).write_text(text, encoding="utf-8")
    P.event(root, "spec-review", labels={"path": "feature", "task": state["file"]}, verdict=args.verdict)
    if status == "conflict":
        print("Saved a conflict between the spec and the domain. End the turn: the human decides.")
    else:
        print("Review saved. End the turn: the spec and the plan are approved by the human "
              f"(`python {P.SELF} approve` in their terminal, not in the agent session).")
    return 0


def cmd_approve(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    problems, _ = check(root, text, P.settings_from_ck(root))
    if problems:
        print("Spec not ready:\n" + "\n".join(f"- {x}" for x in problems), file=sys.stderr)
        return 1
    h = spec_hash(text)
    review = state.get("review") or {}
    if review.get("hash") != h:
        print("no review of this version of the spec (the review covers other content or there was none)",
              file=sys.stderr)
        return 1
    if review.get("verdict") == "conflict" and not args.despite_conflict:
        print("the review reported a conflict with the domain: " + review.get("notes", "") + "\nFix the spec or "
              "approve it deliberately with --despite-conflict.", file=sys.stderr)
        return 1
    who = (P.git(root, "config", "user.name") or "").strip() or "human"
    state.update({"status": "approved", "approved": {"hash": h, "at": P.now(), "by": who,
                                                     "despite_conflict": bool(args.despite_conflict)}})
    P.save_state(root, state)
    body = (f"{P.now()}, {who}, hash `{h}`"
            + (" (despite the conflict with the domain)" if args.despite_conflict else "")
            + "\n\nChanging the spec after approval requires a new review and approval.")
    text = P.set_status(P.replace_section(text, "Approval", body), "approved")
    (root / state["file"]).write_text(text, encoding="utf-8")
    P.event(root, "approve", labels={"path": "feature", "task": state["file"]},
            despite_conflict=bool(args.despite_conflict))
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


def approve_blocked(data: dict) -> dict:
    """Approval belongs to the human: the agent does not run `approve`."""
    if data.get("tool") == "shell" and APPROVE_CMD.search(data.get("command") or ""):
        return {"block": True, "kind": "feature-approve", "reason": "the spec is approved by the human in their terminal, not by the "
                                         "agent. End the turn and ask for approval."}
    return {}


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
    status = state.get("status")
    if status == "conflict" and not P.acked(root, state, "feature:conflict:" + state["review"]["hash"]):
        return {"escalate": True, "kind": "feature-conflict", "reason": "the spec review reported a contradiction with the domain "
                f"documents: {state['review'].get('notes', '')}. The decision belongs to the human: fix the spec or "
                "approve it deliberately (`approve --despite-conflict`)."}
    if status == "reviewed" and not P.acked(root, state, "feature:approve:" + state["review"]["hash"]):
        return {"escalate": True, "kind": "feature-wait", "reason": f"the spec {state['file']} is ready and reviewed. Approve it "
                f"in your terminal: `python {P.SELF} approve` (or fix it and ask for a new review)."}
    base = state["base"]
    committed = [f for f in (P.git(root, "diff", "--name-only", f"{base}..HEAD") or "").splitlines() if f]
    if ok and committed and any(not P.is_task_file(f, settings) for f in committed) \
            and state["file"] not in committed:
        return {"block": True, "kind": "feature-artifacts", "reason": f"the commit with the implementation does not contain "
                                         f"the spec {state['file']}. Add it to the commit (it stays in the repo as "
                                         "a description of the change)."}

    return {}
