---
description: "ck-adlc: close the task phase: handoff file, then a new session"
---
Close the current phase of the active task.

1. Write a note of two to five sentences: what was settled, what is left, what to watch out for. Leave out content
   of files that the next session will read itself.
2. `python .ck-adlc/modules/module-paths/hooks/paths.py handoff --note "<note>"` (if `python` does not exist: `python3`).
3. Give the human the path of the handoff file and the start command for the new session from that file. End the turn.

User comments: {{args}}
