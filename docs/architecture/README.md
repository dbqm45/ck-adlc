# Architektura ck-adlc (C4, Structurizr)

Model źródłowy: [`workspace.dsl`](workspace.dsl) (Structurizr DSL). Obrazy w `img/` są wygenerowane z niego i nie są edytowane ręcznie.

| Widok | Co pokazuje |
| --- | --- |
| [1-Kontekst](img/1-Kontekst.png) | harness, ludzie i systemy wokół; harness nigdy nie woła modelu sam |
| [2-Rdzen-i-moduly](img/2-Rdzen-i-moduly.png) | rdzeń (granatowy) i moduły pogrupowane według rodzaju; workflow to moduły |
| [3-Wnetrze-rdzenia](img/3-Wnetrze-rdzenia.png) | platforma, prymitywy harnessu i kontrakty (sześciokąty); rdzeń nie zna faz żadnego workflow |
| [4-Workflow-SDD](img/4-Workflow-SDD.png) | moduł workflow-sdd (dzisiejszy ADLC) zbudowany na prymitywach rdzenia |
| [5-Przebieg-zadania-SDD](img/5-Przebieg-zadania-SDD.png) | jedno zadanie w workflow-sdd |
| [6a-Instalacja-EVAPL](img/6a-Instalacja-EVAPL.png) | gradacja: rdzeń, organizacja, projekt, osoba (frontend, Claude Code, workflow-sdd) |
| [6b-Instalacja-Java-Gemini](img/6b-Instalacja-Java-Gemini.png) | ten sam rdzeń i organizacja, projekt bez workflow, osoba wybiera workflow-lite (Java, Gemini) |

Kolory modułów: niebieski workflow (szary przerywany: kandydat), indygo biblioteki workflow (lib), fioletowy organizacja, morski integracje, zielony stos (runnery, układ repo), czerwony sprawdzenia, pomarańczowy adaptery dostawców, różowy tryby pracy, brązowy wiedza (skille).

## Podgląd interaktywny

```bash
docker run -it --rm -p 8080:8080 -v "$PWD/docs/architecture:/usr/local/structurizr" structurizr/lite
```

Potem http://localhost:8080. Można też wkleić `workspace.dsl` na https://structurizr.com/dsl.

## Ponowne wygenerowanie obrazów

Wymaga Javy, Graphviza, [Structurizr CLI](https://github.com/structurizr/cli) i PlantUML.

```bash
structurizr.sh export -w docs/architecture/workspace.dsl -f plantuml/structurizr -o /tmp/c4
java -DPLANTUML_LIMIT_SIZE=16384 -jar plantuml.jar -charset UTF-8 -tpng /tmp/c4/*.puml
```
