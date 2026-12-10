"""Q5 classification rules (docs/study/q4-q5.md §2.2): each counted file of an original gets one category.

Per-entry rules first (regex on the repository path, first match wins), then the global fallback. Categories:

loop (model-facing):  prompt, tooldef, agent, context, provider, side
borderline:           tool (a tool's file mixing schema/description/argument handling/result formatting with the
                      implementation), perm (permission, approval and safety policy), skill (bundled skills, agent
                      profiles and other content the model reads on demand), core (shared message/session types
                      and event plumbing serving both loop and UI)
other:                ui, ide, auth, cloud, connector, config, telemetry, pack, storage, sandbox, server, util, other
"""
# The private collection's entries are left out of this public copy; the full-set version is private/tools/atlas/q5_rules.py.full-set.
import re

LOOP = {"prompt", "tooldef", "agent", "context", "provider", "side"}
BORDER = {"tool", "perm", "skill", "core"}

# Global fallback, applied after an entry's own rules: the deepest path segment (file stem, then its folders upward)
# whose words name a category decides; "weak" words (util, core, types, ...) only count if nothing stronger is found.
# Within one segment the first category in this list wins.
WORDS = [
    ("pack", "scripts script bin build release releases install installer installers packaging nix docker ci homebrew "
             "npm setup bundle bundler esbuild vite rollup tsup webpack turbo postinstall publish versioncheck updater "
             "update upgrade selfupdate makefile justfile"),
    ("ide", "vscode jetbrains intellij zed nvim neovim emacs ide lsp acp"),
    ("telemetry", "telemetry analytics metrics tracing trace traces observability sentry posthog otel opentelemetry "
                  "stats usage feedback crash crashreport"),
    ("auth", "auth oauth login logout account accounts credential credentials keychain keyring billing subscription "
             "secrets secret apikey"),
    ("connector", "mcp connector connectors channel channels platform platforms plugin plugins extension extensions "
                  "marketplace integration integrations slack discord telegram github gitlab webhook webhooks browser "
                  "hooks hook"),
    ("skill", "skill skills"),
    ("cloud", "cloud sync remote share sharing gateway daemon relay tunnel deploy infra team teams"),
    ("server", "server appserver rpc protocol sdk sdks ipc bridge jsonrpc"),
    ("ui", "i18n locale locales l10n tui ui component components widget widgets view views screen screens render "
           "renderer rendering renderers theme themes terminal desktop electron web webview frontend ink repl display "
           "console markdown keybinding keybindings keys interactive selector dialog dialogs modal spinner statusline "
           "notification notifications clipboard syntax highlight banner footer header layout tray menu overlay "
           "autocomplete picker editorview chatview"),
    ("context", "compact compaction compactor summary summarize summarizer summarization condense condenser context "
                "truncate truncation tokens tokenizer tokenization prune pruning memory memories microcompact"),
    ("prompt", "prompt prompts systemprompt instructions instruction template templates persona personas reminder "
               "reminders"),
    ("side", "title titles titler namer auxiliary"),
    ("perm", "permission permissions approval approvals policy policies guard guards safety trust allowlist denylist"),
    ("sandbox", "sandbox sandboxing seccomp landlock seatbelt pty process processes shell exec spawn subprocess "
                "container containers"),
    ("tool", "tool tools"),
    ("provider", "aisdk provider providers llm llms model models modelclient ai openai anthropic gemini bedrock vertex "
                 "ollama litellm completions responses streaming stream retry retries backoff ratelimit inference"),
    ("agent", "agent agents agentloop loop turn turns conversation orchestrator orchestration subagent subagents"),
    ("config", "config configuration settings preferences flags env args cli commands command options cmd"),
    ("storage", "storage store stores db database persist persistence checkpoint checkpoints cache migration "
                "migrations sqlite"),
]
WEAK = set("utils util helpers helper common shared lib libs core types type index src internal pkg base misc errors "
           "error constants main mod app apps packages crates session sessions".split())
_WORD = {}
for _cat, _ws in WORDS:
    for _w in _ws.split():
        _WORD.setdefault(_w, _cat)
_ORDER = [c for c, _ in WORDS]


def _tokens(seg):
    seg = re.sub(r"\.[A-Za-z0-9]+$", "", seg)
    parts = re.split(r"[-_.@ ]+|(?<=[a-z0-9])(?=[A-Z])", seg)
    toks = [t.lower() for t in parts if t]
    return toks + ["".join(toks)]


# Folder words that decide for everything below them (a compaction banner inside ui/components is UI).
DOMINANT = {"ui": set("tui ui components widgets views screens renderers themes webview frontend desktop electron i18n "
                      "locales l10n".split()),
            "auth": {"auth", "oauth", "login"}, "ide": {"vscode", "jetbrains", "intellij", "lsp", "acp", "ide"},
            "telemetry": {"telemetry", "analytics", "otel", "observability"}, "connector": {"mcp"},
            "skill": {"skill", "skills"}, "storage": {"storage", "migrations", "migration", "persistence", "db"}}
CONTAINERS = {"packages", "apps", "crates", "libs", "modules", "sdk", "extensions", "services", "codex-rs"}


def _package_root(segs):
    """Index of the package's own folder (packages/<x>, crates/<x>, ...); its words are only a fallback."""
    i = 0
    while i < len(segs) - 1 and segs[i] in CONTAINERS:
        i += 1
    return i


def _global(path):
    segs = path.split("/")
    for seg in segs[:-1]:
        toks = set(_tokens(seg))
        for cat, words in DOMINANT.items():
            if toks & words:
                return cat
    weak = False
    root = _package_root(segs)
    fallback = None
    for i in range(len(segs) - 1, -1, -1):
        cats = {_WORD[t] for t in _tokens(segs[i]) if t in _WORD}
        if cats and (i > root or i == len(segs) - 1):
            return min(cats, key=_ORDER.index)
        if cats and fallback is None:
            fallback = min(cats, key=_ORDER.index)
            if fallback in LOOP:  # a package named after the loop ("agent-core") says nothing about each file
                fallback = "util"
        if any(t in WEAK for t in _tokens(segs[i])):
            weak = True
    return fallback or ("util" if weak else "other")


E = {}

