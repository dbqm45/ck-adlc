workspace "ck-adlc" "Harness: small core, module-* modules, /ck:* commands, three settings layers. Draft for decision, version 4, 17 Dec 2026." {

    !identifiers hierarchical

    model {
        properties {
            "structurizr.groupSeparator" "/"
        }

        dev = person "Developer" "Works in the chosen agent tool with /ck:* commands. Sets their own preferences and adds modules."
        lead = person "Project team" "Sets modules, default work types, autonomy ceilings and locks in adlc.config.json."
        author = person "Module author" "Writes module-* modules (ck-module.json manifest, scripts in Python stdlib)."

        agentTool = softwareSystem "Agent tool" "Claude Code, Codex CLI, Gemini CLI. Reads skills and commands, performs the agent's steps." "External"
        llm = softwareSystem "Language model" "Anthropic, OpenAI, Google. The harness never calls it itself." "External"
        jira = softwareSystem "Jira" "Tickets." "External"
        figma = softwareSystem "Figma" "UI designs." "External"
        orgGit = softwareSystem "Organization git repo" "The ck-adlc package and modules (uv tool install, ck module add)." "External"
        ci = softwareSystem "CI (GitHub Actions)" "Deterministic commands only, no AI." "External"
        repo = softwareSystem "Project repository" "Code, tests, specs (docs/specs)." "External"

        harness = softwareSystem "ck-adlc" "Harness: small core and module-* modules." {

            group "Core (installed by everyone)" {
                cli = container "ck (core)" "ck install, update, info, uninstall, config, module; skill namespace; adapters; safety minimum." "Python 3.10+ stdlib" "Core" {
                    lifecycle = component "Installation and lifecycle" "install, update (backup, rollback), info (diagnosis), uninstall. Manifest with checksums, .git/info/exclude." "Python" "Core"
                    config = component "Settings (4 layers)" "core → organization → project → person. deep_merge, locked, enforced, lists only narrowed. ck config shows the value and the layer." "Python" "Core"
                    modules = component "Module manager" "ck module list, add, remove, update. ck-module.json: name, type, core, requires, provides. Modules required by the project." "Python" "Core"
                    skills = component "Skill namespace and visibility" "ck- prefix, only skills of enabled modules, disable-model-invocation, name_only_prefixes, skill audit." "Python" "Core"
                    adapters = component "Provider adapters" "Claude (.claude, plugin /ck:*), Codex (AGENTS.md), Gemini (.gemini/commands/ck). Tiers fast, std, deep." "Python" "Core"
                    safety = component "Safety minimum" "Block in AGENTS.md, secret scan (git pre-commit), command and path guards through adapter hooks." "Python" "Core"
                    init = component "Init" "Repo facts without a model: stack, scripts, CI, commit style. Proposed adlc.config.json." "Python" "Core"
                }
                coreSkills = container "Core commands and skills" "/ck (conversation in the harness), /ck:init, /ck:module, /ck:help." "Markdown, .agents/skills/ck-*" "Core,File"
                orgPolicy = container "Organization policy" "Layer 2: defaults (recommendations) and enforced (allowed models, module sources, guard minimum, required modules). Referenced by extends (ADR-0006)." "adlc.org.json or github:org/repo/file@version" "Settings,File"
                projectConfig = container "Project settings" "Layer 3: enabled and required modules, work types per ticket kind, sdd variant, autonomy ceilings, locked." "adlc.config.json" "Settings,File"
                personalConfig = container "Person settings" "Layer 4: adapter, default autonomy, favorite types, language, personal modules." "~/.ck-adlc/config.json, .ck-adlc/me.json" "Settings,File"
            }

            group "Modules/Task work" {
                workflow = container "module-workflow" "/ck:work, /ck:dev --sdd, /ck:bugfix, /ck:quick, /ck:research. Stage engine, approvals, STOP, evidence, risk and weight." "type: workflow" "Module,Workflow" {
                    router = component "/ck:work router" "Recognizes the input, rates ambiguity, verifiability and reach; picks the type and mode; one sentence of justification; asks at most once." "Python + skill" "Workflow"
                    types = component "Work types" "sdd (first, anchored, as-source), bugfix (with escalation), quick (size limit), research (no code). Definitions in types/*.json." "JSON" "Workflow"
                    engine = component "Stage engine" "ck next: stage, actor (script, agent, human), command, skill, gate. State from files only." "Python" "Workflow"
                    autonomy = component "Mode axes" "Planning: none, plan, spec. Autonomy: step, gates, auto. Ceilings from the project and the weight." "Python" "Workflow"
                    approvals = component "Approvals and STOP" "ck approve --by=human, STOP in a fixed shape, at most 2 fix attempts per gate." "Python" "Workflow"
                    evidence = component "Evidence" "Test runs with a file fingerprint, no-run, stale-*, summary for the PR." "Python" "Workflow"
                    risk = component "Risk and weight" "High-risk areas, sensitive words, weakened tests, weight light, normal, full." "Python" "Workflow"
                    tasks = component "Tasks" "ck task start, list, status. State in .ck-adlc-docs/tasks/<id>." "Python" "Workflow"
                }
                anchors = container "module-anchors" "AC-n ↔ test anchors, spec deltas, drift, [replaces KEY AC-n]. For sdd anchored and as-source." "type: workflow" "Module,Workflow"
            }

            group "Modules/Review (no modes)" {
                review = container "module-review" "/ck:code-review and the review stage in workflow. Fixed lenses: correctness, risk, simplicity. The weight changes the number of lenses. review-closed gate." "type: review" "Module,Review"
            }

            group "Modules/Integrations and stack" {
                mJira = container "module-jira" "Ticket → ticket.json (MCP or REST)." "type: tracker" "Module,Integration"
                mFigma = container "module-figma" "Nodes and texts from Figma in the brief." "type: design" "Module,Integration"
                mNx = container "module-nx" "Areas from Nx domains, import boundaries." "type: stack" "Module,Stack"
                mJest = container "module-jest" "Test runner and result reading." "type: stack" "Module,Stack"
                mJava = container "module-java" "Maven, JUnit." "type: stack" "Module,Stack"
            }

            group "Modules/Design and knowledge" {
                productDesign = container "module-product-design" "/ck:product-design: from idea to PRD and criteria." "type: design" "Module,Knowledge"
                practices = container "module-practices" "Grounding, git workflow, conventional commits from tf." "type: knowledge" "Module,Knowledge"
            }

        }

        # People
        dev -> agentTool "/ck, /ck:work, /ck:code-review"
        dev -> harness.cli "ck install, ck config, ck module add"
        dev -> harness.personalConfig "Preferences"
        lead -> harness.projectConfig "Modules, types, ceilings, locks"
        author -> orgGit "Publishes modules"

        # Agent tool
        agentTool -> llm "Prompts"
        agentTool -> harness.coreSkills "Reads core commands and skills"
        agentTool -> harness.workflow "Reads workflow commands and skills, calls ck next"
        agentTool -> harness.review "Reads the review skill"

        # Core
        harness.cli -> orgGit "Fetches the core and modules"
        harness.cli -> repo "Reads repo facts"
        ci -> harness.cli "ck info, module gates"

        # Core internals
        harness.cli.lifecycle -> harness.cli.modules "Installs built-in and required modules"
        harness.cli.lifecycle -> harness.cli.adapters "Renders for the tool"
        harness.cli.modules -> harness.cli.config "Module list from the layers"
        harness.cli.modules -> harness.cli.skills "Registers the module's skills and commands"
        harness.cli.skills -> harness.cli.adapters "Skills and commands to generate"
        harness.cli.safety -> harness.cli.adapters "Hooks where the tool has them"
        harness.cli.init -> harness.cli.config "Proposes project settings"
        harness.cli.config -> harness.orgPolicy "Layer 2"
        harness.cli.config -> harness.projectConfig "Layer 3"
        harness.cli.config -> harness.personalConfig "Layer 4"
        harness.cli.adapters -> agentTool "Generates .claude, AGENTS.md, .gemini"
        agentTool -> harness.cli.safety "Hook before a command → guard"

        # Core → modules (manifest)
        harness.cli.modules -> harness.workflow "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.review "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.anchors "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.mJira "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.mFigma "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.mNx "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.mJest "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.mJava "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.productDesign "loads" "ck-module.json" "Loads"
        harness.cli.modules -> harness.practices "loads" "ck-module.json" "Loads"
        harness.projectConfig -> harness.orgPolicy "extends"

        # module-workflow internals
        harness.workflow.router -> harness.workflow.types "Picks the type"
        harness.workflow.router -> harness.workflow.autonomy "Picks the mode"
        harness.workflow.router -> harness.workflow.risk "Task weight"
        harness.workflow.router -> harness.mJira "Ticket → ticket.json"
        harness.workflow.tasks -> harness.workflow.engine "Task with a type"
        harness.workflow.engine -> harness.workflow.types "Stage definitions"
        harness.workflow.engine -> harness.workflow.approvals "Human gates"
        harness.workflow.engine -> harness.workflow.evidence "Evidence gates"
        harness.workflow.engine -> harness.review "Review stage (always when code changes)"
        harness.workflow.autonomy -> harness.workflow.approvals "step, gates or auto (STOP instead of a question)"
        harness.workflow.autonomy -> harness.cli.config "Ceilings from the project (locked)"
        harness.workflow.risk -> harness.workflow.autonomy "The weight lowers the ceiling"
        harness.workflow.risk -> harness.mNx "Areas"
        harness.workflow.evidence -> harness.mJest "Runs tests"
        harness.workflow.types -> harness.anchors "sdd anchored, as-source"
        harness.review -> harness.workflow.risk "Weight → number of lenses"
        harness.anchors -> harness.workflow.evidence "Anchor test state"
        harness.anchors -> repo "docs/specs"

        # Modules → outside world
        harness.mJira -> jira "REST (optional)"
        harness.mFigma -> figma "Fetches nodes"
        harness.mJest -> repo "Runs tests"
        harness.mJava -> repo "Runs tests"

        # Example installations (three layers)
        deploymentEnvironment "EVAPL team" {
            deploymentNode "Repository (Angular, Nx), Claude Code" {
                deploymentNode "1. Core: everyone" "" "uv tool install ck-adlc; ck install" {
                    containerInstance harness.cli
                    containerInstance harness.coreSkills
                }
                deploymentNode "2. Project" "" "adlc.config.json: sdd first for stories, bugfix for bugs, review required" {
                    containerInstance harness.projectConfig
                    containerInstance harness.workflow
                    containerInstance harness.review
                    containerInstance harness.mJira
                    containerInstance harness.mNx
                    containerInstance harness.mJest
                    containerInstance harness.mFigma
                }
                deploymentNode "3. Person" "" "~/.ck-adlc/config.json: autonomy gates" {
                    containerInstance harness.personalConfig
                    containerInstance harness.practices
                }
            }
        }

        deploymentEnvironment "Ania: Java, Gemini" {
            deploymentNode "Repository (Spring, Maven), Gemini CLI" {
                deploymentNode "1. Core: everyone" "" "uv tool install ck-adlc; ck install" {
                    containerInstance harness.cli
                    containerInstance harness.coreSkills
                }
                deploymentNode "2. Project" "" "adlc.config.json: sdd anchored, specs in docs/specs, review required" {
                    containerInstance harness.projectConfig
                    containerInstance harness.workflow
                    containerInstance harness.anchors
                    containerInstance harness.review
                    containerInstance harness.mJava
                }
                deploymentNode "3. Person" "" "~/.ck-adlc/config.json: adapter gemini, autonomy auto, task → quick" {
                    containerInstance harness.personalConfig
                    containerInstance harness.productDesign
                }
            }
        }
    }

    views {
        systemContext harness "1-Context" "The harness and its surroundings. The harness never calls the model itself: the agent tool does." {
            include *
            autoLayout lr
        }

        container harness "2-Core-and-modules" "Small core (navy) and module-* modules. Task work and review are modules." {
            include *
            exclude "element.type==Person"
            exclude "element.type==SoftwareSystem"
            autoLayout lr 150 40
        }

        component harness.cli "3-Core-internals" "Core: installation, settings, modules, skill namespace, adapters, safety minimum. It knows no way of working." {
            include harness.cli.lifecycle harness.cli.config harness.cli.modules harness.cli.skills harness.cli.adapters harness.cli.safety harness.cli.init
            include harness.orgPolicy harness.projectConfig harness.personalConfig agentTool harness.workflow harness.review
            exclude "harness.workflow -> harness.review"
            exclude "harness.review -> harness.workflow"
            exclude "agentTool -> harness.workflow"
            exclude "agentTool -> harness.review"
            autoLayout lr 120 60
        }

        component harness.workflow "4-Module-workflow" "module-workflow: router, work types, mode axes, stage engine and primitives. Review always from module-review." {
            include *
            exclude "element.type==Person"
            exclude "element.type==SoftwareSystem"
            exclude "relationship.tag==Loads"
            autoLayout lr 120 60
        }

        dynamic harness "5-ck-work-flow" "/ck:work EBO-1234: the router picks sdd first (from the project), autonomy gates (from the person, within the project ceilings), review always at the end." {
            dev -> agentTool "/ck:work EBO-1234"
            agentTool -> harness.workflow "Router: story, unclear criteria → sdd first, gates (one sentence)"
            harness.workflow -> harness.mJira "Ticket → ticket.json"
            agentTool -> llm "Spec, plan, tests, code"
            harness.workflow -> harness.mJest "Red and green, evidence"
            harness.workflow -> harness.review "Review stage: lenses by weight"
            agentTool -> harness.review "Review in a fresh context"
            autoLayout lr
        }

        deployment harness "EVAPL team" "6a-Install-EVAPL" "Three layers: core, project, person. Frontend, Claude Code, sdd first." {
            include *
            autoLayout lr
        }

        deployment harness "Ania: Java, Gemini" "6b-Install-Java-Gemini" "The same core. Project: sdd anchored. Person: Gemini, autonomy auto, small tasks as quick." {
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
            element "External" {
                background #8a8a8a
            }
            element "Core" {
                background #0b3d91
            }
            element "Settings" {
                background #5b6b7f
            }
            element "File" {
                shape Cylinder
            }
            element "Module" {
                shape RoundedBox
            }
            element "Workflow" {
                background #1565c0
            }
            element "Review" {
                background #c62828
            }
            element "Candidate" {
                background #90a4ae
                border Dashed
            }
            element "Integration" {
                background #00838f
            }
            element "Stack" {
                background #2e7d32
            }
            element "Knowledge" {
                background #5d4037
            }
            relationship "Relationship" {
                fontSize 20
            }
        }
    }
}
