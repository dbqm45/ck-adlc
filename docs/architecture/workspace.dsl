workspace "ck-adlc" "Harness: mały rdzeń, moduły module-*, komendy /ck:*, trzy warstwy ustawień. Szkic do decyzji, wersja 4, 17 gru 2026." {

    !identifiers hierarchical

    model {
        properties {
            "structurizr.groupSeparator" "/"
        }

        dev = person "Programista" "Pracuje w wybranym narzędziu agentowym komendami /ck:*. Ustawia własne preferencje i dokłada moduły."
        lead = person "Zespół projektu" "Ustala moduły, domyślne typy pracy, sufity autonomii i blokady w adlc.config.json."
        author = person "Autor modułu" "Pisze moduły module-* (manifest ck-module.json, skrypty w Pythonie stdlib)."

        agentTool = softwareSystem "Narzędzie agentowe" "Claude Code, Codex CLI, Gemini CLI. Czyta skille i komendy, wykonuje kroki agenta." "Zewnętrzny"
        llm = softwareSystem "Model językowy" "Anthropic, OpenAI, Google. Harness nigdy nie woła go sam." "Zewnętrzny"
        jira = softwareSystem "Jira" "Zgłoszenia." "Zewnętrzny"
        figma = softwareSystem "Figma" "Projekty UI." "Zewnętrzny"
        orgGit = softwareSystem "Repo git organizacji" "Pakiet ck-adlc i moduły (uv tool install, ck module add)." "Zewnętrzny"
        ci = softwareSystem "CI (GitHub Actions)" "Tylko deterministyczne komendy, bez AI." "Zewnętrzny"
        repo = softwareSystem "Repozytorium projektu" "Kod, testy, specy (docs/specs)." "Zewnętrzny"

        harness = softwareSystem "ck-adlc" "Harness: mały rdzeń i moduły module-*." {

            group "Rdzeń (instaluje każdy)" {
                cli = container "ck (rdzeń)" "ck install, update, info, uninstall, config, module; namespace skilli; adaptery; minimum bezpieczeństwa." "Python 3.10+ stdlib" "Rdzeń" {
                    lifecycle = component "Instalacja i cykl życia" "install, update (backup, rollback), info (diagnoza), uninstall. Manifest z sumami, .git/info/exclude." "Python" "Rdzeń"
                    config = component "Ustawienia (4 warstwy)" "rdzeń → organizacja → projekt → osoba. deep_merge, locked, enforced, listy tylko zwężane. ck config pokazuje wartość i warstwę." "Python" "Rdzeń"
                    modules = component "Menedżer modułów" "ck module list, add, remove, update. ck-module.json: name, type, core, requires, provides. Moduły wymagane przez projekt." "Python" "Rdzeń"
                    skills = component "Namespace i widoczność skilli" "Prefiks ck-, tylko skille włączonych modułów, disable-model-invocation, name_only_prefixes, audyt skilli." "Python" "Rdzeń"
                    adapters = component "Adaptery dostawców" "Claude (.claude, plugin /ck:*), Codex (AGENTS.md), Gemini (.gemini/commands/ck). Tiery fast, std, deep." "Python" "Rdzeń"
                    safety = component "Minimum bezpieczeństwa" "Blok w AGENTS.md, skan sekretów (git pre-commit), guardy poleceń i ścieżek przez hooki adaptera." "Python" "Rdzeń"
                    init = component "Init" "Fakty o repo bez modelu: stos, skrypty, CI, styl commitów. Propozycja adlc.config.json." "Python" "Rdzeń"
                }
                coreSkills = container "Komendy i skille rdzenia" "/ck (rozmowa w harnessie), /ck:init, /ck:module, /ck:help." "Markdown, .agents/skills/ck-*" "Rdzeń,Plik"
                orgPolicy = container "Polityka organizacji" "Warstwa 2: defaults (zalecenia) i enforced (dozwolone modele, źródła modułów, minimum guardów, moduły wymagane). Wskazywana przez extends (ADR-0006)." "adlc.org.json albo github:org/repo/plik@wersja" "Ustawienia,Plik"
                projectConfig = container "Ustawienia projektu" "Warstwa 3: moduły włączone i wymagane, typy pracy per rodzaj zgłoszenia, wariant sdd, sufity autonomii, locked." "adlc.config.json" "Ustawienia,Plik"
                personalConfig = container "Ustawienia osoby" "Warstwa 4: adapter, domyślna autonomia, ulubione typy, język, moduły osobiste." "~/.ck-adlc/config.json, .ck-adlc/me.json" "Ustawienia,Plik"
            }

            group "Moduły/Praca nad zadaniami" {
                workflow = container "module-workflow" "/ck:work, /ck:dev --sdd, /ck:bugfix, /ck:quick, /ck:research. Silnik etapów, zgody, STOP, dowody, ryzyko i waga." "type: workflow" "Moduł,Workflow" {
                    router = component "Router /ck:work" "Rozpoznaje wejście, ocenia niejasność, sprawdzalność i zasięg; wybiera typ i tryb; jedno zdanie uzasadnienia; pyta najwyżej raz." "Python + skill" "Workflow"
                    types = component "Typy pracy" "sdd (first, anchored, as-source), bugfix (z eskalacją), quick (limit rozmiaru), research (bez kodu). Definicje w types/*.json." "JSON" "Workflow"
                    engine = component "Silnik etapów" "ck next: etap, aktor (script, agent, human), komenda, skill, bramka. Stan tylko z plików." "Python" "Workflow"
                    autonomy = component "Osie trybu" "Planowanie: none, plan, spec. Autonomia: step, gates, auto. Sufity z projektu i wagi." "Python" "Workflow"
                    approvals = component "Zgody i STOP" "ck approve --by=human, STOP w stałym kształcie, najwyżej 2 próby naprawy na bramkę." "Python" "Workflow"
                    evidence = component "Dowody" "Przebiegi testów z odciskiem plików, no-run, stale-*, podsumowanie do PR." "Python" "Workflow"
                    risk = component "Ryzyko i waga" "Obszary wysokiego ryzyka, słowa wrażliwe, osłabione testy, waga light, normal, full." "Python" "Workflow"
                    tasks = component "Zadania" "ck task start, list, status. Stan w .ck-adlc-docs/tasks/<id>." "Python" "Workflow"
                }
                anchors = container "module-anchors" "Kotwice AC-n ↔ testy, delty speca, dryf, [replaces KEY AC-n]. Dla sdd anchored i as-source." "type: workflow" "Moduł,Workflow"
            }

            group "Moduły/Review (bez trybów)" {
                review = container "module-review" "/ck:code-review i etap review w workflow. Stałe soczewki: poprawność, ryzyko, prostota. Waga zmienia liczbę soczewek. Bramka review-closed." "type: review" "Moduł,Review"
            }

            group "Moduły/Integracje i stos" {
                mJira = container "module-jira" "Zgłoszenie → ticket.json (MCP albo REST)." "type: tracker" "Moduł,Integracja"
                mFigma = container "module-figma" "Węzły i teksty z Figmy w briefie." "type: design" "Moduł,Integracja"
                mNx = container "module-nx" "Obszary z domen Nx, granice importów." "type: stack" "Moduł,Stos"
                mJest = container "module-jest" "Runner testów i odczyt wyniku." "type: stack" "Moduł,Stos"
                mJava = container "module-java" "Maven, JUnit." "type: stack" "Moduł,Stos"
            }

            group "Moduły/Projektowanie i wiedza" {
                productDesign = container "module-product-design" "/ck:product-design: od pomysłu do PRD i kryteriów." "type: design" "Moduł,Wiedza"
                practices = container "module-practices" "Grounding, git workflow, conventional commits z tf." "type: knowledge" "Moduł,Wiedza"
            }

        }

        # Ludzie
        dev -> agentTool "/ck, /ck:work, /ck:code-review"
        dev -> harness.cli "ck install, ck config, ck module add"
        dev -> harness.personalConfig "Preferencje"
        lead -> harness.projectConfig "Moduły, typy, sufity, blokady"
        author -> orgGit "Publikuje moduły"

        # Narzędzie agentowe
        agentTool -> llm "Prompty"
        agentTool -> harness.coreSkills "Czyta komendy i skille rdzenia"
        agentTool -> harness.workflow "Czyta komendy i skille workflow, woła ck next"
        agentTool -> harness.review "Czyta skill review"

        # Rdzeń
        harness.cli -> orgGit "Pobiera rdzeń i moduły"
        harness.cli -> repo "Czyta fakty o repo"
        ci -> harness.cli "ck info, bramki modułów"

        # Wnętrze rdzenia
        harness.cli.lifecycle -> harness.cli.modules "Instaluje moduły wbudowane i wymagane"
        harness.cli.lifecycle -> harness.cli.adapters "Renderuje dla narzędzia"
        harness.cli.modules -> harness.cli.config "Lista modułów z warstw"
        harness.cli.modules -> harness.cli.skills "Rejestruje skille i komendy modułu"
        harness.cli.skills -> harness.cli.adapters "Skille i komendy do wygenerowania"
        harness.cli.safety -> harness.cli.adapters "Hooki tam, gdzie narzędzie je ma"
        harness.cli.init -> harness.cli.config "Proponuje ustawienia projektu"
        harness.cli.config -> harness.orgPolicy "Warstwa 2"
        harness.cli.config -> harness.projectConfig "Warstwa 3"
        harness.cli.config -> harness.personalConfig "Warstwa 4"
        harness.cli.adapters -> agentTool "Generuje .claude, AGENTS.md, .gemini"
        agentTool -> harness.cli.safety "Hook przed poleceniem → guard"

        # Rdzeń → moduły (manifest)
        harness.cli.modules -> harness.workflow "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.review "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.anchors "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.mJira "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.mFigma "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.mNx "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.mJest "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.mJava "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.productDesign "ładuje" "ck-module.json" "Ładuje"
        harness.cli.modules -> harness.practices "ładuje" "ck-module.json" "Ładuje"
        harness.projectConfig -> harness.orgPolicy "extends"

        # Wnętrze module-workflow
        harness.workflow.router -> harness.workflow.types "Wybiera typ"
        harness.workflow.router -> harness.workflow.autonomy "Wybiera tryb"
        harness.workflow.router -> harness.workflow.risk "Waga zadania"
        harness.workflow.router -> harness.mJira "Zgłoszenie → ticket.json"
        harness.workflow.tasks -> harness.workflow.engine "Zadanie z typem"
        harness.workflow.engine -> harness.workflow.types "Definicja etapów"
        harness.workflow.engine -> harness.workflow.approvals "Bramki człowieka"
        harness.workflow.engine -> harness.workflow.evidence "Bramki dowodów"
        harness.workflow.engine -> harness.review "Etap review (zawsze, gdy zmiana kodu)"
        harness.workflow.autonomy -> harness.workflow.approvals "step, gates albo auto (STOP zamiast pytania)"
        harness.workflow.autonomy -> harness.cli.config "Sufity z projektu (locked)"
        harness.workflow.risk -> harness.workflow.autonomy "Waga obniża sufit"
        harness.workflow.risk -> harness.mNx "Obszary"
        harness.workflow.evidence -> harness.mJest "Uruchamia testy"
        harness.workflow.types -> harness.anchors "sdd anchored, as-source"
        harness.review -> harness.workflow.risk "Waga → liczba soczewek"
        harness.anchors -> harness.workflow.evidence "Stan testów kotwic"
        harness.anchors -> repo "docs/specs"

        # Moduły → świat zewnętrzny
        harness.mJira -> jira "REST (opcjonalnie)"
        harness.mFigma -> figma "Pobiera węzły"
        harness.mJest -> repo "Uruchamia testy"
        harness.mJava -> repo "Uruchamia testy"

        # Przykładowe instalacje (trzy warstwy)
        deploymentEnvironment "Zespół EVAPL" {
            deploymentNode "Repozytorium (Angular, Nx), Claude Code" {
                deploymentNode "1. Rdzeń: każdy" "" "uv tool install ck-adlc; ck install" {
                    containerInstance harness.cli
                    containerInstance harness.coreSkills
                }
                deploymentNode "2. Projekt" "" "adlc.config.json: sdd first dla story, bugfix dla bugów, review wymagane" {
                    containerInstance harness.projectConfig
                    containerInstance harness.workflow
                    containerInstance harness.review
                    containerInstance harness.mJira
                    containerInstance harness.mNx
                    containerInstance harness.mJest
                    containerInstance harness.mFigma
                }
                deploymentNode "3. Osoba" "" "~/.ck-adlc/config.json: autonomia gates" {
                    containerInstance harness.personalConfig
                    containerInstance harness.practices
                }
            }
        }

        deploymentEnvironment "Ania: Java, Gemini" {
            deploymentNode "Repozytorium (Spring, Maven), Gemini CLI" {
                deploymentNode "1. Rdzeń: każdy" "" "uv tool install ck-adlc; ck install" {
                    containerInstance harness.cli
                    containerInstance harness.coreSkills
                }
                deploymentNode "2. Projekt" "" "adlc.config.json: sdd anchored, specy w docs/specs, review wymagane" {
                    containerInstance harness.projectConfig
                    containerInstance harness.workflow
                    containerInstance harness.anchors
                    containerInstance harness.review
                    containerInstance harness.mJava
                }
                deploymentNode "3. Osoba" "" "~/.ck-adlc/config.json: adapter gemini, autonomia auto, task → quick" {
                    containerInstance harness.personalConfig
                    containerInstance harness.productDesign
                }
            }
        }
    }

    views {
        systemContext harness "1-Kontekst" "Harness i jego otoczenie. Harness nigdy nie woła modelu sam: robi to narzędzie agentowe." {
            include *
            autoLayout lr
        }

        container harness "2-Rdzen-i-moduly" "Mały rdzeń (granatowy) i moduły module-*. Praca nad zadaniami i review to moduły." {
            include *
            exclude "element.type==Person"
            exclude "element.type==SoftwareSystem"
            autoLayout lr 150 40
        }

        component harness.cli "3-Wnetrze-rdzenia" "Rdzeń: instalacja, ustawienia, moduły, namespace skilli, adaptery, minimum bezpieczeństwa. Nie zna żadnego sposobu pracy." {
            include harness.cli.lifecycle harness.cli.config harness.cli.modules harness.cli.skills harness.cli.adapters harness.cli.safety harness.cli.init
            include harness.orgPolicy harness.projectConfig harness.personalConfig agentTool harness.workflow harness.review
            exclude "harness.workflow -> harness.review"
            exclude "harness.review -> harness.workflow"
            exclude "agentTool -> harness.workflow"
            exclude "agentTool -> harness.review"
            autoLayout lr 120 60
        }

        component harness.workflow "4-Module-workflow" "module-workflow: router, typy pracy, osie trybu, silnik etapów i prymitywy. Review zawsze z module-review." {
            include *
            exclude "element.type==Person"
            exclude "element.type==SoftwareSystem"
            exclude "relationship.tag==Ładuje"
            autoLayout lr 120 60
        }

        dynamic harness "5-Przebieg-ck-work" "/ck:work EBO-1234: router wybiera sdd first (z projektu), autonomia gates (z osoby, w sufitach projektu), review na końcu zawsze." {
            dev -> agentTool "/ck:work EBO-1234"
            agentTool -> harness.workflow "Router: story, niejasne kryteria → sdd first, gates (jedno zdanie)"
            harness.workflow -> harness.mJira "Zgłoszenie → ticket.json"
            agentTool -> llm "Spec, plan, testy, kod"
            harness.workflow -> harness.mJest "Red i green, dowody"
            harness.workflow -> harness.review "Etap review: soczewki według wagi"
            agentTool -> harness.review "Recenzja w świeżym kontekście"
            autoLayout lr
        }

        deployment harness "Zespół EVAPL" "6a-Instalacja-EVAPL" "Trzy warstwy: rdzeń, projekt, osoba. Frontend, Claude Code, sdd first." {
            include *
            autoLayout lr
        }

        deployment harness "Ania: Java, Gemini" "6b-Instalacja-Java-Gemini" "Ten sam rdzeń. Projekt: sdd anchored. Osoba: Gemini, autonomia auto, drobne taski jako quick." {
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
            element "Review" {
                background #c62828
            }
            element "Kandydat" {
                background #90a4ae
                border Dashed
            }
            element "Integracja" {
                background #00838f
            }
            element "Stos" {
                background #2e7d32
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