E["aider"] = [
    (r"^aider/coders/.*_prompts\.py$|^aider/(prompts|watch_prompts)\.py$", "prompt"),
    (r"^aider/coders/(base_coder|chat_chunks|__init__)\.py$", "agent"),
    (r"^aider/coders/", "tool"),  # edit formats: parse the model's edit blocks (model side) and apply them
    (r"^aider/(history|repomap|special)\.py$", "context"),
    (r"^aider/(models|sendchat|llm|exceptions|openrouter|reasoning_tags)\.py$", "provider"),
    (r"^aider/(commands|io|gui|mdstream|waiting|args_formatter|copypaste|editor|voice|help|help_pats|"
     r"format_settings|dump|urls)\.py$", "ui"),
    (r"^aider/(main|args|deprecated|__init__|__main__)\.py$", "config"),
    (r"^aider/(onboarding)\.py$", "auth"),
    (r"^aider/(analytics|report|versioncheck)\.py$", "telemetry"),
    (r"^aider/watch\.py$", "ide"),
    (r"^aider/(linter|scrape|run_cmd|diffs)\.py$", "sandbox"),
    (r"^aider/repo\.py$", "storage"),
]
E["mini-swe-agent"] = [
    (r"/config/.*\.yaml$", "prompt"),
    (r"/agents/(default|__init__)\.py$", "agent"),
    (r"/agents/interactive\.py$|/agents/utils/prompt_user|/run/utilities/inspector", "ui"),
    (r"/models/utils/actions_", "tooldef"),  # parsing the model's action (argument handling)
    (r"/models/", "provider"),
    (r"/environments/", "sandbox"),
    (r"/run/|/config/__init__|/__init__\.py$|/__main__", "config"),
    (r"/utils/", "util"),
    (r"/exceptions\.py$", "agent"),
]
E["swe-agent"] = [
    (r"^config/", "prompt"),
    (r"^sweagent/agent/(agents|action_sampler|reviewer|problem_statement)\.py$", "agent"),
    (r"^sweagent/agent/history_processors\.py$", "context"),
    (r"^sweagent/agent/", "provider"),
    (r"^sweagent/tools/(parsing|commands|tools|bundle|utils)\.py$", "tooldef"),  # parsers, command docs, filters
    (r"^tools/.*config\.yaml$", "tooldef"),
    (r"^tools/", "tool"),
    (r"^sweagent/inspector/|^sweagent/run/(_progress|inspector_cli|quick_stats|compare_runs)", "ui"),
    (r"^sweagent/run/hooks/open_pr|^sweagent/utils/github", "connector"),
    (r"^sweagent/environment/", "sandbox"),
    (r"^sweagent/run/", "config"),
    (r"^sweagent/types\.py$|^sweagent/exceptions\.py$", "agent"),
    (r"^sweagent/utils/patch_formatter", "tool"),
    (r"^sweagent/", "util"),
]
E["trae-agent"] = [
    (r"/prompt/|_prompt\.py$", "prompt"),
    (r"^trae_agent/agent/docker_manager", "sandbox"),
    (r"^trae_agent/agent/", "agent"),
    (r"^trae_agent/tools/(base|__init__|run)\.py$", "tooldef"),
    (r"^trae_agent/tools/ckg/", "tool"),
    (r"^trae_agent/tools/.*_cli\.py$", "sandbox"),
    (r"^trae_agent/tools/", "tool"),
    (r"^trae_agent/utils/llm_clients/", "provider"),
    (r"^trae_agent/utils/(cli|lake_view)", "ui"),
    (r"^trae_agent/utils/trajectory_recorder", "storage"),
    (r"^trae_agent/utils/(config|constants)", "config"),
    (r"^trae_agent/cli\.py$", "config"),
    (r"^trae_agent/utils/mcp", "connector"),
]


TEXT_EXT = re.compile(r"\.(md|txt|tpl|tmpl|j2|jinja2?|prompt|ya?ml|hbs|toml)$", re.I)


def category(name, path):
    if TEXT_EXT.search(path) and re.search(r"(^|/)tools?(/|$)", path, re.I) and not re.search(r"(^|/)skills?/", path, re.I):
        return "tooldef", "text"
    if TEXT_EXT.search(path) and re.search(r"(^|/)(prompts?|templates|system[-_]?prompts?|reminders?)(/|$)", path, re.I) \
            and not re.search(r"(^|/)(skills?|locales?|i18n|ui|tui)/", path, re.I):
        return "prompt", "text"  # prompt text files: whatever folder they sit in
    for rx, cat in E.get(name, []):
        if re.search(rx, path, re.I):
            return cat, "entry"
    cat = _global(path)
    if cat in ("ui", "sandbox") and re.search(r"(^|/)tools?/", path, re.I):
        cat = "tool"  # a terminal or shell tool is a tool's implementation, not the product's UI
    return cat, ("global" if cat != "other" else "none")

