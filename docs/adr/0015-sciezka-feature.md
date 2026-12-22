# ADR-0015: Ścieżka feature: jedna bramka spec+plan, zatwierdzenie poza sesją agenta, nowa sesja na granicy faz

Stan: przyjęte, 22 gru 2026. Podstawa: [plan-dzialania.md](../plan-dzialania.md) (Etap 4, zadania 4.1–4.5), raport
(R4, R8, R10, R11).

## Kontekst

Router (`/ck:work`) kieruje do planu wszystko, co jest większe niż szybka zmiana, dotyka ścieżek ryzyka albo
zależności, oraz błędy bez wyroczni. Do Etapu 4 „plan” był tylko tekstem w odpowiedzi agenta: nic nie pilnowało,
że implementacja czeka na zgodę człowieka, ani że plan zgadza się z regułami domeny (lekcja LOOP-011 z `tf`:
specyfikacja sprzeczna z dokumentem domeny przeszła wszystkie bramki, bo każda sprawdzała tylko zgodność kodu ze
specyfikacją).

Spec-driven development w narzędziach (Kiro, spec-kit, BMAD) ma kilka bramek i kilka dokumentów. Raport (R4)
zalecał jedną bramkę spec+plan: każda kolejna bramka to koszt człowieka, a dowody na zysk z wielu bramek są słabe.

## Decyzja

1. **Jeden plik specyfikacji na zadanie** w `paths.dir` (domyślnie `docs/ck/zadania/`, do commita): Intent
   (Problem, Outcome, Affected, Constraints, Open questions), Wymagania z kryteriami akceptacji, Unchanged, Plan.
   Ten plik jest „SPEC.md” z planu działania: nazwa zawiera datę i tytuł, żeby zadania się nie nadpisywały.
2. **Unchanged z odwołaniami.** Każda reguła Unchanged ma odwołanie do pliku w repo (kod albo dokument domeny);
   gdy repo ma dokumenty domeny (`ck init --facts` → `domain`, ustawienie `paths.domainDocs`), specyfikacja musi
   się do któregoś odwołać. To sprawdza skrypt (`spec-check`), bez modelu.
3. **Recenzja specyfikacji świeżym agentem** (`ck-paths-spec-reviewer`, tylko odczyt) z werdyktem `ok` albo
   `conflict`. Sprzeczności znaczeniowej nie da się wykryć deterministycznie; recenzent ją wskazuje, a człowiek
   rozstrzyga. `conflict` przekazuje sprawę człowiekowi i blokuje zatwierdzenie bez `--despite-conflict`.
4. **Zatwierdza człowiek, poza sesją agenta**: `paths.py approve` w jego terminalu. Hook `pre-tool` odrzuca
   wywołanie `approve` przez agenta. Zatwierdzenie dotyczy skrótu treści specyfikacji; zmiana po zatwierdzeniu je
   unieważnia. Do zatwierdzenia hook odrzuca zapis poza plikiem specyfikacji, a koniec tury z takimi zmianami jest
   blokowany.
5. **Nowa sesja na granicy faz** (R8): `paths.py handoff` zapisuje plik przekazania obok specyfikacji (faza,
   stan, zmienione pliki, notatka, polecenie startu następnej sesji). Gdy narzędzie podaje zapis sesji
   (`transcript` w wejściu hooka), koniec tury raz proponuje zamknięcie fazy po przekroczeniu `paths.phase.warn`
   (domyślnie 80 tys. tokenów; Claude: ostatnie `usage`, Codex: `last_token_usage`, inne: rozmiar zapisu / 4).
6. **Effort per ścieżka i faza** (R10), ustawiany przy starcie sesji, nigdy w jej trakcie: `paths.effort`
   (domyślnie quick low, bug medium, feature.spec high, feature.impl medium, review medium; nigdy max domyślnie).
   Rdzeń tłumaczy poziom na flagę narzędzia (`adapters.session_hint`): Claude Code `--effort`, Codex
   `-c model_reasoning_effort=…`. Gemini CLI i Copilot nie mają flagi; podpowiedź mówi wtedy tylko o modelu.
7. **SAST** (R11) w `module-gates`: zmiana w `gates.sast.paths` (auth, wejście, logi) uruchamia weryfikator `sast`
   z `gates.verify.commands`; bez komendy sprawa idzie raz do człowieka. Narzędzie wybiera projekt.

## Konsekwencje

- Blokada `approve` jest wzorcem na poleceniu powłoki, więc da się ją obejść (np. zapisem stanu w `.git/ck-adlc/`).
  Chroni przed pomyłką i skrótem, nie przed agentem, który celowo omija zasady; wpis zatwierdzenia z nazwą osoby
  i skrótem trafia do pliku specyfikacji, więc obejście widać w przeglądzie.
- Spec-check nie rozumie treści: sprawdza kompletność, odwołania i obecność dokumentów domeny. Sprzeczność
  znaczeniową łapie recenzent (pomiar P2 ma przypadek „specyfikacja sprzeczna z domeną”).
- Ostrzeżenie o kontekście dla Gemini i Copilot jest zgrubne (zawyża), dopóki narzędzia nie podają liczby tokenów.
- Ścieżka feature jest w `module-paths` 0.2.0, SAST w `module-gates` 0.2.0; rdzeń 0.8.0 dodaje tylko `transcript`
  w wejściu hooków, dokumenty domeny w faktach i podpowiedź effortu. Moduły działają też z rdzeniem 0.7.0, bez
  tych trzech rzeczy.
