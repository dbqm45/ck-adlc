# Quick change: Require module-gates and check it in CI

Path: quick
Status: done
Start: 2026-12-23T06:50:33+00:00

## DoD

ck info --require-modules NAME fails when the project does not require the module, has no pin or the content differs from the pin; ck-adlc requires module-gates and CI checks it; ck info and ck install say when the gates are off or not required.