# Product scope (q4-q5.md §2.1): the shipped package the Mouseion entry runs plus the in-repository code it is
# built from (npm/Cargo dependency closure, or the packaged directories). None = the whole repository.
PRODUCT = {
    "pi": ["packages/agent/","packages/ai/","packages/codemode/","packages/coding-agent/","packages/mcp/","packages/schema/","packages/telemetry/","packages/tui/",],
    "opencode": ["packages/ai/","packages/cli/","packages/client/","packages/codemode/","packages/core/","packages/http-recorder/","packages/httpapi-codegen/","packages/latex/","packages/merman/","packages/plugin/","packages/plugin-browser/","packages/protocol/","packages/process-daemon/npm/","packages/schema/","packages/script/","packages/server/","packages/simulation/","packages/theme/","packages/tui/","packages/ui/","packages/util/",],
    "kilo": ["packages/opencode/","packages/kilo-gateway/","packages/kilo-indexing/","packages/kilo-memory/","packages/kilo-telemetry/","packages/plugin/","packages/plugin-atomic-chat/","packages/kilo-sandbox/","packages/sdk/js/","packages/codemode/","packages/core/","packages/effect-drizzle-sqlite/","packages/effect-sqlite-node/","packages/http-recorder/","packages/llm/","packages/protocol/","packages/schema/","packages/script/","packages/server/","packages/tui/","packages/ui/",],
    "cline": ["sdk/packages/agents/","apps/cli/","apps/cline-hub/","sdk/packages/core/","sdk/packages/llms/","sdk/packages/shared/",],
    "gemini-cli": ["packages/cli/","packages/core/",],
    "qwen-code": ["packages/acp-bridge/","packages/audio-capture/","packages/browser-use/","packages/channels/base/","packages/channels/dingtalk/","packages/channels/dws/","packages/channels/email/","packages/channels/feishu/","packages/channels/github/","packages/channels/gitlab/","packages/channels/qqbot/","packages/channels/telegram/","packages/channels/wecom/","packages/channels/weixin/","packages/cli/","packages/core/","packages/sdk-typescript/","packages/web-shell/","packages/web-templates/",],
    "kimi-code": ["packages/acp-server/","packages/agent-core-v2/","packages/kap-server/","apps/kimi-code/","packages/oauth/","packages/node-sdk/","packages/telemetry/","packages/klient/","packages/kosong/","packages/migration-legacy/","packages/minidb/","packages/pi-tui/","packages/remote-control/","packages/transcript/","packages/tree-sitter-bash/","apps/vis/server/","apps/vis/web/",],
    "dsh": ["vendor/cordis/","vendor/group/","vendor/include/","vendor/loader/","vendor/logger-console/","vendor/timer/","vendor/cosmokit/","apps/cli/","packages/acp/acp/","packages/bundle/acp-app/","packages/experimental/action-cards/","packages/core/agent/","packages/core/agent-default-model/","packages/context/agent-instructions/","packages/core/agent-loop/","packages/preset/agent-preset/","packages/preset/agent-preset-registry/","packages/core/agent-tool-presentation/","packages/identity/anonymous-user-id/","packages/api/account-controller/","packages/api/gateway/","packages/api/job-controller/","packages/api/remote-access/","packages/api/remotes/","packages/api/session-controller/","packages/api/settings-controller/","packages/api/terminal-controller/","packages/api/workspace-controller/","packages/api/workspace-files/","packages/boot/app-boot/","packages/util/atomic-write/","packages/attachment/attachment/","packages/attachment/attachment-local/","packages/credentials/authorization/","packages/bundle/base/","packages/shell/bash-local/","packages/shell/bash-sandbox/","packages/util/brand/","packages/util/chunked-list/","packages/client/connection/","packages/client/file-upload/","packages/client/hmr/","packages/client/locale/","packages/client/modules/","packages/client/product-analytics/","packages/client/resources/","packages/client/shortcuts/","packages/client/store/","packages/experimental/client-ui-action-cards/","packages/client/ui-agent-preset/","packages/client/ui-approval/","packages/client/ui-attachment/","packages/client/ui-brand-official/","packages/client/ui-chat/","packages/client/ui-commands/","packages/client/ui-context-menu/","packages/client/ui-conversation/","packages/extensions/ui-cordis/","packages/experimental/client-ui-creation-recommendations/","packages/client/ui-deliverables/","packages/client/ui-directory-picker-browse/","packages/client/ui-directory-picker-native/","packages/client/ui-dockkit/","packages/client/ui-entry-customization/","packages/client/ui-file-actions/","packages/client/ui-file-drag/","packages/client/ui-goal/","packages/client/ui-input-trigger/","packages/client/ui-jobs/","packages/client/ui-layout/","packages/client/ui-message-feedback/","packages/client/ui-model-selection/","packages/client/ui-open-in-app/","packages/client/ui-permission-presets/","packages/client/ui-plan/","packages/client/ui-plugin-manager/","packages/client/ui-plugin-market/","packages/experimental/client-ui-plugin-recommendations/","packages/client/ui-primitives/","packages/client/ui-reference/","packages/client/ui-renderer/","packages/client/ui-schedule/","packages/client/ui-secret-mask/","packages/client/ui-session/","packages/client/ui-settings/","packages/client/ui-settings-account/","packages/client/ui-settings-agent-loop/","packages/client/ui-settings-general/","packages/client/ui-settings-models/","packages/client/ui-settings-plugin-inventory/","packages/client/ui-settings-plugins/","packages/client/ui-settings-session-log/","packages/client/ui-settings-shell/","packages/client/ui-settings-subagent/","packages/client/ui-settings-web-search/","packages/client/ui-shortcuts/","packages/client/ui-sidebar/","packages/client/ui-sidebar-browser/","packages/client/ui-sidebar-documentpreview/","packages/client/ui-sidebar-files/","packages/client/ui-sidebar-right/","packages/client/ui-sidebar-terminal/","packages/client/ui-skill/","packages/client/ui-slots/","packages/client/ui-subagent/","packages/client/ui-theme/","packages/client/ui-tool/","packages/client/ui-trajectory/","packages/client/ui-user-questions/","packages/client/ui-workflow-run/","packages/client/ui-workspace/","packages/client/web/","packages/boot/cmdline/","packages/compaction/command-compact/","packages/feedback/command-feedback/","packages/goal/command-goal/","packages/interaction/commands/","packages/compaction/compaction/","packages/compaction/compaction-basic/","packages/compaction/compaction-image-offload/","packages/compaction/compaction-tool-result-pruner/","packages/computer-use/computer-use/","packages/boot/config-editor/","packages/extensions/cordis-client-runner/","packages/extensions/cordis-host-runner/","packages/experimental/creation-recommendations/","packages/credentials/credentials/","packages/credentials/credentials-local/","packages/experimental/cua/","packages/credentials/deepseek-account/","packages/credentials/deepseek-account-platform/","packages/llm/deepseek-llm-api-extensions/","packages/deliverables/deliverable-file-references/","packages/util/deque/","packages/experimental/agent-team/","packages/experimental/agent-team-profile/","packages/experimental/api-speech-to-text/","packages/experimental/auto-review/","packages/experimental/badge-skill-bundle/","packages/experimental/claude-code-mods/","packages/experimental/client-ui-agent-team/","packages/experimental/client-ui-cot-translation/","packages/experimental/client-ui-forge/","packages/experimental/client-ui-stats/","packages/experimental/client-ui-voice-input/","packages/experimental/cot-translation-bundle/","packages/experimental/forge/","packages/experimental/forge-bundle/","packages/experimental/forge-github/","packages/experimental/forge-session/","packages/experimental/inspector/","packages/experimental/inspector-profile/","packages/experimental/liveshare/","packages/experimental/liveshare-protocol/","packages/experimental/plugin-market-bundle/","packages/experimental/ptc-runtime-python/","packages/experimental/ralph-bundle/","packages/experimental/session-inspector/","packages/experimental/session-search/","packages/experimental/session-titles-bundle/","packages/experimental/speech-to-text/","packages/experimental/speech-to-text-sensevoice/","packages/experimental/terminal-bundle/","packages/experimental/tool-agent-team/","packages/experimental/tool-worktree/","packages/experimental/translator/","packages/experimental/voice-input-bundle/","packages/experimental/webworker-packer/","packages/experimental/webworker-runtime/","packages/experimental/worktree/","packages/context/file-reference/","packages/context/file-reference-local/","packages/fs/fs/","packages/fs/fs-local/","packages/fs/fs-observation-policy/","packages/fs/fs-patch/","packages/fs/fs-sandbox/","packages/goal/goal/","packages/goal/goal-round-driver/","packages/context/harness-dev-context/","packages/bundle/headless/","packages/boot/hmr/","packages/util/home-paths/","packages/experimental/hook-protocol/","packages/experimental/hooks-claude-code/","packages/experimental/hooks-codex/","packages/host/directory-picker/","packages/host/directory-picker-auto/","packages/host/directory-picker-browse/","packages/host/directory-picker-native/","packages/host/frontend-static/","packages/host/open-in-app/","packages/host/plugin-inventory/","packages/host/product-telemetry-otel/","packages/host/webserver/","packages/util/http-proxy/","packages/jobs/jobs/","packages/jobs/jobs-local/","packages/util/launch-environment/","packages/util/lazy-require/","packages/llm/llm/","packages/llm/llm-deepseek/","packages/llm/llm-deepseek-account/","packages/llm/llm-deepseek-api-key/","packages/test-support/llm-mock-server/","packages/llm/llm-pi-ai/","packages/test-support/llm-replay/","packages/llm/llm-retry/","packages/test-support/loader-smoke/","packages/mcp/mcp-client/","packages/mcp/mcp-resources/","packages/feedback/message-feedback/","packages/session/message-quotes/","packages/util/native-command/","packages/document/office-to-pdf/","packages/util/official-bundles/","packages/telemetry/otel/","packages/util/output-retention/","packages/util/package-manifest/","packages/interaction/permission-presets/","packages/preset/persona/","packages/experimental/personalized-recommendations/","packages/plan/plan-mode/","packages/util/plugin-detail/","packages/boot/plugin-manager/","packages/boot/plugin-market/","packages/util/plugin-market-index/","packages/llm/plugin-package-inventory-deepseek/","packages/experimental/plugin-recommendations/","packages/ptc-runtime/ptc-runtime/","packages/ptc-runtime/ptc-runtime-node/","packages/shell/pwsh-local/","packages/shell/pwsh-sandbox/","packages/test-support/remote-mock/","packages/guard/repeat-tool-reminder/","packages/sandbox/sandbox/","packages/sandbox/sandbox-local/","packages/sandbox/sandbox-policy/","packages/sandbox/sandbox-windows-acl/","packages/schedule/schedule/","packages/core/scope/","packages/bundle/sdk-app/","packages/sdk/client/","packages/sdk/server/","packages/bundle/sdk-minimal/","packages/sdk/protocol/","packages/core/session/","packages/session/session-checkpoint-policy/","packages/session/session-format/","packages/session/session-format-catalog/","packages/session/session-format-v0-to-v1/","packages/session/session-format-v1-to-v2/","packages/session/session-format-v2-to-v3/","packages/session/session-format-v3-to-v4/","packages/session/session-log-deepseek/","packages/session-query/session-log-export/","packages/session/session-persistence/","packages/session/session-persistence-jsonl/","packages/session/session-projection/","packages/session/session-projection-cache/","packages/session-query/session-query/","packages/session-query/session-query-sqlite/","packages/context/session-reference/","packages/session/session-stats/","packages/session/session-telemetry/","packages/session/session-telemetry-otel/","packages/session/session-title/","packages/experimental/session-title-all-prompts-llm/","packages/session/session-title-first-prompt-llm/","packages/session/session-title-llm/","packages/session/session-turn-outline/","packages/settings/settings/","packages/shell/shell/","packages/shell/shell-env/","packages/skill/skill/","packages/experimental/skill-badge/","packages/skill/skill-filesystem/","packages/skill/skill-office/","packages/spill/spill/","packages/spill/spill-local/","packages/spill/spill-policy/","packages/storage/storage/","packages/storage/storage-domain/","packages/storage/storage-json/","packages/subagent/subagent/","packages/subagent/subagent-fork-in-process/","packages/subagent/subagent-spawn-in-process/","packages/subprocess/subprocess/","packages/subprocess/subprocess-local/","packages/core/system-prompt/","packages/terminal/terminal/","packages/terminal/terminal-bash/","packages/context/time-context/","packages/util/timeout/","packages/context/tmux-context/","packages/llm/token-meter/","packages/interaction/tool-ask-user/","packages/shell/tool-bash/","packages/shell/tool-bash-persistent/","packages/guard/timeout-policy/","packages/extensions/tool-cordis/","packages/core/tool-executor-native/","packages/core/tool-executor-ptc/","packages/fs/tool-fs/","packages/fs/tool-fs-search/","packages/goal/tool-goal/","packages/jobs/tool-jobs/","packages/deliverables/tool-present/","packages/shell/tool-pwsh/","packages/shell/tool-pwsh-persistent/","packages/experimental/tool-ralph/","packages/schedule/tool-schedule/","packages/experimental/tool-session-query/","packages/skill/tool-skill/","packages/fs/tool-str-replace-editor/","packages/subagent/tool-subagent/","packages/subagent/tool-subagent-control/","packages/experimental/tool-terminal/","packages/todo/tool-todo/","packages/web/tool-web/","packages/workflow/tool-workflow/","packages/session/tool-working-directory/","packages/skill/tool-workspace-dependencies/","packages/core/tools/","packages/typert/loader/","packages/typert/protocol/","packages/typert/registry/","packages/interaction/user-approval/","packages/interaction/user-questions/","packages/util/code-language/","packages/util/crypto/","packages/util/file-drag/","packages/util/time/","packages/util/values/","packages/util/workspace-path/","packages/web/web/","packages/bundle/web-app/","packages/web/web-deepseek-api/","packages/web/web-fetch-http/","apps/web/","packages/web/web-search-deepseek/","packages/web/web-search-exa/","packages/experimental/webhook/","packages/experimental/webhook-github/","packages/subprocess/win32-process/","packages/workflow/workflow/","packages/workflow/workflow-ptc/","packages/session/working-directory/","packages/workspace/workspace/","packages/deliverables/workspace-changes/","native/system/packages/entry/","native/system/packages/darwin-arm64/","native/system/packages/darwin-x64/","native/system/packages/linux-arm64/","native/system/packages/linux-x64/","vendor/schemastery/",],
    "omp": ["packages/stats/","packages/omptype/","packages/agent/","packages/ai/","packages/catalog/","packages/coding-agent/","packages/mnemopi/","packages/natives/","packages/tui/","packages/utils/","packages/wire/","packages/snapcompact/",],
    "mimo-code": ["packages/cli/","packages/plugin/","packages/sdk/","packages/shared/",],
    "continue-cli": ["extensions/cli/","packages/config-types/","packages/config-yaml/","core/","packages/fetch/","packages/llm-info/","packages/openai-adapters/","packages/terminal-security/",],
    "minimax-code": ["packages/agent-core/","packages/agent-extension/","packages/agent-runtime/","packages/agent-tools/","packages/agent-modules/background-task/","packages/browser-core/","packages/config/","packages/agent-modules/context-manager/","packages/agent-modules/conversation-contract/","packages/agent-modules/cron/","packages/agent-modules/goal/","packages/local-runtime/","packages/local-runtime-v2/","packages/mcode-tools-host/","packages/agent-modules/mcp/","packages/oauth-core/","packages/oauth-lease-protocol/","packages/agent-modules/permission/","packages/agent-modules/plugin-hooks/","packages/protocol/","packages/agent-modules/runaway-guard/","packages/agent-modules/session-report/","packages/shared/","packages/agent-modules/skills/","packages/agent-modules/system-reminder/","packages/tui/",],
    "codex": ["codex-rs/agent-graph-store/","codex-rs/agent-identity/","codex-rs/agent-message-board-client/","codex-rs/agent-roles/","codex-rs/analytics/","codex-rs/ansi-escape/","codex-rs/app-server/","codex-rs/app-server-client/","codex-rs/app-server-daemon/","codex-rs/app-server-protocol/","codex-rs/app-server-protocol-noop-macros/","codex-rs/app-server-test-client/","codex-rs/app-server-transport/","codex-rs/apply-patch/","codex-rs/arg0/","codex-rs/async-utils/","codex-rs/attachment-store/","codex-rs/aws-auth/","codex-rs/backend-client/","codex-rs/build-info/","codex-rs/chatgpt/","codex-rs/cli/","codex-rs/cloud-config/","codex-rs/cloud-tasks/","codex-rs/cloud-tasks-client/","codex-rs/cloud-tasks-mock-client/","codex-rs/code-mode/","codex-rs/code-mode-protocol/","codex-rs/codex-api/","codex-rs/codex-backend-openapi-models/","codex-rs/codex-client/","codex-rs/codex-experimental-api-macros/","codex-rs/codex-home/","codex-rs/codex-mcp/","codex-rs/collaboration-mode-templates/","codex-rs/config/","codex-rs/connectors/","codex-rs/context-fragments/","codex-rs/core/","codex-rs/core-plugin-common/","codex-rs/core-plugins/","codex-rs/diagnostics/","codex-rs/exec/","codex-rs/exec-server/","codex-rs/exec-server-protocol/","codex-rs/execpolicy/","codex-rs/ext/agent/","codex-rs/ext/agent-message-board/","codex-rs/ext/connectors/","codex-rs/ext/extension-api/","codex-rs/ext/git-attribution/","codex-rs/ext/goal/","codex-rs/ext/guardian-reviewer/","codex-rs/ext/guardian-v2/","codex-rs/ext/history-notes/","codex-rs/ext/image-generation/","codex-rs/ext/items/","codex-rs/ext/mcp/","codex-rs/ext/memories/","codex-rs/ext/queue/","codex-rs/ext/skills/","codex-rs/ext/web-search/","codex-rs/external-agent-migration/","codex-rs/features/","codex-rs/feedback/","codex-rs/file-search/","codex-rs/file-system/","codex-rs/file-watcher/","codex-rs/git-utils/","codex-rs/guardian-context/","codex-rs/history/","codex-rs/hooks/","codex-rs/http-client/","codex-rs/install-context/","codex-rs/keyring-store/","codex-rs/linux-sandbox/","codex-rs/lmstudio/","codex-rs/login/","codex-rs/memories/read/","codex-rs/memories/write/","codex-rs/mermaid/","codex-rs/message-history/","codex-rs/model-provider/","codex-rs/model-provider-info/","codex-rs/models-manager/","codex-rs/mxc-sandbox/","codex-rs/network-proxy/","codex-rs/ollama/","codex-rs/otel/","codex-rs/plugin/","codex-rs/process-hardening/","codex-rs/prompts/","codex-rs/protocol/","codex-rs/realtime-webrtc/","codex-rs/response-debug-context/","codex-rs/responses-api-proxy/","codex-rs/rmcp-client/","codex-rs/rollout/","codex-rs/rollout-trace/","codex-rs/sandboxing/","codex-rs/secrets/","codex-rs/shell-command/","codex-rs/shell-escalation/","codex-rs/skills/","codex-rs/state/","codex-rs/stdio-to-uds/","codex-rs/tcp-tunnel/","codex-rs/terminal-detection/","codex-rs/thread-store/","codex-rs/tools/","codex-rs/tui/","codex-rs/uds/","codex-rs/user-verification/","codex-rs/utils/absolute-path/","codex-rs/utils/approval-presets/","codex-rs/utils/audio/","codex-rs/utils/cache/","codex-rs/utils/cli/","codex-rs/utils/elapsed/","codex-rs/utils/fuzzy-match/","codex-rs/utils/git-discovery/","codex-rs/utils/home-dir/","codex-rs/utils/image/","codex-rs/utils/json-to-toml/","codex-rs/utils/oss/","codex-rs/utils/output-truncation/","codex-rs/utils/path-uri/","codex-rs/utils/path-utils/","codex-rs/utils/plugins/","codex-rs/utils/process/","codex-rs/utils/pty/","codex-rs/utils/redacted-string/","codex-rs/utils/rustls-provider/","codex-rs/utils/sandbox-summary/","codex-rs/utils/sleep-inhibitor/","codex-rs/utils/stream-parser/","codex-rs/utils/string/","codex-rs/utils/template/","codex-rs/websocket-auth/","codex-rs/websocket-client/","codex-rs/windows-sandbox-rs/","codex-rs/workload-identity/","codex-rs/worktree/",],
    "goose": ["crates/goose/","crates/goose-acp-macros/","crates/goose-acp-types/","crates/goose-cli/","crates/goose-mcp/","crates/goose-roaming/","crates/oi-kit-agent/","crates/oi-kit-context-management/","crates/oi-kit-download-manager/","crates/oi-kit-local-inference/","crates/oi-kit-provider-types/","crates/oi-kit-providers/",],
    "prime-agent": ["crates/pa-agent/","crates/pa-ai/","crates/pa-cli/","crates/pa-core/","crates/pa-daemon/","crates/pa-models/","crates/pa-telemetry/","crates/pa-tui/","crates/pa-types/",],
    "aider": ["aider/"], "mini-swe-agent": ["src/"], "swe-agent": None, "trae-agent": ["trae_agent/"],
    "code-puppy": ["code_puppy/"], "code-puppy-plugins": ["code_puppy_core_plugins/"],
    "fx": ["src/"], "mistral-vibe": ["vibe/", "harness/"],
    "hermes": ["!apps/"], "openclaw": ["!apps/", "!scripts/"], "openhands-sdk": ["openhands-sdk/", "openhands-tools/"],
}


