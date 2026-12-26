---
description: "ck-adlc: task router: chooses the path (quick change, bug, feature) and starts it"
---
Task: {{args}}

Determine the path. The ticket type (bug, story, task) is only a starting value; three signals decide.

1. Read the task and the code it concerns (read only). Do not change files before the path is chosen.
2. Assess:
   - **ambiguity**: can you write the DoD in one sentence without questions (`--unclear no`) or not (`yes`);
   - **oracle**: will a test or CI check the result (`--oracle yes`), and for a bug: can it be reproduced with a test;
   - **reach**: the files you will change (`--paths a,b`) and the estimated number of changed lines (`--lines N`).
3. Run: `python .ck-adlc/modules/module-paths/hooks/paths.py route --kind <bug|task|story|feature|epic|spike> --unclear <yes|no> --oracle <yes|no> --paths <files> --lines <N>`
   (if `python` does not exist, use `python3`). The result is JSON with `path` and `reason`.
4. Start your reply with one sentence: the chosen path and the reason. Then:
   - `quick`: read `.ck-adlc/modules/module-paths/skills/ck-path-quick/SKILL.md` and follow the steps;
   - `bug`: read `.ck-adlc/modules/module-paths/skills/ck-path-bug/SKILL.md` and follow the steps;
   - `ask`: ask one question with your recommendation and end the turn;
   - `feature`: read `.ck-adlc/modules/module-paths/skills/ck-path-feature/SKILL.md` and do phase 1
     (specification); the implementation starts only after approval by the human;
   - `human`: explain the reason from `reason` and end the turn.

The result has a field `modules` when other installed modules have something to say about this task, for example a team. After the start of the
task follow their lines within the chosen path: they cannot change it. Tell the human their open points.

Do not choose a path milder than the `route` result. The result also has the phase `effort`: if the session runs at a different one, tell the human in one sentence. The human can change the path (`/ck:quick`, `/ck:bug`, `/ck:feature`).
