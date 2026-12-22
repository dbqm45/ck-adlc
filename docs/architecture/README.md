# Architektura ck-adlc (C4, Structurizr)

Model źródłowy: [`workspace.dsl`](workspace.dsl) (Structurizr DSL). Obrazy w `img/` są wygenerowane z niego i nie są edytowane ręcznie.

| Widok | Co pokazuje |
| --- | --- |
| [1-Kontekst](img/1-Kontekst.png) | harness, ludzie i systemy wokół; harness nigdy nie woła modelu sam |
| [2-Rdzen-i-moduly](img/2-Rdzen-i-moduly.png) | mały rdzeń (granatowy) i moduły `module-*`; praca nad zadaniami i review to moduły |
| [3-Wnetrze-rdzenia](img/3-Wnetrze-rdzenia.png) | instalacja, ustawienia (4 warstwy, z polityką organizacji), menedżer modułów, namespace skilli, adaptery, minimum bezpieczeństwa |
| [4-Module-workflow](img/4-Module-workflow.png) | router `/ck:work`, typy pracy, osie trybu, silnik etapów i prymitywy; review zawsze z `module-review` |
| [5-Przebieg-ck-work](img/5-Przebieg-ck-work.png) | jedno zadanie przez `/ck:work` |
| [6a-Instalacja-EVAPL](img/6a-Instalacja-EVAPL.png) | trzy warstwy: rdzeń, projekt, osoba (frontend, Claude Code, `sdd first`) |
| [6b-Instalacja-Java-Gemini](img/6b-Instalacja-Java-Gemini.png) | ten sam rdzeń; projekt `sdd anchored`; osoba: Gemini, autonomia `auto` |

Przegląd w jednym obrazie, zgodny z tym, co jest zbudowane (module-gates, module-paths) i co zaplanowane: [`diagram-ck-adlc.html`](diagram-ck-adlc.html). Ścieżka feature krok po kroku: [`diagram-feature.html`](diagram-feature.html). Model C4 powstał przed Etapami 2–3: tam przegląd nazywa się `module-review`, a w kodzie bramki i recenzent są w `module-gates`.

Kolory: granatowy rdzeń, szary ustawienia, niebieski praca nad zadaniami, czerwony review, morski integracje, zielony stos, brązowy wiedza i projektowanie, szary przerywany moduł odłożony.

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
