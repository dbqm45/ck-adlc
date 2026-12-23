# Szybka zmiana: gates: wyjątek ff-only dla merge'a agenta na gałąź główną

Ścieżka: quick
Status: done
Start: 2026-12-22T21:17:59+00:00

## DoD

przy gates.merge.agent=ff-only pre-tool przepuszcza git merge --ff-only na main i push na main bez wymuszenia, a nadal blokuje push z +/--force/--all/--mirror, zwykły git merge i gh pr merge; domyślnie deny bez zmian; testy w test_gates to sprawdzają