def in_product(name, path):
    scope = PRODUCT.get(name)
    if scope is None:
        return True
    inc = [p for p in scope if not p.startswith("!")]
    if any(path.startswith(p[1:]) for p in scope if p.startswith("!")):
        return False
    return not inc or any(path.startswith(p) for p in inc)


# ---- per-entry rules written during the hand check (q4-q5.md §2.3) ----
E["pi"] = [
    (r"/export-html/", "ui"), (r"/modes/print-mode", "ui"),
    (r"coding-agent/src/(core/)?(package-manager|resource-loader)", "connector"),
    (r"coding-agent/src/(main|index|config)\.ts$|coding-agent/src/core/index\.ts$", "config"),
    (r"/bug-report", "telemetry"), (r"/auth/oauth/|env-api-keys", "auth"),
    (r"coding-agent/src/core/(bash-executor|exec)\.ts$", "sandbox"),
    (r"coding-agent/src/core/(http-dispatcher)\.ts$|coding-agent/src/utils/(?!.*(shell|child-process))", "util"),
    (r"coding-agent/src/core/(agent-session|agent-session-runtime|messages|nested-tool-calls)\.ts$", "agent"),
    (r"coding-agent/src/core/tools/(index|truncate|output-accumulator|path-utils)\.ts$", "tooldef"),
    (r"^packages/agent/src/", "agent"),
]
E["opencode"] = [
    (r"packages/core/src/aisdk", "provider"),
    (r"packages/core/src/session/title\.ts$", "side"),
    (r"packages/core/src/session/(run-coordinator|execution)\.ts$|packages/core/src/session/runner/(?!llm|to-llm)", "agent"),
    (r"packages/core/src/session/runner/", "provider"),
    (r"packages/core/src/session/message-updater", "storage"),
    (r"packages/core/src/tool/(plugin/)?(subagent)", "agent"),
    (r"packages/core/src/tool/(plugin/)?(shell)", "tool"),
    (r"packages/core/src/tool(/|\.ts$|-output)", "tool"),
    (r"^packages/(merman|latex)/", "ui"), (r"^packages/codemode/", "sandbox"),
]

