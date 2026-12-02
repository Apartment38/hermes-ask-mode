# Catalog submission notes

## Rule 13 disclosure for the catalog PR

Ask Mode is a Python plugin for text sessions in Hermes Agent. It registers slash commands and lifecycle hooks. It registers no model tools and does not modify the Desktop renderer. The Desktop and TUI use their existing slash-command surfaces.

- **Profile data:** The plugin opens the active profile's `state.db` read-only to resolve the session's compaction lineage. It writes an on/off flag in its own profile-scoped plugin state, keyed by a hash of the lineage root. It stores no question text or credentials in that state.
- **Network and delivery:** The plugin makes no direct network calls. With the operator's gateway-injection consent where required, inline `/ask` submits the question to the current Hermes session. Hermes can store the question in its transcript and send it and tool results to the session's model provider. Hermes' built-in web tools, if allowed, can send queries and URLs to the configured web backend. The existing file tools retain their normal scope. Ask does not restrict file reads to the current project or prevent data egress.
- **Execution:** The plugin does not run shell commands, start background processes, collect telemetry, access credential stores, self-update, or bypass approvals. The host may schedule an inline submission as a regular turn. Extra tools are off by default; operators must opt in to exact read-only tool names.

The guarantee covers calls that reach Hermes' `pre_tool_call` hook. Supported text transports are `chat_completions`, `anthropic_messages`, and `codex_responses` with `plugins.isolation: in_process`. Native Codex app-server, Bedrock, voice, and detached side runs are not supported. The best-effort runtime check does not extend the guarantee to those paths.

Before submitting, export the exact public commit, run `hermes plugins validate <exported-plugin-dir> --install-deps`, and use the full 40-character SHA in the [catalog entry](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins/catalog-submission). Keep the manifest's version and compatibility floor in sync with that entry.

## Upstream hook request draft

**Title:** Add a public runtime-admission hook before executor dispatch

Ask Mode uses `pre_tool_call` to enforce its policy in the Hermes tool loop. Native app-server tools run outside that hook. On Hermes 0.23.5 and 0.23.6, a plugin can return a turn veto from `pre_llm_call`, but that callback does not receive the resolved executor, it can time out without vetoing the turn, and voice routing can change the executor after the callback. Reading the live agent and its internal voice flag ties the check to the current in-process implementation.

Please expose a public runtime-admission hook, or an equivalent host-owned policy interface, after the host resolves the actual executor and before any executor starts. Session ID, turn ID, the resolved `api_mode`, and whether the turn uses native tool dispatch would let a policy plugin decide without taking a live agent reference. A veto, policy error, or timeout should stop the turn when a session has opted into the restriction. Recheck if the host switches executors after admission. Carry the same metadata and decision across an isolated plugin host. Ask Mode could then stop relying on the in-process runtime check.

References: [plugin hooks](https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks#plugin-hooks) and [catalog guidance on requesting hooks](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins/catalog-submission#asking-for-a-hook).
