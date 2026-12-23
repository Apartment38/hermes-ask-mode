# Catalog submission notes

## Rule 13 disclosure for the catalog PR

Ask Mode is a Python plugin for text sessions in Hermes Agent. It registers slash commands and lifecycle hooks. It registers no model tools. Its unified Desktop half contributes an icon-only toggle button through `COMPOSER_AREAS.leading` and a draft transformer through `COMPOSER_AREAS.middleware`; it does not inspect, patch, or replace core UI. It imports only the public SDK and React, and checks SDK surface availability before registering. Slash commands and the backend hooks remain usable without the Desktop half.

- **Profile data & internal host seams:** The plugin opens the active profile's `state.db` read-only via `hermes_constants.get_hermes_home` and `persistence_assembly.open_persistence_reader` to resolve the session's compaction lineage. It writes an on/off flag in its own profile-scoped plugin state, keyed by a hash of the lineage root. It stores no question text or credentials in that state. For in-process runtime verification in `pre_llm_call`, it reads `agent.subagent_lifecycle.get_active_subagent_parent()` (`session_id`, `api_mode`, and private `_voice_turn_pending`) without mutating any core state; upstream public seams are requested below. Explanatory-phrase detection is local, deterministic, enabled by default and configurable with `auto_detect`; it only activates on verified standard text runtimes and can only tighten permissions.
- **Network and delivery:** The plugin makes no direct network calls. Desktop inline `/ask` uses the original user-initiated Send through public composer middleware (not injection). Existing-session changes use registry-qualified `slash.exec` RPC with read-back verification; new drafts verify an enabled agent half (`>= 0.2.0`) using `plugins.list`. Other hosts use gateway injection only with the operator's consent where required. Hermes can store the question in its transcript and send it and tool results to the session's model provider. Hermes' built-in web tools, if allowed, can send queries and URLs to the configured web backend. The existing file tools retain their normal scope. Ask does not restrict file reads to the current project or prevent data egress.
- **Execution:** The plugin does not run shell commands, start background processes, collect telemetry, access credential stores, self-update, or bypass approvals. The host may schedule an inline submission as a regular turn. Extra tools are off by default; operators must opt in to exact read-only tool names.

The guarantee covers calls that reach Hermes' `pre_tool_call` hook. Supported text transports are `chat_completions`, `anthropic_messages`, and `codex_responses` with `plugins.isolation: in_process`. Native Codex app-server, Bedrock, voice, and detached side runs are not supported. The best-effort runtime check does not extend the guarantee to those paths.

Before submitting, export the exact public commit, run `hermes plugins validate <exported-plugin-dir> --install-deps` and `hermes plugins doctor --ci <exported-plugin-dir>`, capture current Desktop UI screenshots for the PR, and use the full 40-character SHA in the [catalog entry](https://hermesagent.com/docs/developer-guide/plugins/catalog-submission). Keep the manifest's version and compatibility floor in sync with that entry.

## Upstream hook/seam request drafts

### 1. Public runtime-admission hook before executor dispatch

Ask Mode uses `pre_tool_call` to enforce its policy in the Hermes tool loop. Native app-server tools run outside that hook. On Hermes 0.23.5 and 0.23.6, a plugin can return a turn veto from `pre_llm_call`, but that callback does not receive the resolved executor, it can time out without vetoing the turn, and voice routing can change the executor after the callback. Reading the live agent via `agent.subagent_lifecycle.get_active_subagent_parent()` and its internal `_voice_turn_pending` flag ties the check to the current in-process implementation.

Please expose a public runtime-admission hook, or an equivalent host-owned policy interface, after the host resolves the actual executor and before any executor starts. Session ID, turn ID, the resolved `api_mode`, and whether the turn uses native tool dispatch would let a policy plugin decide without taking a live agent reference. A veto, policy error, or timeout should stop the turn when a session has opted into the restriction. Recheck if the host switches executors after admission. Carry the same metadata and decision across an isolated plugin host. Ask Mode could then stop relying on the in-process runtime check.

### 2. Public session compaction-lineage helper on `ctx`

Ask Mode preserves session-scoped read-only state across `/compress` compaction segments without inheriting state into forked or reset sessions. Currently, this requires importing `hermes_constants.get_hermes_home` and `persistence_assembly.open_persistence_reader` to open `state.db` read-only and walk `resume_lineage_ids`.

Please expose a public read-only helper on `PluginContext` (for example, `ctx.get_session_anchor(session_id)` or `ctx.get_resume_lineage(session_id)`) so session-scoped plugins can resolve compaction ancestry without importing internal persistence modules.

References: [plugin hooks](https://hermesagent.com/docs/user-guide/features/hooks#plugin-hooks) and [catalog guidance on requesting hooks](https://hermesagent.com/docs/developer-guide/plugins/catalog-submission#asking-for-a-hook).