# OpenCode 1.x family (Kilo and MiMo Code are forks): the loop lives under src/session/.
_OC1 = [
    (r"src/(kilocode/)?session/(processor|run-state|status|turn|steering|control|drain|prompt-queue|scheduled)\.ts$", "agent"),
    (r"src/(kilocode/)?session/(system|instruction|prompt|mode-reminders)\.ts$", "prompt"),
    (r"src/(kilocode/)?session/(message-v2|message)\.ts$", "core"),
    (r"src/(kilocode/)?session/(overflow|reasoning-replay|compaction[-\w]*|summary)\.ts$", "context"),
    (r"src/(kilocode/)?session/title\.ts$", "side"),
    (r"src/(kilocode/)?session/(retry|llm|routed-model)\.ts$", "provider"),
    (r"src/(kilocode/)?session/(tools|tool-schema)\.ts$", "tooldef"),
    (r"src/(kilocode/)?session/", "storage"),
    (r"src/tool/(registry|tool|truncat\w*|schema)\.ts$", "tooldef"),
    (r"src/tool/[\w-]+\.txt$", "tooldef"),
    (r"src/tool/(task|subagent)", "agent"),
    (r"src/agent/prompt/|src/agent/[\w-]+\.txt$", "prompt"),
    (r"src/agent/", "agent"),
]
E["kilo"] = _OC1 + [
    (r"packages/opencode/src/kilocode/(plan-followup|indexing|help|reference|\w+-migrator|ts-check|ts-client)", "util"),
    (r"packages/opencode/src/kilocode/system-prompt", "prompt"),
    (r"^packages/kilo-indexing/", "connector"),  # codebase indexing service (embeddings, vector store)
    (r"^packages/kilo-memory/", "context"),
    (r"^packages/codemode/", "sandbox"),
    (r"packages/opencode/src/kilocode/tool/", "tool"),
]
E["mimo-code"] = [
    (r"src/session/reminder\.ts$", "prompt"),
    (r"src/session/(session|session\.sql|revert|projectors|[\w-]*-import|cron-bridge|visibility|trajectory)\.ts$", "storage"),
    (r"src/session/(checkpoint[-\w]*|tail-digest|prefix-snapshot|llm-request-prefix|budgeted-read|prune)\.ts$", "context"),
    (r"src/session/(auto-dream|goal)\.ts$", "side"),
    (r"src/session/(max-mode|try-best-detector|classify|tool-attachment)\.ts$", "agent"),
    (r"packages/cli/src/actor/(?!spawn)", "agent"), (r"packages/cli/src/tool/tool-script", "tool"),
] + _OC1

