workspace "ck-adlc" "Harness: rdzeń z prymitywami, workflow i pozostałe moduły, warstwy ustawień. Szkic do decyzji, 17 gru 2026." {

    !identifiers hierarchical

    model {
        properties {
            "structurizr.groupSeparator" "/"
        }

        dev = person "Programista" "Pracuje z wybranym narzędziem agentowym i wybranym workflow (albo bez workflow). Dokłada moduły według swojego stylu pracy."
        lead = person "Zespół projektu" "Ustala moduły, domyślny workflow i ustawienia projektu w ck-adlc.json (w gicie)."
        orgOwner = person "Właściciel standardu" "Utrzymuje moduł organizacji: ustawienia, blokady, minimum bramek, moduły wymagane i zalecane."
        author = person "Autor modułu" "Pisze i publikuje moduły (manifest ck-module.json), także nowe workflow."

        agentTool = softwareSystem "Narzędzie agentowe" "Claude Code, Codex CLI, Gemini CLI, inne. Czyta skille i instrukcje, wykonuje kroki 'agent'." "Zewnętrzny"
        llm = softwareSystem "Model językowy" "Anthropic, OpenAI, Google. Harness nigdy nie woła go sam." "Zewnętrzny"
        jira = softwareSystem "Jira" "Zgłoszenia." "Zewnętrzny"
        figma = softwareSystem "Figma" "Projekty UI." "Zewnętrzny"
        swagger = softwareSystem "SwaggerHub" "Specyfikacje API." "Zewnętrzny"
        registry = softwareSystem "GitHub Packages" "Rejestr organizacji: pakiet rdzenia i pakiety modułów." "Zewnętrzny"
        ci = softwareSystem "CI (GitHub Actions)" "Tylko deterministyczne komendy, bez AI." "Zewnętrzny"
        repo = softwareSystem "Repozytorium projektu" "Kod, testy, agent.config.json domen." "Zewnętrzny"

        harness = softwareSystem "ck-adlc" "Harness: rdzeń z prymitywami, moduły workflow, integracje, adaptery dostawców, warstwy ustawień." {

            group "Rdzeń (instaluje każdy)" {
                cli = container "CLI rdzenia" "install, update, check, config show, modules, task, next, approve, stop, evidence, risk, guard." "Node 20, jeden plik, .ck-adlc/bin" "Rdzeń" {

                    group "Platforma" {
                        installer = component "Instalator" "install, update, check, uninstall, rollback. Manifest z sumami, kopia zapasowa, .git/info/exclude, tryb prywatny i zespołowy." "TS" "Rdzeń"
                        config = component "Warstwy ustawień" "Scala 6 warstw. Klasy kluczy: default, policy (tylko zaostrza), personal, locked. config show ze źródłem." "TS" "Rdzeń"
                        loader = component "Loader modułów" "Czyta ck-module.json, zależności, zgodność wersji z rdzeniem, sumy, lista dozwolonych źródeł." "TS" "Rdzeń"
                        hooks = component "Punkty hakowe" "Zdarzenia etapów i punktów kontrolnych. Czyste środowisko, limit czasu, format ustaleń." "TS" "Rdzeń"
                        audit = component "Audyt skilli" "Sprawdza skille rdzenia i modułów przed włączeniem i aktualizacją." "TS" "Rdzeń"
                        guards = component "Guardy bazowe" "guard bash, guard paths, guard secrets. Neutralny JSON na wejściu, hook podpina adapter." "TS" "Rdzeń"
                        init = component "Init" "Fakty o repo bez modelu: stos (rejestr detektorów), skrypty, CI, styl commitów. Propozycja komend." "TS" "Rdzeń"
                    }

                    group "Prymitywy harnessu (tylko to, co sprawdza minimum org)" {
                        engine = component "Silnik etapów (next)" "Wykonuje definicję workflow: etap, aktor (script, agent, human), komenda, skill, bramka. Stan tylko z plików. Nie zna faz żadnego workflow." "TS" "Rdzeń"
                        task = component "Zadania" "task start/list/status. Zadanie z workflow albo bez. Magazyn stanu w .ck-adlc-docs/tasks." "TS" "Rdzeń"
                        checkpoints = component "Punkty kontrolne i minimum org" "Standardowe punkty start, before-code, before-done. Workflow mapuje na nie etapy, rdzeń dokłada bramki wymagane przez policy, także bramki z modułów wymaganych przez org." "TS" "Rdzeń"
                        approvals = component "Zgody i stop" "approve --by=human:<id>, stop w stałym kształcie (powód, pytanie, opcje, rekomendacja)." "TS" "Rdzeń"
                        evidence = component "Dowody" "Rekord przebiegów z odciskiem plików, no-run, stale-*. Podsumowanie dowodów dla PR." "TS" "Rdzeń"
                        risk = component "Ryzyko i waga" "Obszary wysokiego ryzyka, słowa wrażliwe, waga light/normal/full, zmiany w testach." "TS" "Rdzeń"
                    }

                    group "Kontrakty z wersją domyślną" {
                        cWorkflow = component "Kontrakt: workflow" "Definicja etapów, bramek, aktorów, mapowanie na punkty kontrolne. Domyślnie: brak workflow, praca swobodna z guardami." "kontrakt" "Kontrakt"
                        cTracker = component "Kontrakt: tracker" "Format ticket.json. Domyślnie: zadanie z pliku .md." "kontrakt" "Kontrakt"
                        cRunner = component "Kontrakt: runner" "Uruchom wybrane testy → red, green, no-run. Domyślnie: komenda i kod wyjścia." "kontrakt" "Kontrakt"
                        cLayout = component "Kontrakt: layout" "Obszary: paths, verify, dependents. Domyślnie: całe repo to jeden obszar." "kontrakt" "Kontrakt"
                        cAdapter = component "Kontrakt: adapter" "Skille, instrukcje, guardy, tiery modeli. Domyślnie: AGENTS.md i .agents/skills." "kontrakt" "Kontrakt"
                    }
                }

                coreSkills = container "Skille rdzenia" "ck-adlc (driver: pyta next i wykonuje krok dowolnego workflow), ck-adlc-init, ck-adlc-modules, adlc-stop." "Markdown, .agents/skills" "Rdzeń,Plik"
                workData = container "Dane pracy" "tasks/<id>: stan, zgody, stopy, dowody; project/PROJECT.md, facts.json; artefakty workflow i modułów." ".ck-adlc-docs (poza gitem)" "Rdzeń,Plik"
                projectConfig = container "Ustawienia projektu" "Warstwa 4: moduły, domyślny workflow, testCommand, mapa ryzyka." "ck-adlc.json (w gicie)" "Ustawienia,Plik"
                personalConfig = container "Preferencje osoby" "Warstwy 5 i 6: styl pracy, własny workflow, adapter, moduły osobiste." "~/.config/ck-adlc, .ck-adlc-docs/local.json" "Ustawienia,Plik"
            }

            group "Moduły/Workflow" {
                wfSdd = container "workflow-sdd" "Dzisiejszy ADLC: intake → spec → plan → tdd → kod → verify → review → pr-body. spec-check, plan-check, brief, skille adlc-spec, adlc-plan. Wymaga lib-anchors i lib-review." "kind: workflow" "Moduł,Workflow" {
                    sddDef = component "Definicja etapów SDD" "workflow.json: etapy, aktorzy, skille, bramki; spec i plan → before-code, pr-body → before-done." "JSON" "Workflow"
                    sddIntake = component "intake i brief" "Brief i gotowość (ready, needs-input, blocked) z ticket.json." "TS" "Workflow"
                    sddSpec = component "spec" "spec-init, spec-check: AC-n z weryfikacją, zakres, Unchanged, flaga, pytania [blocking]." "TS" "Workflow"
                    sddPlan = component "plan" "plan-init, plan-check: zadania per obszar, AC → test, kolejność, importy." "TS" "Workflow"
                    sddTdd = component "tdd" "Red przed kodem, green po kodzie, wyjątki z uzasadnieniem w planie." "TS" "Workflow"
                    sddPr = component "pr-body" "Opis PR z dowodów, sekcja Not proven, --require-complete." "TS" "Workflow"
                    sddSkills = component "Skille SDD" "adlc-spec, adlc-plan, skrót /sdd." "Markdown" "Workflow"
                }
                wfLite = container "workflow-lite" "Bez numeru zadania i bez faz: rozmowa, guardy, na koniec verify i podsumowanie dowodów." "kind: workflow" "Moduł,Workflow"
                wfBugfix = container "workflow-bugfix" "Krótka ścieżka: odtworzenie, test regresji (red), poprawka (green), verify." "kind: workflow" "Moduł,Workflow"
                wfAnchored = container "workflow-anchored-spec" "Kandydat: spec żyjący z kodem, wymagania zakotwiczone w testach i kodzie, wykrywanie dryfu. Definicja do potwierdzenia." "kind: workflow" "Moduł,Workflow,Kandydat"
            }

            group "Moduły/Biblioteki workflow" {
                libAnchors = container "lib-anchors" "Kotwice: identyfikatory wymagań (AC-n, REQ-n) powiązane z testami i kodem, braki, testy pominięte i skupione, dryf. Uogólnione trace." "kind: lib" "Moduł,Lib"
                libReview = container "lib-review" "Review w świeżym kontekście: ustalenia important, minor, pre-existing, najwyżej 2 rundy, kontrola na przyszłość. Skill adlc-review. Bramka review-closed." "kind: lib" "Moduł,Lib"
            }

            group "Moduły/Organizacja" {
                orgModule = container "org-circlek" "Warstwy 2 i 3: ustawienia, blokady, minimum bramek w punktach kontrolnych, moduły wymagane i zalecane." "kind: org" "Moduł,Org"
            }

            group "Moduły/Integracje" {
                trackerJira = container "tracker-jira" "HTML Jiry → ticket.json, szablon story i buga, skill pobrania (MCP lub REST)." "kind: tracker" "Moduł,Integracja"
                trackerGithub = container "tracker-github" "Issues GitHub → ticket.json." "kind: tracker" "Moduł,Integracja"
                designFigma = container "design-figma" "Węzły i teksty z Figmy w briefie i specu." "kind: tracker" "Moduł,Integracja"
            }

            group "Moduły/Stos" {
                runnerJest = container "runner-jest" "Uruchamia testy w Jeście, odczyt wyniku, wykrywa no-run." "kind: runner" "Moduł,Stos"
                runnerVitest = container "runner-vitest" "To samo dla Vitesta." "kind: runner" "Moduł,Stos"
                runnerMaven = container "runner-maven" "JUnit przez Mavena." "kind: runner" "Moduł,Stos"
                layoutNx = container "layout-nx-domains" "Obszary z domains/*/agent/agent.config.json, allowedSharedImports, dependents." "kind: layout" "Moduł,Stos"
            }

            group "Moduły/Sprawdzenia" {
                checkApi = container "check-api-contract" "check, lock, diff kontraktu API." "kind: check" "Moduł,Sprawdzenie"
                checkDoctor = container "check-domain-doctor" "Spójność dokumentacji i konfiguracji domen." "kind: check" "Moduł,Sprawdzenie"
                checkFlags = container "check-flags" "Martwe i stare flagi funkcji." "kind: check" "Moduł,Sprawdzenie"
            }

            group "Moduły/Adaptery dostawców" {
                adClaude = container "adapter-claude" ".claude/skills, wskaźnik w CLAUDE.md, hooki w settings.json, haiku/sonnet/opus." "kind: adapter" "Moduł,Adapter"
                adCodex = container "adapter-codex" "AGENTS.md, katalog skilli Codex, codex exec, mapowanie tierów." "kind: adapter" "Moduł,Adapter"
                adGemini = container "adapter-gemini" "GEMINI.md jako wskaźnik, gemini -p, mapowanie tierów." "kind: adapter" "Moduł,Adapter"
            }

            group "Moduły/Tryby i wiedza" {
                modeAuto = container "mode-auto" "Bez pytania w bramkach dla wagi light i normal, w każdym workflow. Nigdy dla full ani wbrew minimum org." "kind: mode" "Moduł,Tryb"
                modePersonas = container "mode-personas" "Persony, role i cechy z tf, tam gdzie narzędzie ma podagentów." "kind: mode" "Moduł,Tryb"
                guardsExtra = container "guards-extra" "tdd_guard, quality_gate, skill_hint z tf." "kind: mode" "Moduł,Tryb"
                practices = container "practices-base" "grounding, bezpieczeństwo agenta, git workflow, conventional commits." "kind: skills" "Moduł,Wiedza"
                skillsEng = container "skills-*" "Wybrane skille z pack-it, pack-ux, pack-docs." "kind: skills" "Moduł,Wiedza"
            }
        }

        # Ludzie
        dev -> agentTool "Pracuje nad zadaniem"
        dev -> harness.cli "install, modules add, task start, config show"
        dev -> harness.personalConfig "Ustawia styl, workflow i moduły osobiste"
        lead -> harness.projectConfig "Ustala moduły i domyślny workflow"
        orgOwner -> harness.orgModule "Utrzymuje standard i minimum bramek"
        author -> registry "Publikuje moduły"

        # Narzędzie agentowe
        agentTool -> llm "Wysyła prompty"
        agentTool -> harness.coreSkills "Czyta i wykonuje skille rdzenia"
        agentTool -> harness.cli "Uruchamia komendy (next, approve, ...)"
        agentTool -> harness.wfSdd "Czyta skille workflow"
        agentTool -> jira "Pobiera zgłoszenie (MCP)"

        # Rdzeń
        harness.cli -> harness.workData "Czyta stan i zapisuje dowody"
        harness.cli -> registry "Pobiera rdzeń i moduły (npx)"
        harness.cli -> repo "Uruchamia testy, czyta pliki"
        ci -> harness.cli "check, evidence, bramki workflow i modułów"

        # Wewnątrz rdzenia
        harness.cli.task -> harness.cli.engine "Zadanie z wybranym workflow"
        harness.cli.task -> harness.cli.config "Domyślny workflow z warstw"
        harness.cli.engine -> harness.cli.cWorkflow "Definicja etapów"
        harness.cli.engine -> harness.cli.checkpoints "Punkty kontrolne"
        harness.cli.engine -> harness.cli.hooks "Zdarzenia etapów"
        harness.cli.engine -> harness.workData "Stan z plików"
        harness.cli.checkpoints -> harness.cli.config "Minimum bramek (policy)"
        harness.cli.checkpoints -> harness.cli.approvals "Wymagana zgoda człowieka"
        harness.cli.checkpoints -> harness.cli.evidence "Wymagane dowody"
        harness.cli.checkpoints -> harness.cli.risk "Waga zadania"
        harness.cli.evidence -> harness.cli.cRunner "Uruchamia testy"
        harness.libAnchors -> harness.cli.evidence "Stan testów kotwic"
        harness.libReview -> harness.cli.checkpoints "Bramka review-closed (gdy org jej wymaga)"
        harness.libReview -> harness.cli.approvals "Akceptacja ustalenia zamiast poprawki"
        harness.cli.loader -> harness.libAnchors "ładuje"
        harness.cli.loader -> harness.libReview "ładuje"
        harness.wfAnchored -> harness.libAnchors "requires"
        harness.cli.risk -> harness.cli.cLayout "Obszary"
        harness.cli.installer -> harness.cli.loader "Instaluje moduły"
        harness.cli.installer -> harness.cli.cAdapter "Renderuje dla narzędzia"
        harness.cli.loader -> harness.cli.audit "Audyt przed włączeniem"
        harness.cli.loader -> harness.cli.config "Lista modułów z warstw"
        harness.cli.init -> harness.cli.config "Proponuje ustawienia projektu"
        harness.cli.config -> harness.projectConfig "Warstwa 4"
        harness.cli.config -> harness.personalConfig "Warstwy 5, 6"
        harness.cli.config -> harness.orgModule "Warstwy 2, 3"
        agentTool -> harness.cli.guards "Hook przed poleceniem → guard"

        # Rdzeń → moduły przez kontrakty
        harness.cli.cWorkflow -> harness.wfSdd "definicja etapów" "kontrakt: workflow"
        harness.cli.cWorkflow -> harness.wfLite "definicja etapów" "kontrakt: workflow"
        harness.cli.cWorkflow -> harness.wfBugfix "definicja etapów" "kontrakt: workflow"
        harness.cli.cWorkflow -> harness.wfAnchored "definicja etapów" "kontrakt: workflow"
        harness.cli.cTracker -> harness.trackerJira "ticket.json" "kontrakt: tracker"
        harness.cli.cTracker -> harness.trackerGithub "ticket.json" "kontrakt: tracker"
        harness.cli.cTracker -> harness.designFigma "notatki projektu" "kontrakt: tracker"
        harness.cli.cRunner -> harness.runnerJest "uruchom testy" "kontrakt: runner"
        harness.cli.cRunner -> harness.runnerVitest "uruchom testy" "kontrakt: runner"
        harness.cli.cRunner -> harness.runnerMaven "uruchom testy" "kontrakt: runner"
        harness.cli.cLayout -> harness.layoutNx "obszary i granice" "kontrakt: layout"
        harness.cli.hooks -> harness.checkApi "after-verify, pr-body" "hak"
        harness.cli.hooks -> harness.checkDoctor "after-plan" "hak"
        harness.cli.hooks -> harness.checkFlags "before-done" "hak"
        harness.cli.cAdapter -> harness.adClaude "render dla narzędzia" "kontrakt: adapter"
        harness.cli.cAdapter -> harness.adCodex "render dla narzędzia" "kontrakt: adapter"
        harness.cli.cAdapter -> harness.adGemini "render dla narzędzia" "kontrakt: adapter"
        harness.cli.loader -> harness.orgModule "ładuje"
        harness.cli.loader -> harness.modeAuto "ładuje"
        harness.cli.loader -> harness.modePersonas "ładuje"
        harness.cli.loader -> harness.guardsExtra "ładuje"
        harness.cli.loader -> harness.practices "ładuje"
        harness.cli.loader -> harness.skillsEng "ładuje"

        # Wnętrze workflow-sdd → prymitywy rdzenia
        harness.wfSdd.sddDef -> harness.cli.checkpoints "spec i plan → before-code, pr-body → before-done"
        harness.wfSdd.sddIntake -> harness.cli.cTracker "Bierze ticket.json"
        harness.wfSdd.sddSpec -> harness.libAnchors "Rejestruje AC-n"
        harness.wfSdd.sddPlan -> harness.cli.cLayout "Obszary zadań"
        harness.wfSdd.sddPlan -> harness.cli.risk "Waga planu"
        harness.wfSdd.sddPlan -> harness.cli.approvals "Zatwierdzenie planu"
        harness.wfSdd.sddSpec -> harness.cli.approvals "Zatwierdzenie speca"
        harness.wfSdd.sddTdd -> harness.cli.evidence "Red i green z odciskiem"
        harness.wfSdd.sddPr -> harness.cli.evidence "Podsumowanie dowodów"
        harness.wfSdd.sddPr -> harness.libAnchors "Pokrycie AC"
        harness.wfSdd.sddDef -> harness.libReview "Etap review"
        harness.wfSdd.sddPr -> harness.cli.hooks "Sekcje modułów"
        harness.wfSdd.sddSkills -> harness.wfSdd.sddDef "Kroki agenta"

        # Moduły → świat zewnętrzny
        harness.trackerJira -> jira "REST (opcjonalnie)"
        harness.designFigma -> figma "Pobiera węzły"
        harness.checkApi -> swagger "Pobiera spec (sekret zadeklarowany w manifeście)"
        harness.layoutNx -> repo "Czyta agent.config.json"
        harness.adClaude -> agentTool "Konfiguruje: skille, instrukcje, hooki"
        harness.adCodex -> agentTool "Konfiguruje: skille, instrukcje"
        harness.adGemini -> agentTool "Konfiguruje: skille, instrukcje"
        harness.modeAuto -> agentTool "Uruchamia bez okna (claude -p, codex exec)"

        # Przykładowe instalacje (gradacja)
        deploymentEnvironment "Zespół EVAPL" {
            deploymentNode "Repozytorium projektu (Angular, Nx), Claude Code" {
                deploymentNode "1. Rdzeń: każdy" "" "npx @circlek-global/ck-adlc install" {
                    containerInstance harness.cli
                    containerInstance harness.coreSkills
                    containerInstance harness.workData
                }
                deploymentNode "2-3. Organizacja i zespół" "" "wymagane i zalecane, minimum bramek" {
                    containerInstance harness.orgModule
                    containerInstance harness.practices
                    containerInstance harness.guardsExtra
                }
                deploymentNode "4. Projekt" "" "ck-adlc.json w gicie, domyślny workflow: sdd" {
                    containerInstance harness.projectConfig
                    containerInstance harness.wfSdd
                    containerInstance harness.wfBugfix
                    containerInstance harness.libAnchors
                    containerInstance harness.libReview
                    containerInstance harness.trackerJira
                    containerInstance harness.designFigma
                    containerInstance harness.runnerJest
                    containerInstance harness.layoutNx
                    containerInstance harness.checkApi
                    containerInstance harness.adClaude
                }
                deploymentNode "5-6. Osoba" "" "local.json, poza gitem" {
                    containerInstance harness.personalConfig
                    containerInstance harness.skillsEng
                }
            }
        }

        deploymentEnvironment "Ania: Java, Gemini, bez faz" {
            deploymentNode "Repozytorium projektu (Spring, Maven), Gemini CLI" {
                deploymentNode "1. Rdzeń: każdy" "" "npx @circlek-global/ck-adlc install" {
                    containerInstance harness.cli
                    containerInstance harness.coreSkills
                    containerInstance harness.workData
                }
                deploymentNode "2-3. Organizacja i zespół" "" "wymagane i zalecane, minimum bramek" {
                    containerInstance harness.orgModule
                    containerInstance harness.practices
                }
                deploymentNode "4. Projekt" "" "ck-adlc.json w gicie, bez domyślnego workflow" {
                    containerInstance harness.projectConfig
                    containerInstance harness.runnerMaven
                }
                deploymentNode "5-6. Osoba" "" "local.json, poza gitem, workflow: lite" {
                    containerInstance harness.personalConfig
                    containerInstance harness.wfLite
                    containerInstance harness.adGemini
                }
            }
        }
    }

    views {
        systemContext harness "1-Kontekst" "Harness i jego otoczenie. Harness nigdy nie woła modelu sam: robi to narzędzie agentowe." {
            include *
            autoLayout lr
        }

        container harness "2-Rdzen-i-moduly" "Rdzeń (granatowy) i moduły pogrupowane według rodzaju. Workflow to moduły." {
            include *
            exclude "element.type==Person"
            exclude "element.type==SoftwareSystem"
            autoLayout lr 150 40
        }

        component harness.cli "3-Wnetrze-rdzenia" "Platforma, prymitywy harnessu i kontrakty. Rdzeń nie zna faz żadnego workflow. W rdzeniu tylko to, na czym opiera się minimum org." {
            include *
            exclude "element.type==Person"
            exclude "element.type==SoftwareSystem"
            autoLayout lr 120 60
        }

        component harness.wfSdd "4-Workflow-SDD" "Moduł workflow-sdd: dzisiejszy ADLC zbudowany na prymitywach rdzenia." {
            include *
            exclude "element.type==Person"
            exclude "element.type==SoftwareSystem"
            autoLayout lr 120 60
        }

        dynamic harness "5-Przebieg-zadania-SDD" "Zadanie w workflow-sdd. Kolejność bierze silnik rdzenia z definicji modułu, minimum bramek dokłada rdzeń." {
            dev -> agentTool "/ck-adlc EBO-1234 (workflow z warstw: sdd)"
            agentTool -> jira "Pobiera zgłoszenie (MCP)"
            agentTool -> harness.cli "next: etap, aktor, komenda"
            harness.cli -> harness.wfSdd "Definicja etapów, spec-check, plan-check"
            harness.cli -> harness.trackerJira "Zgłoszenie → ticket.json"
            agentTool -> harness.wfSdd "Skille adlc-spec, adlc-plan"
            agentTool -> llm "Spec, plan, testy, kod"
            harness.cli -> harness.runnerJest "tdd red i green, verify"
            harness.cli -> harness.workData "Zgody i dowody"
            autoLayout lr
        }

        deployment harness "Zespół EVAPL" "6a-Instalacja-EVAPL" "Gradacja: rdzeń, organizacja, projekt, osoba. Zespół frontendowy, Claude Code, workflow-sdd." {
            include *
            autoLayout lr
        }

        deployment harness "Ania: Java, Gemini, bez faz" "6b-Instalacja-Java-Gemini" "Ten sam rdzeń i moduł organizacji. Projekt bez workflow, osoba wybiera workflow-lite." {
            include *
            autoLayout lr
        }

        styles {
            element "Element" {
                color #ffffff
                fontSize 22
            }
            element "Deployment Node" {
                background #ffffff
                color #000000
                stroke #0b3d91
            }
            element "Person" {
                shape Person
                background #08427b
            }
            element "Software System" {
                background #1168bd
            }
            element "Zewnętrzny" {
                background #8a8a8a
            }
            element "Rdzeń" {
                background #0b3d91
            }
            element "Kontrakt" {
                background #ffffff
                color #0b3d91
                stroke #0b3d91
                strokeWidth 4
                shape Hexagon
            }
            element "Ustawienia" {
                background #5b6b7f
            }
            element "Plik" {
                shape Cylinder
            }
            element "Moduł" {
                shape RoundedBox
            }
            element "Workflow" {
                background #1565c0
            }
            element "Kandydat" {
                background #90a4ae
                border Dashed
            }
            element "Lib" {
                background #4527a0
            }
            element "Org" {
                background #6a1b9a
            }
            element "Integracja" {
                background #00838f
            }
            element "Stos" {
                background #2e7d32
            }
            element "Sprawdzenie" {
                background #c62828
            }
            element "Adapter" {
                background #ef6c00
            }
            element "Tryb" {
                background #ad1457
            }
            element "Wiedza" {
                background #5d4037
            }
            relationship "Relationship" {
                fontSize 20
            }
        }
    }
}
