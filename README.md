# Hermes Ask Mode

Answer general questions, investigate projects, and troubleshoot host OS/application problems without giving the agent permission to edit files, run shell commands, or delegate work through Hermes. Ask Mode requires Hermes Agent 0.23.5 or newer. It does not change your model or disable tools globally. See [supported turns](#supported-turns) before enabling it.

## Install from this checkout

Run these from the checkout for the Hermes profile you want to use. `HERMES_HOME` must point to that profile's home if it is not the default.

```sh
plugin_dir="${HERMES_HOME:-$HOME/.hermes}/plugins"
mkdir -p "$plugin_dir"
ln -s "$PWD" "$plugin_dir/ask-mode"
hermes plugins enable ask-mode --no-allow-tool-override
```

Use a fresh session after enabling, or restart the owning Hermes process if the command does not appear. The plugin has no Python dependencies of its own. Web search and extraction use your existing Hermes web provider.

## Use

| Command | What it does |
| --- | --- |
| `/ask Where are config defaults merged?` | Turn on Ask and submit a question. |
| `/ask What is a systemd unit?` | Ask a general question without a project. |
| `/ask Why might this service fail to start?` | Investigate available evidence without running diagnostics or repairs. |
| `/ask on` | Turn on Ask without sending a question. Bare `/ask` does the same. |
| `/ask status` | Show whether Ask is on and what the policy permits. |
| `/ask off` | Return new turns to the session's usual permissions. Already-running Ask turns and queued `/ask <question>` requests stay read-only. |

Use `/a` (ask) or `/am` (ask mode) in place of `/ask on`. Use `/w` (write) or `/wm` (write mode) in place of `/ask off`. The shortcuts take no arguments. The write shortcuts only turn Ask off; they do not grant permissions beyond the session's usual settings.

Follow-up messages stay in Ask mode. A new session starts with Ask off. Ask adapts its investigation to the question: direct explanations for general questions, narrow source traces for projects, and relevant accessible configuration/logs and official documentation for troubleshooting. It asks the model to cite local evidence as `path:line` and link public sources when used; it does not require unrelated file inspection or citations for simple explanations. Ask can discuss proposed changes and verification steps, but has no implementation-plan generation or approval workflow. If you use Plan Mode in the same session, both plugins' restrictions apply; turn off Ask before implementing.

Desktop, TUI, and messaging hosts may require consent to submit the text following `/ask`. If Hermes cannot accept the submission, Ask stays on and tells you to send the question as your next message. Acceptance means Hermes scheduled the submission, not that it delivered it. If you get no reply and the session is idle, send the question as a regular message. To grant consent where required:

```sh
hermes config set plugins.entries.ask-mode.allow_gateway_injection true
```

## Automatic investigation guidance

The bundled [`skills/ask/SKILL.md`](skills/ask/SKILL.md) is the single maintained source of methodology. It is registered as `ask-mode:ask` for discovery outside protected Ask execution; nothing is copied into your global skills directory. On each protected turn, Ask appends its static Markdown body to the base constraints through `pre_llm_call`. This includes follow-ups, compaction continuations, and queued inline questions after `/ask off`. `/ask on` only toggles state; it starts no investigation, tool work, or model call.

This path does **not** invoke `skill_view`, execute embedded shell, evaluate templates, or search project-local skills. `skill_view` remains blocked in Ask, even through `extra_allowed_tools`. The plugin reads only its fixed plugin-relative document, with an **8,192-byte limit** (including metadata), strict UTF-8 decoding, and deterministic removal of the frontmatter. The supported frontmatter is deliberately small: `---`, `name: ask`, a single plain `description:` line, and `---`, in that order. The description accepts ASCII letters, digits, spaces, and `, . / ( ) -`; YAML quoting, collections, tags, and other fields are not supported by the static loader. LF and CRLF line endings are accepted.

Guidance is cached for the plugin instance lifetime: reload the plugin or restart its owning process after editing or repairing it. Missing, empty, invalid UTF-8, malformed, oversized, or unreadable guidance falls back to the generalized base constraints with all tool restrictions intact. A bounded warning omits file contents, paths, and raw errors. `/ask status` reports `Guidance: loaded` or `Guidance: degraded`, plus skill-discovery availability. Optional skill-registration failure does not disable safety hooks or successfully loaded static guidance.

## Troubleshooting without executing

Ask may inspect permitted accessible files and web sources, but cannot run even apparently read-only shell diagnostics such as `systemctl status` or `journalctl`. If live evidence requires a blocked tool, it should identify the missing evidence and suggest a minimal user-run diagnostic as text labelled **not executed**. Supply only relevant, redacted excerpts, never secrets. It should not press you to leave Ask merely to receive an explanation.

Asking whether restarting NetworkManager might help should produce an explanation and a warning about connectivity disruption, not a restart. Saying “fix it now” while Ask remains on does not turn it off or authorize a repair. The same existing tool policy applies regardless of the question's subject; there is no OS-specific exception or safe-shell allowlist. These are guidance expectations, not a guarantee that every model reasons correctly.

## Configure

Use **Settings → Plugins → Ask Mode** in Hermes Desktop, run `hermes plugins config ask-mode` in a terminal, or set the equivalent profile configuration:

```yaml
plugins:
  entries:
    ask-mode:
      settings:
        allow_files: true         # read_file, search_files
        allow_web: true           # web_search, web_extract
        extra_allowed_tools: []   # advanced, exact names only
```

`/ask status` shows what the policy permits. It does not install tools or enable a toolset the session has disabled. Leave `extra_allowed_tools` empty unless you have verified that the tool is read-only for every input. To opt in to an already-registered read-only MCP tool, use its exact Hermes-facing name. Ask does not accept wildcards. The extra list cannot restore a disabled built-in category, and known execution, edit, delegation, and mutation tools stay blocked.

## What read-only means here

Ask applies its allowlist to tool calls that go through Hermes' `pre_tool_call` hook. The model may still see a blocked tool's schema, but the blocked call does not reach the tool handler or its approval prompt. Ask does not restrict terminal actions you start yourself, other sessions, detached `/background` and `/btw` runs, or operations that run outside that hook.

Ask does not sandbox file paths or stop data from leaving Hermes. File tools keep their normal access, including outside the project. Do not rely on Ask to contain untrusted code, malicious plugins, or a host administrator.

## Supported turns

Use Ask for text turns in an in-process plugin host (`plugins.isolation: in_process`) with one of these Hermes transports: `chat_completions`, `anthropic_messages`, or `codex_responses`. Ask does not support Bedrock (`bedrock_converse`), isolated plugin hosts, voice routing, or native Codex app-server. For Codex, use `/codex-runtime auto` and a session on the standard Hermes runtime.

Ask tries to refuse turns whose runtime it cannot verify. That check runs in Hermes' `pre_llm_call` hook, which Hermes can skip if it times out. It is not a guarantee against a turn running outside the Hermes tool loop. Confirm you are using a supported runtime before relying on Ask. See the [upstream hook request draft](docs/catalog-submission.md#upstream-hook-request-draft).

## Data access and network use

- Ask opens the active profile's `state.db` read-only to look up the session's compaction lineage. It stores an on/off flag in profile-scoped plugin state, keyed by a hash of the session's lineage root. It does not store question text in plugin state.
- Inline `/ask` submits the question text to the current session through Hermes. Hermes can include the question and tool results in its normal transcript and model requests. If allowed, Hermes' existing web tools can send queries and URLs to the configured web backend.
- The plugin does not make its own network calls, collect telemetry, read credentials, run shell commands, or start background processes.

## Development

```sh
python3 -m pytest -q
hermes plugins validate . --install-deps
hermes plugins doctor --ci .
```

The unit tests require `pytest`, not Hermes or credentials. To include the host integration test, supply a Hermes source tree and the Python interpreter from its provisioned environment:

```sh
HERMES_TEST_SOURCE=/path/to/hermes-agent \
HERMES_TEST_PYTHON=/path/to/hermes-runtime/bin/python \
  python3 -m pytest -q
```

The integration tests use isolated `HERMES_HOME` directories. They exercise Desktop/TUI command routing, bundled skill resolution, and Hermes tool dispatch without opening the GUI or contacting an external model/web provider. A loopback scripted model verifies the actual model-bound guidance and requests both a prohibited write and an OS diagnostic. Dispatch/approval sentinels assert the diagnostic never reaches its handler or approval guard. These deterministic tests do not establish that a live model follows every prose instruction. The host API compatibility floor remains Hermes 0.23.5.

## Design references

- [Zed Agent profiles](https://zed.dev/docs/ai/agent-profiles), [Zed's built-in settings](https://github.com/zed-industries/zed/blob/main/assets/settings/default.json), and [Zed Tool Permissions](https://zed.dev/docs/ai/tool-permissions): profile-scoped tool availability is separate from permission enforcement.
- [Hermes Plan Mode](https://github.com/100yenadmin/hermes-plan-mode): slash-command and plugin settings conventions; Ask has no plan file or approval phase.
- [Hermes plugin API](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins): plugin manifest, command registration, and tool and turn hooks.

## License

[MIT](LICENSE).