E["gemini-cli"] = [
    (r"packages/core/src/core/(client|turn)\.ts$", "agent"),
    (r"packages/core/src/core/(geminiChat|baseLlmClient|\w*[cC]ontentGenerator)\.ts$", "provider"),
    (r"packages/core/src/core/logger\.ts$|packages/core/src/services/chatRecording", "storage"),
    (r"packages/core/src/utils/(historyHardening|tokenCalculation)\.ts$", "context"),
    (r"packages/core/src/utils/(nextSpeakerChecker|llm-edit-fixer|editCorrector|fastAckHelper)\.ts$", "side"),
    (r"packages/core/src/utils/(generateContentResponseUtilities|partUtils|google\w*Errors)\.ts$", "provider"),
    (r"packages/core/src/scheduler/(scheduler|state-manager|types)\.ts$", "agent"),
    (r"packages/core/src/scheduler/confirmation", "perm"),
    (r"packages/core/src/services/(executionLifecycle|gitService|fileDiscovery|environmentSanit|tracker|worktree|"
     r"fileSystem|sandboxedFileSystem|sessionScratchpad)", "util"),
]
E["cline"] = [
    (r"apps/cline-hub/", "ui"),
    (r"sdk/packages/core/src/runtime/orchestration/", "agent"),
]

