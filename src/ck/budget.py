"""Budget of the always-loaded layer (action plan 1.3, recommendation R3).

At every decision the model sees the instructions (`AGENTS.md`) and the skill list with descriptions. Both grow with
each module, and accuracy drops with input length long before the window limit. Tools trim the list silently:

- Claude Code: skill and command descriptions have a budget of about 1% of the model's window. In measurement P1 (claude
      2.1.353) with 180 skills it saw 123 descriptions; the hidden ones were exactly the last ones alphabetically.
- Codex: sends only names (0 descriptions in P1); the list budget is 2% of the window or 8000 characters.
- Gemini: all descriptions within the P1 range; Copilot was not measured. `ck` does not compute a budget for them.

The default thresholds are for the smallest supported window (200 thousand tokens: 1% is about 8000 characters). The
`context.budget` setting changes them. Skills built into the tool are not counted (in P1: 22 in Claude), so the result
is a lower bound of the usage.

Commands: in Claude they have `disable-model-invocation: true`, so they are not on the model's list (checked on the mock
on 2026-12-20: the names are in the request, no descriptions with 20 and 180 skills). In Codex commands are skills,
so their names count.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ck import formats

DEFAULT = {"rulesLines": 200, "skillChars": {"claude": 8000, "codex": 8000}}
NAMES_ONLY = {"codex"}                     # tools that send the model only skill names
COMMANDS_LISTED = {"codex"}                # commands as skills on the model's list (Claude: disable-model-invocation)
ENTRY_OVERHEAD = 4                         # separator and formatting of a list entry


@dataclass
class Overflow:
    adapter: str
    used: int
    limit: int
    lost: list[str] = field(default_factory=list)     # skills that lose their description (end of the alphabet)

    def text(self) -> str:
        what = "skill and command name" if self.adapter in NAMES_ONLY else "skill description"
        lost = ", ".join(self.lost) if len(self.lost) <= 8 else \
            f"{', '.join(self.lost[:6])}, …, {self.lost[-1]} ({len(self.lost)} skills)"
        return (f"{self.adapter}: the {what} list takes {self.used} characters, budget {self.limit} (context.budget). "
                f"The tool will cut the end of the alphabet: {lost}. Solutions: invocation: path in path skills, "
                "skills.nameOnlyPrefixes, fewer modules or a higher budget for a larger model window.")


def settings(value) -> dict:
    out = {"rulesLines": DEFAULT["rulesLines"], "skillChars": dict(DEFAULT["skillChars"])}
    if isinstance(value, dict):
        if isinstance(value.get("rulesLines"), int) and not isinstance(value["rulesLines"], bool):
            out["rulesLines"] = value["rulesLines"]
        chars = value.get("skillChars")
        if isinstance(chars, dict):
            for k, v in chars.items():
                if isinstance(v, int) and not isinstance(v, bool):
                    out["skillChars"][k] = v
                elif v is None:
                    out["skillChars"].pop(k, None)
    return out


def listing(skills: dict[str, bytes], commands: dict[str, str]) -> dict[str, str]:
    """What the tool puts on the list: name → description. `skills`: the `.agents/skills/<name>/SKILL.md` files;
    `commands`: command name in the tool → description."""
    out: dict[str, str] = {}
    for rel, data in skills.items():
        if not rel.endswith("/SKILL.md"):
            continue
        try:
            meta, _body = formats.split_frontmatter(data.decode("utf-8"))
        except (UnicodeDecodeError, formats.FormatError):
            continue
        out[rel.split("/")[-2]] = str(meta.get("description") or "")
    out.update(commands)
    return out


def check(adapters: list[str], skills: dict[str, bytes], commands: dict[str, str], cfg: dict) -> list[Overflow]:
    over = []
    for a in adapters:
        limit = cfg["skillChars"].get(a)
        if not limit:
            continue
        entries = listing(skills, commands if a in COMMANDS_LISTED else {})
        names_only = a in NAMES_ONLY
        cost = {n: len(n) + ENTRY_OVERHEAD + (0 if names_only else len(d)) for n, d in entries.items()}
        used = sum(cost.values())
        if used <= limit:
            continue
        total, lost = 0, []
        for n in sorted(cost):
            total += cost[n]
            if total > limit:
                lost.append(n)
        over.append(Overflow(a, used, limit, lost))
    return over


def rules_lines(text: str) -> int:
    return len(text.splitlines())
