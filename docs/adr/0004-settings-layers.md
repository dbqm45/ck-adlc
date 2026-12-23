# ADR-0004: Three settings layers

Status: accepted, 17 Dec 2026.

## Context

`tf` has six settings layers and key classes. To start with, ck-adlc needs simplicity, but with the option of adding an organization layer.

## Decision

Layers: core (`defaults.json` of the package and the modules) → project (`adlc.config.json`) → person (`~/.ck-adlc/config.json`, then `.ck-adlc/me.json`). Merging: objects deeply, simple values and lists replaced; `narrow` lists only get narrower; the project locks keys with the `locked` list; `fixed` keys in the core (safety minimum) have no off switch. Format: JSON.

## Consequences

- ~~The organization layer will come as a `type: org` module~~: changed by [ADR-0006](0006-organization-layer.md) (organization layer in the core, referenced by `extends`).
- `ck config` shows the final value and the source layer; a lock violation is code `1` in `ck info`.
- The merging code comes from `tf` `packs.py` with its tests (`test_config_layers.py`).