_GEMINI_FAMILY = [
    (r"packages/core/src/core/(client|turn|turn-interruption|coreToolScheduler|stream-guards)\.ts$", "agent"),
    (r"packages/core/src/core/(geminiChat|llm-chat|baseLlmClient|\w*[cC]ontentGenerator|reasoning-\w+|openaiContentGenerator)\.ts$", "provider"),
    (r"packages/core/src/core/tokenLimits\.ts$", "context"),
    (r"packages/core/src/core/(xml-tool-call-fallback|toolCallIdUtils)\.ts$", "tooldef"),
    (r"packages/core/src/core/logger\.ts$|packages/core/src/services/chatRecording", "storage"),
    (r"packages/core/src/services/(chatCompressionService|postCompactAttachments|compactionInputSlimming|toolUseSummary)\.ts$", "context"),
    (r"packages/core/src/services/sessionTitle|packages/core/src/utils/sideQuery", "side"),
    (r"packages/core/src/utils/(historyHardening|tokenCalculation)\.ts$", "context"),
    (r"packages/core/src/utils/(nextSpeakerChecker|llm-edit-fixer|editCorrector|fastAckHelper)\.ts$", "side"),
    (r"packages/core/src/utils/(generateContentResponseUtilities|partUtils|google\w*Errors|errorParsing)\.ts$", "provider"),
    (r"packages/core/src/scheduler/(scheduler|state-manager|types)\.ts$", "agent"),
    (r"packages/core/src/scheduler/confirmation", "perm"),
]
E["gemini-cli"] = _GEMINI_FAMILY + E["gemini-cli"]
E["qwen-code"] = _GEMINI_FAMILY + [(r"packages/audio-capture/native/", "other")]

E["kimi-code"] = [
    (r"agent-core-v2/src/features/(goal|plan|swarm|dateChange|todo)/(?!tools/)", "agent"),
    (r"agent-core-v2/src/features/(cron|fileHistory|notify)/(?!tools/)", "util"),
    (r"agent-core-v2/src/features/tower/(?!tools/)", "cloud"),
    (r"agent-core-v2/src/app/(session\w*|workspace|git|file|flag|event|bootstrap|capability)/", "util"),
    (r"agent-core-v2/src/agent/(media|undo|usage)/", "util"),
    (r"agent-core-v2/src/agent/(toolDedupe|toolSelect)/", "tooldef"),
    (r"^apps/vis/", "ui"), (r"^packages/minidb/|^packages/tree-sitter-bash/", "util"),
]

E["dsh"] = [  # packages/<domain>/<package>: the domain names the part
    (r"^packages/llm/token-meter/", "context"),
    (r"^packages/session/session-title|^packages/experimental/session-title", "side"),
    (r"^packages/session/session-turn-outline/|^packages/core/session/|^packages/goal/goal|^packages/plan/|"
     r"^packages/guard/|^packages/subagent/(?!subagent-(fork|spawn))|^packages/core/agent", "agent"),
    (r"^packages/spill/|^packages/context/(session-reference|file-reference)", "context"),
    (r"^packages/web/(tool-web|web-fetch|web-search)|^packages/workflow/|^packages/goal/tool-goal|^packages/todo/", "tool"),
    (r"^packages/preset/(agent-preset|persona)/", "prompt"),
    (r"^packages/core/tools/|^packages/core/agent-tool-presentation/", "tooldef"),
]

E["omp"] = [
    (r"coding-agent/src/session/(agent-session[-\w]*|turn-recovery|messages|yield-queue|todo-tracker|session-advisors|"
     r"ttsr-coordinator|prewalk|agent-storage)\.ts$", "agent"),
    (r"coding-agent/src/session/(tool-choice-queue|session-tools)\.ts$", "tooldef"),
    (r"coding-agent/src/session/snapcompact-inline\.ts$|^packages/snapcompact/src/", "context"),
    (r"coding-agent/src/session/(codex-auto-reset|claude-auto-reset|reset-expiry)\.ts$", "provider"),
    (r"coding-agent/src/task/(executor|index|structured-subagent|speculative-launch|workpool|task-details|types)\.ts$", "agent"),
    (r"coding-agent/src/task/(worktree|isolation-runner|ovnfs)\.ts$", "sandbox"),
    (r"coding-agent/src/web/scrapers/", "tool"),
    (r"^packages/snapcompact/research/", "other"),
]

