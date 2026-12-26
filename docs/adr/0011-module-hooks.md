# ADR-0011: Hooks provided by modules (`provides.hooks`)

Status: accepted, 20 Dec 2026. Supplements ADR-0003 (module format) and ADR-0007 (adapters). Supplemented by
[ADR-0026](0026-modules-as-one-program.md): the event `task`, and the hooks run in the order of the module names, not of `modules.enabled`.
Basis: [plan-dzialania.md](../plan-dzialania.md) (D3), the "End-of-turn hooks" measurement in [adapters.md](../adapters.md).

## Context

Today only the core has hooks: `ck guard` on the event before a tool is used, translated by the adapters to four
tools. A module cannot enforce anything, so the shared finish (ADR-0009) cannot be built without an extension point.

A measurement on the mock (20 Dec 2026) showed differences between the tools:

- event names: `Stop`, `AfterAgent`, `agentStop`;
- timeout units: Gemini counts in milliseconds;
- ways of blocking: `deny` blocks only in Gemini, code 1 nowhere;
- loop limit: Codex and Gemini have none;
- consent for hooks: Codex requires `/hooks`.

A module should not have to know any of these differences.

## Decision

### Manifest

```json
"provides": {
  "hooks": [
    {"event": "stop", "run": "hooks/stop.py", "timeoutSec": 120},
    {"event": "pre-tool", "tools": ["write", "shell"], "run": "hooks/scope.py", "timeoutSec": 10}
  ]
}
```

- `event`: a neutral name. At the start `pre-tool` and `stop`; later `session-start` and `subagent-stop`.
- `tools` (`pre-tool` only): neutral tool kinds `shell`, `write`, `read`, `agent`. The adapter translates them to
  the tool's matchers, as it does today for the guard.
- `run`: a module script in Python (stdlib), path relative to the module directory. No shell commands.
- `timeoutSec`: the limit in seconds; the adapter converts it (Gemini: ×1000).

### Invocation

1. The adapter writes **one entry per event** to the tool's configuration: `ck hook <event> --host <tool>`,
   as with the guard. Adding and removing a module does not change the tool files as long as the set of events is the same.
2. `ck hook` reads the tool's input and turns it into neutral input:
   - `event`, `session_id`, `cwd`, `tool` and `input` (for `pre-tool`);
   - `last_message`;
   - `attempt`: the number of the consecutive block in this turn, counted by `ck` in a state file in `.git/ck-adlc/hooks/`
     keyed by `session_id`, because the tools give only `stop_hook_active`.
3. It runs the modules' hooks for the event in the order of `modules.enabled`, with the same interpreter as `ck`.
   Hooks run one after another, and the first block wins.
4. The module script answers neutrally: `{"block": true, "reason": "…", "escalate": false}` or `{}`.
5. `ck hook` translates the answer to the tool's format. It always uses the JSON `{"decision": "block", "reason": …}`
   with code 0, the only form common to all the tools. For `pre-tool` it uses the decision format that
   the guard uses today.

### Rules

- **A hook error blocks** (fail-closed), like the guard. The reason names the module and the error. The round limit breaks the loop.
- **Round limit in the core:** after `hooks.maxAttempts` consecutive blocks in a turn (2 by default, like the 2 CI rounds at Stripe; in `enforced` only
  tightening) `ck hook` stops blocking, records an escalation and tells the model to end the turn with a report for
  the human. Codex and Gemini have no limit of their own. A module can escalate earlier (`escalate: true`).
- **No network and no secrets:** the hook gets the same environment as the guard. `permissions.network` and `permissions.env`
  from the manifest limit what is allowed.
- **Sources:** only modules from the allowed `modules.sources` run hooks; the pin in `adlc.lock.json`
  covers the checksum of the scripts.
- **Visibility:** `ck info` shows in which tools the event works and in which it does not, and whether Codex
  has consent for project hooks (`/hooks`). Without this information a gate could be off without a trace.
- **Copilot:** the adapter writes `agentStop` to `.github/hooks/ck.json`. The behavior is checked only in the documentation,
  until the test gets a token.

## Consequences

- The core gets the `ck hook` command and the `provides.hooks` field. The core does not interpret the content of the gates, it only runs them.
- The guard stays separate: it is the core's safety minimum. Moving it to this mechanism can be considered
  after Stage 2.
- Every hook call is a Python process. In tf hooks cost 38–80 ms (about 1.3% of the run time); `ck hook`
  loads module scripts without importing the rest of `ck`.
- The per-adapter block test (`scripts/hookprobe.py`, later a scenario in `behavior.py`) goes to CI on current
  CLI versions, because hook formats change between versions.
