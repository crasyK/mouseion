"""Q5 rules for the 19 specialized originals (cross-harness study addendum, 2026-12-10; docs/study/specialized.md;
round S3, Skyvern, R&D-Agent, DeerFlow and DB-GPT, added the same day).

Adds product scopes and per-original rules to q5_rules (the coding study's fixed rules, unchanged), written the same
way: global word rules first, per-original rules from reading each original's directory listing and the files of the
folders where its loop lives. Import this module instead of q5_rules to classify both sets."""
# The private collection's entries are left out of this public copy; the full-set version is private/tools/atlas/q5_rules_specialized.py.full-set.
import q5_rules as R
from q5_rules import LOOP, BORDER, category, in_product  # noqa: F401  (category and in_product read R.E / R.PRODUCT)

SPECIALIZED = ["aide", "browser-use", "pine", "open-deep-research", "nod", "pr-agent", "little-coder", "vanna",
               "agentlab", "stagehand", "gpt-researcher", "storm", "dr-tulu2", "chatdev", "prospero",
               "rd-agent", "deerflow", "dbgpt"]

R.PRODUCT.update({
    "aide": ["aide/"],                                   # the wheel's package (sample_results/ is example output)
    "browser-use": ["browser_use/"],                     # the PyPI package
    "pine": ["src/", "bin/", "mcp/", "sandbox-bin/", "scripts/", "packaging/"],  # the daemon; desktop/, mobile/, web/, extension/ are separate apps
    "open-deep-research": ["src/open_deep_research/", "src/security/"],          # src/legacy/ is the older implementation
    "nod": ["src/", "scripts/", "public/", "deployment/", "vite.config.ts"],     # the web app; desktop/ is the separate Electron app
    "pr-agent": ["pr_agent/"],                           # the PyPI package
    "little-coder": ["bin/", "scripts/", "skills/", ".pi/extensions/"],         # package.json `files` (vendor/ left out as vendored)
    "vanna": ["src/vanna/"],                             # the PyPI package; frontends/ is the separate web component
    "agentlab": ["src/agentlab/"],                       # the PyPI package
    "stagehand": ["packages/sdk-ts/", "packages/extension/", "packages/protocol/", "packages/shared/"],  # the npm package and the extension it drives
    "gpt-researcher": ["gpt_researcher/"],               # the PyPI package (poetry's default: the package named after the project)
    "storm": ["knowledge_storm/"],                       # the PyPI package
    "dr-tulu2": ["drtulu2-client/"],                     # the client the entry rebuilds; drtulu2-training/ is the training code
    "chatdev": None,                                     # run from the repository: backend, workflow runtime and web console
    "prospero": None,                                    # one executable from src/ and ariel/ (its terminal emulator)
    "rd-agent": ["rdagent/"],                            # the PyPI package (the sdist's web/ is a separate front end)
    "deerflow": ["backend/packages/harness/", "backend/packages/extension-api/", "skills/public/"],  # the embedded client the entry runs (deerflow-harness) and the skills it reads; backend/app (gateway, channels) and frontend/ are the separate server and web app
    "dbgpt": ["packages/dbgpt-core/", "packages/dbgpt-app/", "packages/dbgpt-serve/", "packages/dbgpt-ext/", "packages/dbgpt-sandbox/", "web/"],  # the server the entry runs, its packages, and the web UI it serves (static/web)
})

