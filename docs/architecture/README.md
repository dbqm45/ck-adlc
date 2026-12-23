# ck-adlc architecture (C4, Structurizr)

Source model: [`workspace.dsl`](workspace.dsl) (Structurizr DSL). The images in `img/` are generated from it and are not edited by hand.

| View | What it shows |
| --- | --- |
| [1-Context](img/1-Context.png) | the harness, the people and systems around it; the harness never calls the model itself |
| [2-Core-and-modules](img/2-Core-and-modules.png) | the small core (navy) and the `module-*` modules; task work and review are modules |
| [3-Core-internals](img/3-Core-internals.png) | installation, settings (4 layers, with the organization policy), module manager, skill namespace, adapters, safety minimum |
| [4-Module-workflow](img/4-Module-workflow.png) | the `/ck:work` router, work types, mode axes, stage engine and primitives; review always from `module-review` |
| [5-ck-work-flow](img/5-ck-work-flow.png) | one task through `/ck:work` |
| [6a-Install-EVAPL](img/6a-Install-EVAPL.png) | three layers: core, project, person (frontend, Claude Code, `sdd first`) |
| [6b-Install-Java-Gemini](img/6b-Install-Java-Gemini.png) | the same core; project `sdd anchored`; person: Gemini, autonomy `auto` |

Overview in one picture, consistent with what is built (module-gates, module-paths) and what is planned: [`diagram-ck-adlc.html`](diagram-ck-adlc.html). The feature path step by step: [`diagram-feature.html`](diagram-feature.html). The C4 model was created before Stages 2–3: there the review is called `module-review`, while in the code the gates and the reviewer are in `module-gates`.

Colors: navy core, gray settings, blue task work, red review, teal integrations, green stack, brown knowledge and design, dashed gray for a postponed module.

## Interactive preview

```bash
docker run -it --rm -p 8080:8080 -v "$PWD/docs/architecture:/usr/local/structurizr" structurizr/lite
```

Then http://localhost:8080. You can also paste `workspace.dsl` into https://structurizr.com/dsl.

## Regenerating the images

Requires Java, Graphviz, [Structurizr CLI](https://github.com/structurizr/cli) and PlantUML.

```bash
structurizr.sh export -w docs/architecture/workspace.dsl -f plantuml/structurizr -o /tmp/c4
sed -i.bak 's#~/#~~/#g' /tmp/c4/*.puml    # PlantUML reads a single ~ as an escape character
java -DPLANTUML_LIMIT_SIZE=16384 -jar plantuml.jar -charset UTF-8 -tpng /tmp/c4/*.puml
```

The current images: `structurizr-dsl` and `structurizr-export` 6.2.4 (the libraries, from Maven Central) and PlantUML 1.2026.10. Older PlantUML versions do not know the `<style>` syntax of the export.