E["codex"] = [  # crates under codex-rs/ named after their part
    (r"^codex-rs/(codex-api|codex-client|model-provider|model-provider-info|models-manager|utils/stream-parser|lmstudio|ollama)/", "provider"),
    (r"^codex-rs/(prompts|collaboration-mode-templates|agent-roles)/", "prompt"),
    (r"^codex-rs/(context-fragments|memories|history|ext/history-notes|ext/memories|utils/output-truncation)/", "context"),
    (r"^codex-rs/(guardian-context|ext/guardian-reviewer|ext/guardian-v2)/|^codex-rs/core/src/guardian/", "side"),
    (r"^codex-rs/(ext/goal|ext/agent-message-board|ext/agent|ext/queue)/", "agent"),
    (r"^codex-rs/tools/", "tooldef"),
    (r"^codex-rs/apply-patch/", "tool"),
    (r"^codex-rs/(response-debug-context|responses-api-proxy)/", "util"),
    (r"codex-rs/core/src/client\.rs$|codex-rs/core/src/(responses_\w+|stream_events_utils)\.rs$", "provider"),
    (r"codex-rs/core/src/(thread_manager|codex_thread|codex_delegate|turn_\w+)\.rs$", "agent"),
    (r"codex-rs/core/src/compact\w*\.rs$|codex-rs/core/src/session/(token_budget|retained_context|turn_context)\.rs$", "context"),
    (r"codex-rs/core/src/session/(rollout_reconstruction)\.rs$", "storage"),
    (r"codex-rs/core/src/session/(mod|session|handlers|input_queue|step_\w+|startup_prewarm|world_state|turn|turn_input)\.rs$", "agent"),
    (r"codex-rs/core/src/agents_md\.rs$", "prompt"),
    (r"codex-rs/core/src/event_mapping\.rs$", "core"),
]

E["prime-agent"] = [
    (r"pa-daemon/src/(side_question)\.rs$|pa-core/src/session_engine/side_question|^crates/pa-core/src/refinement/", "side"),
    (r"pa-daemon/src/(goal_continuation|autonomous_continuation|rlm_\w+|agent_roster|agent_engine|hold_refusal)\.rs$|"
     r"pa-daemon/src/(agent_engine|rlm_children)/|pa-daemon/src/worker/turn\.rs$", "agent"),
    (r"pa-daemon/src/prompt_admission", "prompt"),
    (r"pa-daemon/src/worker/summary\.rs$", "context"),
    (r"pa-daemon/src/(model_switch|snapshot_stream)\.rs$", "provider"),
    (r"^crates/pa-daemon/src/(?!.*(compaction|context_tree|acp|session_usage|session_stats|update_))", "server"),
    (r"session_engine/(error_classify|request_timing)\.rs$", "provider"),
    (r"session_engine/(semantic_edges)\.rs$", "context"),
    (r"session_engine/messages\.rs$", "core"),
    (r"session_engine/(runtime_wiring|wiring|factory_host|host_requests|session_events)\.rs$", "util"),
    (r"session_engine/ipython_state\.rs$|^crates/pa-core/src/kernel/", "tool"),
    (r"^crates/pa-core/src/session_engine/(?!telemetry|rlm_usage|session_commands)", "agent"),
    (r"^crates/pa-agent/src/(types|validation|scripted)\.rs$", "agent"),
]

E["goose"] = [
    (r"^crates/oi-kit-providers/|^crates/oi-kit-provider-types/src/formats/", "provider"),
    (r"^crates/oi-kit-provider-types/", "core"),
    (r"^crates/oi-kit-agent/src/(?!mcp|extension|tool_approval)", "agent"),
    (r"^crates/oi-kit-context-management/", "context"),
    (r"^crates/oi-kit-local-inference/", "other"),  # a local model runtime (llama.cpp), neither loop nor integration
    (r"^crates/goose/src/security/", "perm"),
    (r"^crates/goose/src/token_counter", "context"),
    (r"^crates/goose-cli/src/session/", "ui"),
]

E["continue-cli"] = [
    (r"^core/(autocomplete|nextEdit)/", "ide"),  # the IDE extensions' tab completion, not used by the CLI
    (r"^core/indexing/", "connector"), (r"^core/(edit|diff)/", "tool"),
    (r"^packages/terminal-security/", "perm"),
    (r"extensions/cli/src/(services/)?[sS]ystemMessage\w*\.ts$", "prompt"),
]
E["minimax-code"] = [
    (r"local-runtime/src/thread-goal/", "agent"),
    (r"local-runtime/src/legacy-opencode/", "storage"),
    (r"local-runtime-v2/src/application/session/conversation-(fork|rewind|mutation)", "storage"),
    (r"local-runtime-v2/src/application/session/task-agent-binding", "util"),
]

E["hermes"] = [
    (r"^gateway/(?!.*config)", "connector"),  # the messaging-platform gateway (Telegram, Discord, ... bots)
    (r"^hermes_state\w*\.py$", "storage"),
    (r"^(model_tools|toolsets)\.py$", "tooldef"),
    (r"^(trajectory_compressor|batch_runner|mini_swe_runner)\.py$", "other"),  # research and data tools
    (r"^agent/(auxiliary_client|background_review|insights|side_question_request|title_generator)\.py$", "side"),
    (r"^agent/(error_classifier|codex_runtime|client_lifecycle|message_sanitization|image_routing|vision_message_prep|"
     r"chat_completion_\w+)\.py$", "provider"),
    (r"^agent/(curator\w*|transcript_repair|compression_facade|subdirectory_hints)\.py$", "context"),
    (r"^agent/(credits_tracker|plan_limits|billing_view)\.py$", "auth"),
    (r"^agent/(redact|ssl_verify|managed_worker|message_metadata|onboarding\w*|learning_graph_render)\.py$", "util"),
    (r"^agent/[\w]+\.py$", "agent"),
]

_MV = r"harness/runtimes/python/python/mistralai_vibe_local_harness/vibe/"
E["mistral-vibe"] = [
    (_MV + r"_(runtime|completion|turn_queue)\.py$", "agent"),
    (_MV + r"_projection\.py$|^harness/core/src/core/features/large_output/", "context"),
    (_MV + r"_local_actions\.py$", "tool"), (_MV + r"_smart_approve\.py$", "perm"),
    (_MV + r"_host\.py$|" + _MV + r"__init__\.py$", "util"),
    (r"^harness/core/src/core/wire/", "provider"),
    (r"^harness/core/src/core/(turn|helpers)/|^harness/core/src/core/[\w]+\.rs$", "agent"),
    (r"^harness/core/src/core/tools/(resolved|execution)/|^harness/core/src/core/features/tool_discovery/", "tooldef"),
    (r"^harness/core/src/core/checkpoint/", "storage"),
]