# ---- per-original rules, written while reading the directory listings and the loop folders' files (2026-12-10) ----
E = R.E
E["aide"] = [
    (r"^aide/(agent|journal)\.py$", "agent"),            # the tree search: draft/debug/improve, node choice, the journal
    (r"^aide/interpreter\.py$", "sandbox"),              # runs the model's script
    (r"^aide/backend/", "provider"),
    (r"^aide/utils/(data_preview|response)\.py$", "prompt"),  # the data preview and the reply's code extraction for the next request
    (r"^aide/utils/(viz_templates|tree_export)", "ui"), (r"^aide/webui/", "ui"),
    (r"^aide/(run|__init__)\.py$|^aide/utils/(config|__init__)\.py$", "config"),
]
E["browser-use"] = [
    (r"^browser_use/agent/views\.py$", "core"),
    (r"^browser_use/agent/judge\.py$", "side"),
    (r"^browser_use/(ax|domains|search)\.py$", "connector"),  # the browser's page serializer and site helpers: browser automation
    (r"^browser_use/legacy\.py$", "other"),
    (r"^browser_use/repl/(session|worker)\.py$", "tool"),     # the python tool's REPL: runs the model's code, makes the cell's result text
    (r"^browser_use/(__init__|exceptions|utils)\.py$", "util"),
]
E["pine"] = [
    (r"^src/agents\.ts$|^src/(actions|goals|swarm|handover|programs)\.ts$", "agent"),
    (r"^src/(ask|decisions|router|systemone)\.ts$", "side"),   # decision models and route calls: one-off model requests
    (r"^src/(catalogue|agent-admin)\.ts$", "tooldef"),
    (r"^src/(tools|background|boards|sandbox-fs)\.ts$", "tool"),
    (r"^src/(models|limiter|slots)\.ts$|^src/dev/", "provider"),
    (r"^src/(access|security)\.ts$", "perm"), (r"^src/manual\.ts$", "skill"),
    (r"^src/(sources|source-types|timers|watching|mime)\.ts$|^src/sources/", "connector"),  # event sources (mail, chat, feeds, devices)
    (r"^src/(http|service|daemons)\.ts$", "server"), (r"^src/remote\.ts$", "cloud"),
    (r"^src/(owner|admin|cli|config|env-file)\.ts$", "config"),
    (r"^src/(store|undo|snapshots|worktrees|design-store)\.ts$", "storage"),
    (r"^src/(design|design-export|views|view-kit|workspace-view|notices|pine|quotes|skill-suggest|browser-view)\.ts$", "ui"),
    (r"^src/(quota|login)\.ts$", "auth"), (r"^src/(cleanup|net|util|zip|csharp|types)\.ts$|\.cs$", "util"),
    (r"^src/(acp|acp-install)\.ts$", "ide"),
]
E["open-deep-research"] = [
    (r"/deep_researcher\.py$|/state\.py$", "agent"),          # the LangGraph graph: supervisor, researchers, compression, report
    (r"/utils\.py$", "tooldef"),                               # search tools, think tool, MCP loading, token-limit handling (mixed)
    (r"/configuration\.py$", "config"),
]
E["nod"] = [
    (r"^src/web/", "ui"),
    (r"^src/runtime/prompt\.ts$", "prompt"), (r"^src/runtime/tools\.ts$", "tool"),
    (r"^src/runtime/(index|time-context)\.ts$|^src/server/(thread|turn-manage|proactivity|agent-reactions)\.ts$", "agent"),
    (r"^src/runtime/browser-", "connector"),
    (r"^src/providers/pi/(index|context-output)\.ts$", "agent"), (r"^src/providers/pi/memory-curator\.ts$", "side"),
    (r"^src/providers/pi/(models|model-catalog|fallback|audio|audio-codec)\.ts$", "provider"),
    (r"^src/providers/decisions\.ts$|^src/server/(task-classification|triage|procedure-curator|writing-style|schedule-ideas)\.ts$", "side"),
    (r"^src/server/(memory|memory-ops|memory-recall|memory-tree|learned-skills)\.ts$", "context"),
    (r"^src/providers/(composio|google-flights|elevenlabs|local-speech|openai/speech|openrouter/speech|raster-image|n8n/onboarding)", "connector"),
    (r"^src/server/(ledger|payments)\.ts$", "auth"), (r"^src/server/action-presentation\.ts$", "ui"),
    (r"^src/server/(models|model-store)\.ts$|^src/shared/(models|model-defaults|model-quota)\.ts$", "provider"),
    (r"^src/ports/agent\.ts$", "core"),
    (r"^scripts/", "pack"), (r"^deployment/", "pack"),
]
E["pr-agent"] = [
    (r"^pr_agent/settings/.*prompts.*\.toml$", "prompt"),
    (r"^pr_agent/git_providers/", "connector"),               # GitHub, GitLab, Bitbucket, ... (not model providers)
    (r"^pr_agent/commands/pr_(update_changelog)\.py$", "agent"),
    (r"^pr_agent/commands/pr_\w+\.py$|^pr_agent/commands/ticket_pr_compliance_check\.py$", "agent"),  # each command: variables, prompt, model call, parsing
    (r"^pr_agent/commands/progress_comment\.py$", "ui"),
    (r"^pr_agent/agent/pr_agent\.py$", "agent"), (r"^pr_agent/agent/", "config"),
    (r"^pr_agent/algo/(pr_processing|git_patch_processing|token_budget|token_handler|file_filter|language_handler|"
     r"unchanged_diff|repo_context|structural_reach|chunk_runner)\.py$", "context"),  # the diff the model reads: compression to a token budget
    (r"^pr_agent/algo/(output_models|suggestion_checks|code_replacement|code_fence|findings|review_merge|"
     r"review_finding_state|merge_verdict|inline_comment_dedup)\.py$", "agent"),     # reading and checking the model's answer
    (r"^pr_agent/algo/(model_routing)\.py$|^pr_agent/algo/ai_handlers/(?!cloud_auth)", "provider"),
    (r"^pr_agent/algo/ai_handlers/cloud_auth\.py$", "auth"),
    (r"^pr_agent/algo/(output_sinks|run_output|run_details|artifacts|comment_identity|i18n)\.py$|^pr_agent/algo/mentions/", "connector"),
    (r"^pr_agent/algo/deterministic_risk\.py$", "other"),
    (r"^pr_agent/servers/", "connector"), (r"^pr_agent/mosaico/", "cloud"),
]
_LC = r"^\.pi/extensions/"
E["little-coder"] = [
    (_LC + r"(context-watchdog|browser-extract-retention)/", "context"),
    (_LC + r"(knowledge-inject|skill-inject|project-context)/|" + _LC + r"_shared/inject\.ts$", "prompt"),
    (_LC + r"output-parser/", "tooldef"),                     # tool calls written as text in the reply
    (_LC + r"(quality-monitor|finalize-warn|thinking-budget|subagent|plan-mode|deep-research|evidence)/", "agent"),
    (_LC + r"(phase-model|llama-cpp-provider)/|^bin/default-model", "provider"),
    (_LC + r"(extra-tools|shell-session)/", "tool"), (_LC + r"(bg-shell)/|" + _LC + r"_shared/shell-write", "sandbox"),
    (_LC + r"(read-guard|read-guard-edit|write-guard|permission-gate)/", "perm"),
    (_LC + r"(branding|shortcuts-help|extensions-info|prompt-history)/|" + _LC + r"_shared/width", "ui"),
    (_LC + r"(benchmark-profiles)/", "config"), (_LC + r"checkpoint/", "storage"), (_LC + r"update-notice/", "pack"),
    (r"^skills/", "skill"),
]
E["vanna"] = [
    (r"^src/vanna/core/agent/agent\.py$|^src/vanna/core/(workflow|lifecycle)/|^src/vanna/legacy/base/", "agent"),
    (r"^src/vanna/core/(system_prompt|enhancer)/", "prompt"),
    (r"^src/vanna/core/(registry|validation)\.py$|^src/vanna/core/tool/", "tooldef"),
    (r"^src/vanna/core/recovery/", "provider"), (r"^src/vanna/core/audit/", "telemetry"),
    (r"^src/vanna/core/(component_manager|rich_component)\.py$|^src/vanna/components/|^src/vanna/servers/base/templates\.py$", "ui"),
    (r"^src/vanna/integrations/[^/]+/(llm|gemini|responses)\.py$|^src/vanna/legacy/\w+/\w*(chat|Chat|converse|ollama|vllm)\w*\.py$", "provider"),
    (r"^src/vanna/integrations/|^src/vanna/legacy/", "connector"),   # SQL runners, vector stores, chart generators
    (r"^src/vanna/capabilities/agent_memory/", "context"),
    (r"^src/vanna/servers/", "server"), (r"^src/vanna/tools/", "tool"),
]
E["agentlab"] = [
    (r"^src/agentlab/analyze/", "ui"),                        # AgentXray and the result viewers
    (r"^src/agentlab/llm/tracking\.py$", "telemetry"),
    (r"^src/agentlab/experiments/loop\.py$", "agent"), (r"^src/agentlab/experiments/", "other"),  # study running and parallelism
    (r"^src/agentlab/agents/.*(prompt|dynamic_prompting)\w*\.py$", "prompt"),
]
E["stagehand"] = [
    (r"^packages/extension/(prompt)\.ts$", "prompt"),
    (r"^packages/extension/(inference)\.ts$|^packages/extension/llm/aiSdkClient\.ts$", "provider"),
    (r"^packages/extension/services/(actService|extractService|observeService)\.ts$|^packages/extension/handlers/", "agent"),  # act / extract / observe: the model calls
    (r"^packages/extension/understudy/a11y/snapshot/", "connector"),  # the page's accessibility snapshot (browser automation)
    (r"^packages/extension/understudy/(context|executionContextRegistry)\.ts$", "connector"),  # browser contexts, not model context
    (r"^packages/extension/controllers/contextController\.ts$", "connector"),
    (r"^packages/extension/dom/", "connector"), (r"^packages/(protocol|sdk-ts)/", "server"),
]
E["gpt-researcher"] = [
    (r"^gpt_researcher/skills/(researcher|deep_research|writer|curator|context_manager)\.py$", "agent"),  # the research pipeline's stages
    (r"^gpt_researcher/skills/(browser)\.py$", "connector"), (r"^gpt_researcher/skills/image_generator\.py$", "connector"),
    (r"^gpt_researcher/actions/(query_processing|report_generation|agent_creator)\.py$", "agent"),
    (r"^gpt_researcher/actions/(retriever|web_scraping)\.py$", "connector"),
    (r"^gpt_researcher/actions/markdown_processing\.py$", "ui"),
    (r"^gpt_researcher/(retrievers|scraper|document|mcp)/", "connector"),
    (r"^gpt_researcher/llm_provider/image/", "connector"),
    (r"^gpt_researcher/utils/(llm)\.py$", "provider"), (r"^gpt_researcher/utils/(costs)\.py$", "telemetry"),
    (r"^gpt_researcher/memory/", "context"),
]
E["storm"] = [
    (r"^knowledge_storm/(storm_wiki|collaborative_storm)/modules/(callback)\.py$", "ui"),
    (r"^knowledge_storm/(storm_wiki|collaborative_storm)/modules/(retriever)\.py$", "connector"),
    (r"^knowledge_storm/(storm_wiki|collaborative_storm)/(engine|modules/)", "agent"),   # the pipeline: personas, conversations, outline, article, polish
    (r"^knowledge_storm/interface\.py$|^knowledge_storm/dataclass\.py$", "agent"),
    (r"^knowledge_storm/lm\.py$", "provider"), (r"^knowledge_storm/encoder\.py$", "provider"),
    (r"^knowledge_storm/rm\.py$", "connector"),                # search and retrieval backends
    (r"^knowledge_storm/logging_wrapper\.py$", "telemetry"),
]
E["dr-tulu2"] = [
    (r"/drtulu2/environment\.py$", "agent"),                   # the rollout: tools, budget, answer extraction (Verifiers environment)
    (r"/drtulu2/training/", "other"),                           # training-time judges and data (not the client's loop)
    (r"/drtulu2/services/", "connector"),                       # the search and terminal services the tools call
    (r"/drtulu2/task_identity\.py$", "other"),
]
E["chatdev"] = [
    (r"^yaml_instance/ChatDev_v1\.yaml$", "prompt"), (r"^yaml_instance/", "skill"),  # the workflow the entry runs; the other bundled workflows
    (r"^runtime/node/agent/memory/", "context"), (r"^runtime/node/agent/tool/", "tooldef"),
    (r"^runtime/node/agent/providers/", "provider"), (r"^runtime/node/agent/(thinking|skills)/", "agent"),
    (r"^runtime/node/executor/(agent_executor|loop_\w+|subgraph_executor|base)\.py$|^runtime/node/(builtin_nodes|registry|splitter)\.py$", "agent"),
    (r"^runtime/node/executor/python_executor\.py$", "sandbox"),
    (r"^runtime/edge/|^workflow/(?!hooks)|^entity/(configs/|messages\.py$|enums\.py$|graph_config)", "agent"),  # the graph runtime and its node/edge definitions
    (r"^functions/function_calling/", "tool"), (r"^functions/edge_processor/", "agent"),
    (r"^utils/human_prompt\.py$", "ui"), (r"^utils/token_tracker\.py$", "telemetry"),
    (r"^tools/", "pack"), (r"^check/", "pack"), (r"^schema_registry/", "config"), (r"^run\.py$|^server_main\.py$", "config"),
    (r"^runtime/sdk\.py$", "server"), (r"^yaml_template/", "config"),
]
E["prospero"] = [
    (r"^src/engine\.cpp$|^src/hostlink\.cpp$", "agent"),       # sessions and the turn machine; subagents on other hosts
    (r"^src/(provider|responses|anthropic|sse|admit)\.cpp$", "provider"),
    (r"^src/(compact|memory)\.cpp$", "context"), (r"^src/instructions\.cpp$", "prompt"),
    (r"^src/(tools|edit|search)\.cpp$", "tool"), (r"^src/(guard|bashguard)\.cpp$", "perm"), (r"^src/bashstate\.cpp$", "sandbox"),
    (r"^src/(builtin|gemma|gemmachat)\.cpp$", "other"),         # a built-in local model runtime (as Goose's local inference)
    (r"^src/eval\.cpp$", "other"),
    (r"^ariel/", "ui"),                                         # the terminal emulator behind the Terminal pane
    (r"^src/(app|a11y\w*|gui_\w+|desk\w+|desktop|main_desktop\w*|dock|layout|files|fileset|compose|mention|doc|help|"
     r"highlight|view|theme|sidebar|nav|navgui|palette|pathpick|fonts|image|png|ime|frame|sched|term\w*|web|modelpick|"
     r"imgui_a11y|imconfig|editjump|dropto|place|wide|langs)\.(cpp|h)$", "ui"),
    (r"^src/(ptyhost|reap|container|fswork)\.cpp$", "sandbox"), (r"^src/(host|relay|remote|deploy|door)\.cpp$", "cloud"),
    (r"^src/(events|mailbox)\.cpp$", "core"), (r"^src/(worktree|git)\.cpp$", "storage"), (r"^src/price\.cpp$", "telemetry"),
    (r"^src/(prospero|main_posix|main_win32|cli|command|config|ini)\.cpp$", "config"),
    (r"^tools/", "pack"), (r"^assets/help/", "ui"),
]
# round S3 (2026-12-10)
_RD = r"^rdagent/"
E["rd-agent"] = [
    (_RD + r".*prompts\w*\.ya?ml$", "prompt"),                # the Jinja prompt files beside each component
    (_RD + r"oai/", "provider"),
    (_RD + r"log/ui/|" + _RD + r"app/(.*/)?ui/|" + _RD + r"app/.*(ui|app)\.py$", "ui"), (_RD + r"log/server/", "server"), (_RD + r"log/", "telemetry"),
    (_RD + r"components/knowledge_management/", "context"),    # CoSTEER's knowledge base (queried into the prompts)
    (_RD + r"components/", "agent"),                           # coder (CoSTEER), proposal, workflow, agent: the R&D loop's parts
    (_RD + r"scenarios/kaggle/kaggle_crawler", "connector"),
    (_RD + r"scenarios/.*/(docker|env)", "sandbox"),
    (_RD + r"scenarios/", "agent"),                            # each scenario's proposal, coder, runner and feedback (data science, kaggle, qlib, finetune, rl)
    (_RD + r"core/", "agent"),                                 # the loop's abstractions (proposal, experiment, evolving)
    (_RD + r"utils/env\.py$", "sandbox"), (_RD + r"utils/(agent|workflow)/", "agent"),
    (_RD + r"app/", "config"),
]
_DF = r"^backend/packages/harness/deerflow/"
E["deerflow"] = [
    (_DF + r"agents/middlewares/\w*(summar|context|memory|compact)", "context"), (_DF + r"agents/middlewares/\w*title", "side"),
    (_DF + r"agents/memory/", "context"), (_DF + r"agents/interaction_policy", "perm"),
    (_DF + r"agents/", "agent"),                               # lead agent, middlewares (the loop's hooks), thread state
    (_DF + r"subagents/", "agent"),
    (_DF + r"runtime/context_compaction|" + _DF + r"runtime/\w*_context\.py$", "context"),
    (_DF + r"runtime/(checkpoint|store)", "storage"),
    (_DF + r"runtime/", "core"),                               # runs, events, stream bridge, journal: plumbing between the graph and its clients
    (_DF + r"community/(aio_sandbox|e2b_sandbox|boxlite|tenki|opensandbox)/", "sandbox"),
    (_DF + r"community/url_safety", "perm"), (_DF + r"community/", "tool"),  # search, fetch and browser tools with their descriptions
    (_DF + r"client\.py$", "server"),                         # the embedded Python client
    (_DF + r"(models|openai_decisions)/", "provider"), (_DF + r"guardrails/", "perm"), (_DF + r"tui/", "ui"),
    (_DF + r"(extensions|integrations|mcp)/|^backend/packages/extension-api/", "connector"),
    (_DF + r"(projects|workspace_changes|uploads|typesafe|capabilities|knowledge|reflection|scheduler)/", "util"),
]
_DC = r"^packages/dbgpt-core/src/dbgpt/"
_DA = r"^packages/dbgpt-app/src/dbgpt_app/openapi/api_v1/"
E["dbgpt"] = [
    (_DA + r"(agentic_data_api|react_final|attachment_react_adapter)\.py$", "agent"),  # the react-agent endpoint: agent, memory, loop, final answer
    (_DA + r"subagent/", "agent"), (_DA + r"tools/", "tool"),
    (_DA + r"dashboard/", "other"),                            # the dashboard builder (a separate feature)
    (r"^packages/dbgpt-app/src/dbgpt_app/(openapi|knowledge|operators)/", "server"),
    (r"^packages/dbgpt-app/src/dbgpt_app/scene/", "other"),    # the older chat scenes (chat with data, excel, dashboard)
    (_DC + r"agent/skill/|" + _DC + r"agent/claude_skill/", "skill"),
    (_DC + r"agent/resource/(?!tool)", "connector"),
    (_DC + r"agent/", "agent"),
    (_DC + r"core/interface/(llm|operators/llm)", "provider"), (_DC + r"core/interface/prompt", "prompt"),
    (_DC + r"core/interface/", "core"),                        # messages, storage and serialization interfaces shared by all apps
    (_DC + r"core/awel/|" + _DC + r"core/operators/", "other"),  # AWEL, the workflow DAG engine
    (_DC + r"model/proxy/|" + _DC + r"model/(base|parameter)\.py$", "provider"),
    (_DC + r"model/(cluster|adapter|llm|utils|operators)/", "other"),  # local model serving (workers, controller, adapters), as Goose's local inference
    (_DC + r"rag/|" + _DC + r"datasource/|^packages/dbgpt-ext/src/dbgpt_ext/(rag|datasource|knowledge_source)/", "connector"),
    (r"^packages/dbgpt-serve/src/dbgpt_serve/(agent|conversation)/", "agent"),
    (r"^packages/dbgpt-serve/src/dbgpt_serve/prompt/", "prompt"),
    (r"^packages/dbgpt-serve/src/dbgpt_serve/(rag|datasource|connector|file|session_file)/", "connector"),
    (r"^packages/dbgpt-serve/", "server"),
    (r"^web/", "ui"),
]
