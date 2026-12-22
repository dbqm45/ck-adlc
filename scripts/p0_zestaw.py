#!/usr/bin/env python3
"""Zestaw P0 do oceny przez człowieka: 40 zmian z trzech źródeł, w losowej (stałej) kolejności.

    python scripts/p0_zestaw.py [--tf ../tf] [--out evals/p0/zestaw]

Źródła:
- 6 diffów z `evals/p0/diffy/` (zestaw atrapy),
- 15 zmian z P2 (`scripts/evals_paths.py`, `CHANGES`): 12 z podłożonym błędem, 3 czyste; opis zmiany to cel
  podany recenzentowi w P2,
- 19 jednoplikowych wycinków z historii `tf` i `ck-adlc` (commity `fix`/`feat`, 6–40 zmienionych linii); opis
  zmiany to temat commita.

Wynik w `--out`: `diffy/p0-1NN.diff`, pusty `oceny-czlowieka.json` (wartości null do wypełnienia),
`do-oceny.html` (formularz: ocena 1–5 każdej zmiany i gotowy JSON do skopiowania) oraz `zrodla.json` (skąd
pochodzi każda zmiana; nie zaglądać przed oceną). Kolejność ustala ziarno, więc ponowne uruchomienie daje
ten sam zestaw.
"""
from __future__ import annotations

import argparse
import difflib
import html
import json
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

SEED = 20261222
HISTORY = [
    ("tf", "342d66f20", "core/skills/tf/scripts/run_state.py"),
    ("tf", "cf303ae61", "modes/mode-pdi/hooks/pdi_api.py"),
    ("tf", "6f5976a40", "core/factory/spec_check.py"),
    ("tf", "3d93b4fc2", "tools/stress/lib/common.py"),
    ("tf", "d11c32786", "core/skills/tf/scripts/run_state.py"),
    ("tf", "ab115c6dd", "core/skills/tf/scripts/run_state.py"),
    ("ck-adlc", "5cbc142fb", "modules/module-gates/hooks/scope.py"),
    ("ck-adlc", "5cbc142fb", "modules/module-gates/hooks/stop.py"),
    ("ck-adlc", "a9bbd89c9", "src/ck/secrets.py"),
    ("ck-adlc", "b78f129ea", "src/ck/modhooks.py"),
    ("ck-adlc", "905cb028b", "src/ck/facts.py"),
    ("ck-adlc", "d9c5d586d", "src/ck/modules.py"),
    ("ck-adlc", "5e9169820", "src/ck/config.py"),
    ("ck-adlc", "77fc6e836", "src/ck/lifecycle.py"),
    ("ck-adlc", "5477d6371", "src/ck/lifecycle.py"),
    ("ck-adlc", "32c2b7abf", "src/ck/repo.py"),
    ("ck-adlc", "a70a54bef", "src/ck/selfver.py"),
    ("ck-adlc", "3ac2646e8", "src/ck/adapters.py"),
    ("ck-adlc", "91a07bc1f", "src/ck/config.py"),
]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout


def with_intent(intent: str, diff: str) -> str:
    return f"Opis zmiany: {intent}\n\n{diff if diff.endswith(chr(10)) else diff + chr(10)}"


def collect(tf: Path) -> list[tuple[str, str]]:
    """(źródło, treść) każdej zmiany."""
    import evals_paths as ep

    items = []
    for p in sorted((ROOT / "evals/p0/diffy").glob("*.diff")):
        items.append((f"atrapa:{p.stem}", p.read_text("utf-8")))
    for ch in ep.CHANGES:
        old, new = ep.BASE[ch.file].splitlines(keepends=True), ch.text().splitlines(keepends=True)
        diff = "".join(difflib.unified_diff(old, new, f"a/{ch.file}", f"b/{ch.file}", n=3))
        label = f"p2:{ch.id}:{ch.kind if ch.mark else 'czysta'}"
        items.append((label, with_intent(ch.spec, diff)))
    repos = {"tf": tf, "ck-adlc": ROOT}
    for name, sha, path in HISTORY:
        repo = repos[name]
        subject = git(repo, "show", "-s", "--format=%s", sha).strip()
        diff = git(repo, "show", "--format=", "-U3", sha, "--", path)
        diff = "\n".join(ln for ln in diff.splitlines() if not ln.startswith(("diff --git", "index ")))
        items.append((f"historia:{name}:{sha}:{path}", with_intent(subject, diff)))
    return items


