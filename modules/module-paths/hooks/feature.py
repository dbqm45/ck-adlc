"""module-paths: ścieżka feature (plan działania 4.1–4.3, ADR-0015).

Intent (Problem / Outcome / Affected / Constraints / Open questions) → jeden plik specyfikacji (SPEC) z wymaganiami,
regułami Unchanged z odwołaniami do kodu albo dokumentów domeny i planem → recenzja specyfikacji świeżym agentem →
jedna bramka spec+plan, którą zatwierdza człowiek (`approve`, poza sesją agenta) → nowa sesja z plikiem
przekazania → implementacja.

Zatwierdzenie dotyczy treści: skrót sekcji od Intent do Plan. Zmiana specyfikacji po zatwierdzeniu unieważnia je.
Ten plik jest biblioteką skryptu `paths.py`; nie ma własnego wejścia.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P  # noqa: E402

SPEC_SECTIONS = ("Intent", "Wymagania", "Unchanged", "Plan")
INTENT = ("Problem", "Outcome", "Affected", "Constraints", "Open questions")
REQUIRED = {"Problem", "Outcome", "Affected", "Wymagania", "Unchanged", "Plan"}
PLACEHOLDER = "(uzupełnij"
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


# ---------------------------------------------------------------- plik specyfikacji


def template(title: str, problem: str, outcome: str, affected: str, constraints: str, questions: str) -> str:
    qs = "\n".join(f"- [ ] {q.strip()}" for q in questions.split(";") if q.strip()) or "brak"
    return (f"# Feature: {title}\n\nŚcieżka: feature\nStatus: spec\nStart: {P.now()}\n\n## Intent\n\n"
            f"### Problem\n\n{problem.strip()}\n\n### Outcome\n\n{outcome.strip()}\n\n"
            f"### Affected\n\n{affected.strip() or '(uzupełnij: moduły, pliki, użytkownicy)'}\n\n"
            f"### Constraints\n\n{constraints.strip() or 'brak'}\n\n### Open questions\n\n{qs}\n\n"
            "## Wymagania\n\n(uzupełnij: ponumerowane wymagania; przy każdym kryterium akceptacji, które sprawdzi "
            "test)\n\n"
            "## Unchanged\n\n(uzupełnij: zachowania, które mają zostać; przy każdym odwołanie do kodu albo "
            "dokumentu domeny w odwrotnych apostrofach, np. `src/ceny.py:40` albo `docs/domena.md#rabaty`)\n\n"
            "## Plan\n\n(uzupełnij: kroki, pliki, testy; mała zmiana na krok)\n\n"
            "## Recenzja specyfikacji\n\n(wpisuje `paths.py spec-review` po recenzji świeżym agentem)\n\n"
            "## Zatwierdzenie\n\n(wpisuje człowiek: `paths.py approve` w swoim terminalu)\n")


def sections(text: str) -> dict[str, str]:
    """Sekcje `##` i podsekcje `###` (klucz: sam tytuł) z treścią bez nagłówka."""
    out: dict[str, str] = {}
    for m in re.finditer(r"^(#{2,3}) (.+?)\n(.*?)(?=^#{2,3} |\Z)", text, re.S | re.M):
        out.setdefault(m.group(2).strip(), m.group(3).strip())
    return out


def spec_hash(text: str) -> str:
    """Skrót treści specyfikacji: od `## Intent` do sekcji recenzji, bez białych znaków na końcach linii."""
    start = text.find("## Intent")
    end = text.find("## Recenzja specyfikacji")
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


def exists(root: Path, ref: str) -> bool:
    ref = ref.strip().lstrip("./")
    if not ref or ref.startswith(("http:", "https:")) or ".." in Path(ref).parts:
        return False
    return (root / ref).exists()


def check(root: Path, text: str, settings: dict) -> tuple[list[str], list[str]]:
    """(problemy, dokumenty domeny). Problemy blokują recenzję i zatwierdzenie."""
    s = sections(text)
    problems = []
    for name in ("Problem", "Outcome", "Affected", "Wymagania", "Unchanged", "Plan"):
        body = s.get(name, "")
        if not body or body.startswith(PLACEHOLDER):
            problems.append(f"sekcja {name} do uzupełnienia")
    if s.get("Wymagania") and not s["Wymagania"].startswith(PLACEHOLDER) and not ITEM.search(s["Wymagania"]):
        problems.append("Wymagania: lista wymagań (punkty albo numery), każde z kryterium akceptacji")
    open_q = OPEN_Q.findall(s.get("Open questions", ""))
    if open_q:
        problems.append("otwarte pytania (rozstrzyga człowiek, potem `- [x] pytanie: odpowiedź`): "
                        + "; ".join(q.strip() for q in open_q[:5]))
    unchanged = s.get("Unchanged", "")
    refs_all: list[str] = []
    if unchanged and not unchanged.startswith(PLACEHOLDER):
        items = [ln for ln in unchanged.splitlines() if ITEM.match(ln)]
        if not items:
            problems.append("Unchanged: lista reguł (punkty), każda z odwołaniem do kodu albo dokumentu domeny")
        for ln in items:
            refs = REF.findall(ln)
            refs_all += refs
            if not refs:
                problems.append(f"Unchanged bez odwołania do kodu albo dokumentu domeny: {ln.strip()[:100]}")
            elif not any(exists(root, r) for r in refs):
                problems.append(f"Unchanged: odwołanie do pliku, którego nie ma w repo: {', '.join(refs)}")
    docs = domain_docs(root, settings)
    if docs:
        cited = {r.strip().lstrip("./") for r in refs_all + REF.findall(s.get("Constraints", ""))}
        if not cited & set(docs):
            problems.append("projekt ma dokumenty domeny (" + ", ".join(docs[:5]) + "): odwołaj się w Unchanged "
                            "albo Constraints do reguł, których dotyczy zmiana")
    return problems, docs


# ---------------------------------------------------------------- effort i przekazanie


def effort(settings: dict, phase: str) -> str:
    raw = settings.get("effort") if isinstance(settings.get("effort"), dict) else {}
    level = raw.get(phase, EFFORT_DEFAULT.get(phase, "medium"))
    return level if level in ("low", "medium", "high", "max") else "medium"


def hints(level: str) -> list[str]:
    try:
        from ck import adapters
        return [f"- {h}: `{adapters.session_hint(h, level)}`" for h in HOSTS]
    except Exception:          # noqa: BLE001 - bez rdzenia: same nazwy poziomów
        return [f"- effort `{level}` ustaw przy starcie sesji, jeśli narzędzie to wspiera"]


def handoff_text(root: Path, state: dict, settings: dict, note: str) -> tuple[str, str]:
    """(ścieżka pliku przekazania, treść) dla zakończonej fazy aktywnego zadania."""
    rel = re.sub(r"\.md$", "", state["file"]) + ".handoff.md"
    counts, _ = P.changes(root, state["base"])
    changed = sorted(f for f in counts if not P.is_task_file(f, settings))
    phase, nxt = phases(state)
    level = effort(settings, f"feature.{nxt}" if state["path"] == "feature" and nxt in ("spec", "impl")
                   else ("review" if nxt == "review" else state["path"]))
    lines = [f"# Przekazanie: {state.get('title', '')}", "",
             f"Zadanie: `{state['file']}` (ścieżka {state['path']}, status {state.get('status')})",
             f"Zakończona faza: {phase}. Następna: {nxt}.",
             f"Baza zmiany: `{state['base'][:12]}`; zapisano {P.now()}", "",
             "## Jak zacząć następną fazę", "",
             "Nowa sesja (świeży kontekst), effort fazy: " + level + ". Polecenie startu:", "", *hints(level), "",
             "Pierwsza wiadomość w nowej sesji: `przeczytaj " + rel + " i " + state["file"]
             + ", potem wykonaj następną fazę`.", "",
             "## Stan", "",
             "- zatwierdzona specyfikacja: " + (state.get("approved", {}).get("hash") or "brak"),
             "- zmienione pliki poza plikami zadań: " + (", ".join(changed[:20]) or "brak"), "",
             "## Notatka z zakończonej fazy", "", note.strip() or "(brak)", ""]
    return rel, "\n".join(lines)


def phases(state: dict) -> tuple[str, str]:
    """(zakończona faza, następna) z punktu widzenia statusu."""
    status = state.get("status")
    if state.get("path") != "feature":
        return "implementacja", "review"
    if status in ("spec", "reviewed", "conflict"):
        return "spec", "spec"
    if status == "approved":
        return "spec", "impl"
    return "impl", "review"


def context_tokens(transcript: str) -> int | None:
    """Rozmiar kontekstu z zapisu sesji: ostatnie `usage` (Claude: input + cache), `last_token_usage` (Codex);
    inaczej szacunek z rozmiaru zapisu (4 znaki na token, zawyża)."""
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


# ---------------------------------------------------------------- polecenia


def cmd_start(args, root: Path, settings: dict, head: str) -> tuple[str, str] | int:
    missing = [n for n in ("problem", "outcome") if not (getattr(args, n) or "").strip()]
    if missing:
        print("feature wymaga intentu: --problem i --outcome (brak: " + ", ".join(missing) + "); dodatkowo "
              "--affected, --constraints, --questions (pytania po średniku)", file=sys.stderr)
        return 2
    return "spec", template(args.title, args.problem, args.outcome, args.affected or "", args.constraints or "",
                            args.questions or "")


def _feature(root: Path) -> tuple[dict, str] | None:
    state = P.load_state(root)
    if state.get("path") != "feature":
        print("brak aktywnego zadania feature (najpierw `start feature`)", file=sys.stderr)
        return None
    p = root / state["file"]
    if not p.exists():
        print(f"brak pliku specyfikacji {state['file']}", file=sys.stderr)
        return None
    return state, p.read_text(encoding="utf-8")


def cmd_check(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    problems, docs = check(root, text, P.settings_from_ck(root))
    if problems:
        print("Specyfikacja niegotowa:\n" + "\n".join(f"- {x}" for x in problems), file=sys.stderr)
        return 1
    print(f"Specyfikacja kompletna (skrót {spec_hash(text)}). Dokumenty domeny: {', '.join(docs) or 'brak'}. "
          "Następny krok: recenzja świeżym agentem ck-paths-spec-reviewer, potem `spec-review`.")
    return 0


def cmd_review(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    if state.get("approved"):
        print("specyfikacja już zatwierdzona; zmiana wymaga `start feature --replace`", file=sys.stderr)
        return 1
    problems, _ = check(root, text, P.settings_from_ck(root))
    if problems:
        print("Najpierw `spec-check`: " + "; ".join(problems[:3]), file=sys.stderr)
        return 1
    notes = (args.notes or "").strip()
    if args.verdict == "conflict" and not notes:
        print("przy conflict podaj --notes: która reguła i który dokument", file=sys.stderr)
        return 2
    h = spec_hash(text)
    status = "reviewed" if args.verdict == "ok" else "conflict"
    state.update({"status": status, "review": {"verdict": args.verdict, "hash": h, "notes": notes, "at": P.now()}})
    P.save_state(root, state)
    body = f"{P.now()}, werdykt **{args.verdict}**, skrót `{h}`\n\n{notes or '(bez uwag)'}"
    text = P.set_status(P.replace_section(text, "Recenzja specyfikacji", body), status)
    (root / state["file"]).write_text(text, encoding="utf-8")
    P.event(root, "spec-review", labels={"path": "feature", "task": state["file"]}, verdict=args.verdict)
    if status == "conflict":
        print("Zapisano konflikt specyfikacji z domeną. Zakończ turę: rozstrzyga człowiek.")
    else:
        print("Recenzja zapisana. Zakończ turę: specyfikację i plan zatwierdza człowiek "
              f"(`python {P.SELF} approve` w swoim terminalu, nie w sesji agenta).")
    return 0


def cmd_approve(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    problems, _ = check(root, text, P.settings_from_ck(root))
    if problems:
        print("Specyfikacja niegotowa:\n" + "\n".join(f"- {x}" for x in problems), file=sys.stderr)
        return 1
    h = spec_hash(text)
    review = state.get("review") or {}
    if review.get("hash") != h:
        print("brak recenzji tej wersji specyfikacji (recenzja dotyczy innej treści albo jej nie było)",
              file=sys.stderr)
        return 1
    if review.get("verdict") == "conflict" and not args.despite_conflict:
        print("recenzja zgłosiła konflikt z domeną: " + review.get("notes", "") + "\nPopraw specyfikację albo "
              "zatwierdź świadomie z --despite-conflict.", file=sys.stderr)
        return 1
    who = (P.git(root, "config", "user.name") or "").strip() or "człowiek"
    state.update({"status": "approved", "approved": {"hash": h, "at": P.now(), "by": who,
                                                     "despite_conflict": bool(args.despite_conflict)}})
    P.save_state(root, state)
    body = (f"{P.now()}, {who}, skrót `{h}`" + (" (mimo konfliktu z domeną)" if args.despite_conflict else "")
            + "\n\nZmiana specyfikacji po zatwierdzeniu wymaga ponownej recenzji i zatwierdzenia.")
    text = P.set_status(P.replace_section(text, "Zatwierdzenie", body), "approved")
    (root / state["file"]).write_text(text, encoding="utf-8")
    P.event(root, "approve", labels={"path": "feature", "task": state["file"]},
            despite_conflict=bool(args.despite_conflict))
    print(f"Zatwierdzone ({h}). Agent zapisze teraz plik przekazania (`handoff`); implementację zacznij w nowej "
          "sesji.")
    return 0


def cmd_finish(args, root: Path) -> int:
    got = _feature(root)
    if not got:
        return 1
    state, text = got
    if state.get("status") != "approved" or (state.get("approved") or {}).get("hash") != spec_hash(text):
        print("specyfikacja nie jest zatwierdzona w tej wersji", file=sys.stderr)
        return 1
    settings = P.settings_from_ck(root)
    counts, _ = P.changes(root, state["base"])
    if not P.code_files(counts, settings):
        print("brak zmian kodu względem bazy", file=sys.stderr)
        return 1
    state.update({"status": "done", "done": P.now()})
    P.save_state(root, state)
    (root / state["file"]).write_text(P.set_status(text, "done"), encoding="utf-8")
    P.event(root, "finish", labels={"path": "feature", "task": state["file"]})
    print(f"Implementacja zakończona. Dołącz {state['file']} do commita; potem /ck:review.")
    return 0


# ---------------------------------------------------------------- hooki


def approve_blocked(data: dict) -> dict:
    """Zatwierdzenie należy do człowieka: agent nie uruchamia `approve`."""
    if data.get("tool") == "shell" and APPROVE_CMD.search(data.get("command") or ""):
        return {"block": True, "kind": "feature-approve", "reason": "specyfikację zatwierdza człowiek w swoim terminalu, nie agent. "
                                         "Zakończ turę i poproś o zatwierdzenie."}
    return {}


def current(root: Path, state: dict) -> tuple[bool, str]:
    """(zatwierdzona w bieżącej wersji, powód, gdy nie)."""
    p = root / state["file"]
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return False, f"brak pliku specyfikacji {state['file']}"
    approved = (state.get("approved") or {}).get("hash")
    if not approved:
        return False, "specyfikacja nie jest zatwierdzona przez człowieka"
    if approved != spec_hash(text):
        return False, "specyfikacja zmieniła się po zatwierdzeniu: potrzebna recenzja i ponowne zatwierdzenie"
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
        return {"block": True, "kind": "feature-gate", "reason": f"zapis {', '.join(bad[:5])} przed zatwierdzeniem: {why}. W fazie spec "
                                         f"zmieniasz tylko plik specyfikacji {state['file']}."}
    return {}


def hook_stop(data: dict, root: Path, state: dict, settings: dict, counts: dict) -> dict:
    code = sorted(f for f in counts if not P.is_task_file(f, settings))
    ok, why = current(root, state)
    if code and not ok:
        return {"block": True, "kind": "feature-gate", "reason": f"zmiany poza specyfikacją ({', '.join(code[:5])}), a {why}. Cofnij je: "
                                         "implementacja zaczyna się po zatwierdzeniu, w nowej sesji."}
    status = state.get("status")
    if status == "conflict" and not P.acked(root, state, "feature:conflict:" + state["review"]["hash"]):
        return {"escalate": True, "kind": "feature-conflict", "reason": "recenzja specyfikacji zgłosiła sprzeczność z dokumentami domeny: "
                f"{state['review'].get('notes', '')}. Decyzja należy do człowieka: poprawić specyfikację albo "
                "zatwierdzić ją świadomie (`approve --despite-conflict`)."}
    if status == "reviewed" and not P.acked(root, state, "feature:approve:" + state["review"]["hash"]):
        return {"escalate": True, "kind": "feature-wait", "reason": f"specyfikacja {state['file']} jest gotowa i zrecenzowana. Zatwierdź "
                f"ją w swoim terminalu: `python {P.SELF} approve` (albo popraw i poproś o nową recenzję)."}
    base = state["base"]
    committed = [f for f in (P.git(root, "diff", "--name-only", f"{base}..HEAD") or "").splitlines() if f]
    if ok and committed and any(not P.is_task_file(f, settings) for f in committed) \
            and state["file"] not in committed:
        return {"block": True, "kind": "feature-artifacts", "reason": f"commit z implementacją nie zawiera specyfikacji {state['file']}. "
                                         "Dołącz ją do commita (zostaje w repo jako opis zmiany)."}
    return {}