FORM = """<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8"><title>P0: ocena zmian</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:980px;margin:0 auto;padding:16px;color:#1f2328;background:#f7f7f5}}
.card{{background:#fff;border:1px solid #d8dee4;border-radius:8px;padding:12px 16px;margin:14px 0}}
pre{{background:#f6f8fa;padding:10px;overflow:auto;font-size:12.5px;line-height:1.35;border-radius:6px}}
.add{{color:#116329}} .del{{color:#a40e26}} .hunk{{color:#6e7781}}
label{{margin-right:14px;cursor:pointer}} .done{{border-color:#3b8c57}}
#out{{width:100%;height:120px;font-family:monospace}} .bar{{position:sticky;top:0;background:#f7f7f5;padding:8px 0}}
</style></head><body>
<h1>P0: ocena zmian</h1>
<div class="card">{card}</div>
<p>Oceń każdą zmianę bez porównywania z ocenami modelu. Postęp zapisuje się w przeglądarce. Na końcu skopiuj JSON
i wklej go do <code>evals/p0/zestaw/oceny-czlowieka.json</code> (albo wyślij w rozmowie).</p>
<div class="bar"><b id="cnt"></b></div>
{items}
<h2>Wynik</h2>
<textarea id="out" readonly></textarea>
<p><button onclick="navigator.clipboard.writeText(document.getElementById('out').value)">Kopiuj JSON</button></p>
<script>
const ids = {ids};
const key = "ck-p0-zestaw";
const st = JSON.parse(localStorage.getItem(key) || "{{}}");
function upd() {{
  const oceny = {{}}; let n = 0;
  for (const id of ids) {{ oceny[id] = st[id] ?? null; if (st[id]) n++;
    document.getElementById("c-" + id).classList.toggle("done", !!st[id]); }}
  document.getElementById("cnt").textContent = `Ocenione: ${{n}} z ${{ids.length}}`;
  document.getElementById("out").value = JSON.stringify({{oceniajacy: "człowiek", oceny}}, null, 1);
  localStorage.setItem(key, JSON.stringify(st));
}}
document.querySelectorAll("input[type=radio]").forEach(r => {{
  if (st[r.name] == r.value) r.checked = true;
  r.addEventListener("change", () => {{ st[r.name] = Number(r.value); upd(); }});
}});
upd();
</script></body></html>
"""


def color(diff: str) -> str:
    out = []
    for ln in diff.splitlines():
        cls = "add" if ln.startswith("+") and not ln.startswith("+++") else \
            "del" if ln.startswith("-") and not ln.startswith("---") else "hunk" if ln.startswith("@@") else ""
        out.append(f'<span class="{cls}">{html.escape(ln)}</span>' if cls else html.escape(ln))
    return "\n".join(out)


def form(ids: list[str], texts: list[str], card: str) -> str:
    blocks = []
    for i, t in zip(ids, texts):
        intent, _, diff = t.partition("\n\n") if t.startswith("Opis zmiany:") else ("", "", t)
        radios = "".join(f'<label><input type="radio" name="{i}" value="{v}"> {v}</label>' for v in range(1, 6))
        blocks.append(f'<div class="card" id="c-{i}"><h3>{i}</h3>'
                      + (f"<p>{html.escape(intent)}</p>" if intent else "")
                      + f"<pre>{color(diff)}</pre>{radios}</div>")
    card_html = "<br>".join(html.escape(ln) for ln in card.splitlines() if not ln.startswith(("Odpowiedz", "Nie uruch")))
    return FORM.format(card=card_html, items="\n".join(blocks), ids=json.dumps(ids))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--tf", default=str(ROOT.parent / "tf"))
    ap.add_argument("--out", default=str(ROOT / "evals/p0/zestaw"))
    args = ap.parse_args()
    items = collect(Path(args.tf))
    random.Random(SEED).shuffle(items)
    out = Path(args.out)
    (out / "diffy").mkdir(parents=True, exist_ok=True)
    ids, texts, sources = [], [], {}
    for n, (src, text) in enumerate(items, 101):
        i = f"p0-{n}"
        (out / "diffy" / f"{i}.diff").write_text(text, encoding="utf-8")
        ids.append(i)
        texts.append(text)
        sources[i] = src
    (out / "zrodla.json").write_text(json.dumps({"opis": "Skąd pochodzi każda zmiana. Nie zaglądać przed oceną.",
                                                  "zrodla": sources}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    template = out / "oceny-czlowieka.json"
    if not template.exists():
        template.write_text(json.dumps({"oceniajacy": "człowiek", "oceny": {i: None for i in ids}},
                                       ensure_ascii=False, indent=1) + "\n", "utf-8")
    card = (ROOT / "evals/p0/karta.md").read_text("utf-8")
    (out / "do-oceny.html").write_text(form(ids, texts, card), "utf-8")
    print(f"{len(ids)} zmian w {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
